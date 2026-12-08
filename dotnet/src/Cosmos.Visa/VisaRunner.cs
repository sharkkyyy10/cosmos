using System.Diagnostics;
using System.Net;
using System.Net.Sockets;
using System.Text.Json.Nodes;
using System.Text.Json.Serialization;
using Cosmos.Orbital;
using Cosmos.Orbital.Testing;

namespace Cosmos.Visa;

/// <summary>The faults a Visa run injects, one at a time.</summary>
public enum Fault
{
    Latency,
    Timeout,
    Http503,
    ConnectionReset,
    DuplicateDelivery,
    OutOfOrder,
}

public sealed record VisaResult(string Scenario, string Fault, bool Passed, string? Detail);

/// <summary>A Visa document (schemas/visa.schema.json).</summary>
public sealed record VisaDocument(
    int VisaVersion,
    string Caller,
    string Callee,
    string Verdict,
    int Seed,
    IReadOnlyList<string> Faults,
    IReadOnlyList<VisaResult> Results,
    string ScenarioSuiteSha256,
    string CallerAssemblySha256,
    string CalleeAssemblySha256,
    string Command)
{
    [JsonIgnore]
    public bool Granted => Verdict == "granted";

    public VisaStamp Stamp() => new(Verdict, CallerAssemblySha256, CalleeAssemblySha256, ScenarioSuiteSha256, Seed);
}

/// <summary>Runs every scenario that uses an edge in Remote mode under each fault.</summary>
public sealed class VisaRunner(IOrbitalSample sample, int seed)
{
    public static readonly IReadOnlyList<Fault> FaultMatrix = Enum.GetValues<Fault>();

    /// <summary>How long one scenario may take before it counts as hung.</summary>
    public TimeSpan ScenarioLimit { get; init; } = TimeSpan.FromSeconds(3);

    public static string FaultName(Fault f) => f switch
    {
        Fault.Latency => "latency",
        Fault.Timeout => "timeout",
        Fault.Http503 => "http503",
        Fault.ConnectionReset => "connection-reset",
        Fault.DuplicateDelivery => "duplicate-delivery",
        Fault.OutOfOrder => "out-of-order",
        _ => throw new ArgumentOutOfRangeException(nameof(f)),
    };

    /// <summary>Edges and the scenarios that cross them, with each edge's baseline p99 latency.</summary>
    public async Task<IReadOnlyList<EdgeUsage>> DiscoverEdgesAsync(CancellationToken ct)
    {
        var scenarios = ScenarioCatalog.Discover(sample.ScenarioTypes);
        var usage = new Dictionary<(string, string), (HashSet<string> Scenarios, List<double> Ms, List<int> Calls)>();
        foreach (var s in scenarios)
        {
            // Run twice and keep the second run: the first one pays for JIT and would inflate the p99.
            var recorder = new Recorder();
            for (var pass = 0; pass < 2; pass++)
            {
                recorder = new Recorder();
                await using var host = OrbitalTestHost.Create(o =>
                {
                    sample.Configure(o);
                    o.DefaultMode = BoundaryMode.LocalSerialized;
                    o.Interceptors.Add(recorder);
                });
                await s.RunAsync(host, ct).ConfigureAwait(false);
            }

            foreach (var group in recorder.Calls.GroupBy(c => c.Edge))
            {
                if (!usage.TryGetValue(group.Key, out var u))
                {
                    usage[group.Key] = u = ([], [], []);
                }

                u.Scenarios.Add(s.Name);
                u.Ms.AddRange(group.Select(g => g.Ms));
                u.Calls.Add(group.Count());
            }
        }

        return usage.OrderBy(kv => kv.Key.Item1, StringComparer.Ordinal).ThenBy(kv => kv.Key.Item2, StringComparer.Ordinal)
            .Select(kv => new EdgeUsage(kv.Key.Item1, kv.Key.Item2, kv.Value.Scenarios.Order(StringComparer.Ordinal).ToList(), P99(kv.Value.Ms), kv.Value.Calls.Min()))
            .ToList();
    }

    private static double P99(List<double> ms)
    {
        var sorted = ms.Order().ToList();
        return sorted.Count == 0 ? 1 : Math.Max(1, sorted[Math.Min(sorted.Count - 1, (int)Math.Ceiling(0.99 * sorted.Count) - 1)]);
    }

    public async Task<IReadOnlyList<VisaDocument>> RunAllAsync(string command, CancellationToken ct)
    {
        var docs = new List<VisaDocument>();
        foreach (var edge in await DiscoverEdgesAsync(ct).ConfigureAwait(false))
        {
            docs.Add(await RunEdgeAsync(edge, command, ct).ConfigureAwait(false));
        }

        return docs;
    }

    public async Task<VisaDocument> RunEdgeAsync(EdgeUsage edge, string command, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(edge);
        var scenarios = ScenarioCatalog.Discover(sample.ScenarioTypes);
        var used = scenarios.Where(s => edge.Scenarios.Contains(s.Name)).ToList();
        var results = new List<VisaResult>();
        foreach (var fault in FaultMatrix)
        {
            foreach (var s in used)
            {
                results.Add(await RunOneAsync(edge, s, fault, ct).ConfigureAwait(false));
            }
        }

        Type callerType = typeof(object), calleeType = typeof(object);
        await using (var probe = OrbitalTestHost.Create(sample.Configure))
        {
            callerType = probe.Runtime.Implementations[edge.Caller];
            calleeType = probe.Runtime.Implementations[edge.Callee];
        }

        return new VisaDocument(
            1,
            edge.Caller,
            edge.Callee,
            results.All(r => r.Passed) ? "granted" : "denied",
            seed,
            FaultMatrix.Select(FaultName).ToList(),
            results,
            ScenarioCatalog.SuiteSha256(scenarios),
            PlacementRules.AssemblySha256(callerType),
            PlacementRules.AssemblySha256(calleeType),
            command);
    }

    private async Task<VisaResult> RunOneAsync(EdgeUsage edge, Scenario scenario, Fault fault, CancellationToken ct)
    {
        var plan = new FaultPlan(fault, seed, edge.P99Ms, edge.MinCalls);
        using var limit = CancellationTokenSource.CreateLinkedTokenSource(ct);
        limit.CancelAfter(ScenarioLimit);
        try
        {
            await using var host = OrbitalTestHost.Create(o =>
            {
                sample.Configure(o);
                o.DefaultMode = BoundaryMode.LocalSerialized;
                o.AllowUnvisaed = true;
                o.Edge(edge.Caller, edge.Callee, BoundaryMode.Remote);
                o.RemoteHandler = (sp, caller, callee) =>
                    new InMemoryTransport(Resolve(sp), caller == edge.Caller && callee == edge.Callee ? plan.Step : null);
            });
            var run = scenario.RunAsync(host, limit.Token);
            var done = await Task.WhenAny(run, Task.Delay(ScenarioLimit + TimeSpan.FromSeconds(1), ct)).ConfigureAwait(false);
            if (done != run)
            {
                return new VisaResult(scenario.Name, FaultName(fault), false, $"did not complete within {ScenarioLimit.TotalSeconds:0.#} s");
            }

            await run.ConfigureAwait(false);
            return new VisaResult(scenario.Name, FaultName(fault), true, null);
        }
        catch (Exception ex) when (ex is not OutOfMemoryException)
        {
            var detail = limit.IsCancellationRequested && !ct.IsCancellationRequested
                ? $"did not complete within {ScenarioLimit.TotalSeconds:0.#} s"
                : $"{ex.GetType().Name}: {ex.Message}";
            return new VisaResult(scenario.Name, FaultName(fault), false, detail);
        }
    }

    private static OrbitalRuntime Resolve(IServiceProvider sp) => (OrbitalRuntime)sp.GetService(typeof(OrbitalRuntime))!;

    private sealed class Recorder : IBoundaryInterceptor
    {
        public List<((string, string) Edge, double Ms)> Calls { get; } = [];

        public JsonNode? OnResponse(BoundaryCall boundary, JsonNode? result) => result;

        public void OnCompleted(BoundaryCall boundary, TimeSpan elapsed, Exception? failure)
        {
            if (boundary.Caller != OrbitalRuntime.Scenario)
            {
                lock (Calls)
                {
                    Calls.Add(((boundary.Caller, boundary.Callee), elapsed.TotalMilliseconds));
                }
            }
        }
    }
}

public sealed record EdgeUsage(string Caller, string Callee, IReadOnlyList<string> Scenarios, double P99Ms, int MinCalls);

/// <summary>One fault, applied to a seeded request index (or to all requests for latency and ordering).</summary>
internal sealed class FaultPlan(Fault fault, int seed, double p99Ms, int minCalls)
{
    private readonly int _target = Math.Abs(seed) % Math.Max(1, minCalls);

    public async Task<HttpResponseMessage> Step(int index, HttpRequestMessage request, Func<Task<HttpResponseMessage>> deliver, CancellationToken ct)
    {
        switch (fault)
        {
            case Fault.Latency:
                await Task.Delay(TimeSpan.FromMilliseconds(10 * p99Ms), ct).ConfigureAwait(false);
                return await deliver().ConfigureAwait(false);
            case Fault.Timeout when index == _target:
                await Task.Delay(Timeout.Infinite, ct).ConfigureAwait(false);
                return new HttpResponseMessage(HttpStatusCode.GatewayTimeout);
            case Fault.Http503 when index == _target:
                return new HttpResponseMessage(HttpStatusCode.ServiceUnavailable);
            case Fault.ConnectionReset when index == _target:
                throw new HttpRequestException("connection reset by peer", new SocketException((int)SocketError.ConnectionReset));
            case Fault.DuplicateDelivery when index == _target:
                (await deliver().ConfigureAwait(false)).Dispose();
                return await deliver().ConfigureAwait(false);
            case Fault.OutOfOrder:
                await Task.Delay(TimeSpan.FromMilliseconds(Math.Max(0, 40 - (10 * index))), ct).ConfigureAwait(false);
                return await deliver().ConfigureAwait(false);
            default:
                return await deliver().ConfigureAwait(false);
        }
    }
}
