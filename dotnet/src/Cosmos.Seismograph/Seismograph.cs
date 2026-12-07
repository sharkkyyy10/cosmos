using System.Text.Json.Nodes;
using Cosmos.Orbital;
using Cosmos.Orbital.Testing;

namespace Cosmos.Seismograph;

/// <summary>A hidden assumption: passes at baseline, fails under the perturbation in every repeat.</summary>
public sealed record Finding(
    string Provider,
    string Consumer,
    string Perturbation,
    IReadOnlyList<string> Scenarios,
    string ContractFile,
    string? Detail);

/// <summary>Findings document (schemas/seismo.schema.json).</summary>
public sealed record SeismoReport(
    int SeismoVersion,
    string Sample,
    int Seed,
    int Repeats,
    IReadOnlyList<string> Scenarios,
    IReadOnlyList<Finding> Findings,
    string Command);

/// <summary>A finding with what is needed to write its pinned contract test.</summary>
public sealed record PinnedFinding(Finding Finding, Perturbation Kind, string Scenario, string Snapshot);

public sealed class SeismographRunner(IOrbitalSample sample, int seed)
{
    public const int Repeats = 3;

    public async Task<(SeismoReport Report, IReadOnlyList<PinnedFinding> Pins)> RunAsync(string command, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(sample);
        var scenarios = ScenarioCatalog.Discover(sample.ScenarioTypes);
        var hits = new Dictionary<(string Provider, string Consumer, Perturbation P), (List<string> Scenarios, string Detail, string Snapshot)>();
        foreach (var s in scenarios)
        {
            var recorder = new ResponseRecorder();
            await using (var host = CreateHost(recorder))
            {
                await s.RunAsync(host, ct).ConfigureAwait(false);
            }

            foreach (var edge in recorder.Edges())
            {
                foreach (var p in Perturbations.All)
                {
                    var fails = 0;
                    var applicable = false;
                    string? detail = null;
                    for (var r = 0; r < Repeats; r++)
                    {
                        var shaker = new Shaker(edge.Caller, edge.Callee, p, new Random(HashCode.Combine(seed, r, (int)p) & int.MaxValue));
                        try
                        {
                            await using var host = CreateHost(shaker);
                            await s.RunAsync(host, ct).ConfigureAwait(false);
                        }
                        catch (Exception ex) when (ex is not OperationCanceledException || !ct.IsCancellationRequested)
                        {
                            fails++;
                            detail ??= $"{ex.GetType().Name}: {ex.Message}";
                        }

                        applicable |= shaker.Applied;
                    }

                    if (applicable && fails == Repeats)
                    {
                        var key = (Pascal(edge.Callee), Pascal(edge.Caller), p);
                        if (!hits.TryGetValue(key, out var h))
                        {
                            hits[key] = h = ([], detail!, recorder.Snapshot(edge.Caller, edge.Callee));
                        }

                        h.Scenarios.Add(s.Name);
                    }
                }
            }
        }

        var pins = hits.OrderBy(kv => kv.Key.Provider, StringComparer.Ordinal).ThenBy(kv => kv.Key.Consumer, StringComparer.Ordinal).ThenBy(kv => kv.Key.P)
            .Select(kv => new PinnedFinding(
                new Finding(kv.Key.Provider.ToLowerInvariant(), kv.Key.Consumer.ToLowerInvariant(), Perturbations.Slug(kv.Key.P), kv.Value.Scenarios,
                    $"Contracts/{kv.Key.Provider}_{kv.Key.Consumer}_{kv.Key.P}.contract.cs", kv.Value.Detail),
                kv.Key.P,
                kv.Value.Scenarios[0],
                kv.Value.Snapshot))
            .ToList();
        var report = new SeismoReport(1, sample.Name, seed, Repeats, scenarios.Select(s => s.Name).ToList(), pins.Select(p => p.Finding).ToList(), command);
        return (report, pins);
    }

    private OrbitalTestHost CreateHost(IBoundaryInterceptor interceptor) => OrbitalTestHost.Create(o =>
    {
        sample.Configure(o);
        o.DefaultMode = BoundaryMode.LocalSerialized;
        o.Interceptors.Add(interceptor);
    });

    internal static string Pascal(string name) => string.Concat(name.Split('-').Select(w => char.ToUpperInvariant(w[0]) + w[1..]));

    private sealed class Shaker(string caller, string callee, Perturbation p, Random rng) : IBoundaryInterceptor
    {
        public bool Applied { get; private set; }

        public JsonNode? OnResponse(BoundaryCall boundary, JsonNode? result)
        {
            if (boundary.Caller != caller || boundary.Callee != callee || !Perturbations.Declared(p, boundary.ResultType))
            {
                return result;
            }

            var member = boundary.Method.ReturnParameter;
            var (node, changed) = Perturbations.Apply(p, result, boundary.ResultType, member, rng);
            Applied |= changed;
            return node;
        }
    }
}

/// <summary>Records every serialized response by edge (scenario edges excluded).</summary>
public sealed class ResponseRecorder : IBoundaryInterceptor
{
    private readonly List<(string Caller, string Callee, string Json)> _responses = [];

    public JsonNode? OnResponse(BoundaryCall boundary, JsonNode? result)
    {
        ArgumentNullException.ThrowIfNull(boundary);
        if (boundary.Caller != OrbitalRuntime.Scenario)
        {
            lock (_responses)
            {
                _responses.Add((boundary.Caller, boundary.Callee, result?.ToJsonString() ?? "null"));
            }
        }

        return result;
    }

    public IReadOnlyList<(string Caller, string Callee)> Edges()
    {
        lock (_responses)
        {
            return _responses.Select(r => (r.Caller, r.Callee)).Distinct()
                .OrderBy(e => e.Caller, StringComparer.Ordinal).ThenBy(e => e.Callee, StringComparer.Ordinal).ToList();
        }
    }

    /// <summary>All responses on one edge as a JSON array, in call order.</summary>
    public string Snapshot(string caller, string callee)
    {
        lock (_responses)
        {
            var arr = new JsonArray(_responses.Where(r => r.Caller == caller && r.Callee == callee).Select(r => JsonNode.Parse(r.Json)).ToArray());
            return arr.ToJsonString();
        }
    }
}
