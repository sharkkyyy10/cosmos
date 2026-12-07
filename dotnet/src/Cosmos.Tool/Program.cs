using System.Text.Json;
using Cosmos.Orbital;
using Cosmos.Orbital.Testing;
using Cosmos.Seismograph;
using Cosmos.Tool;
using Cosmos.Visa;

return await Cli.RunAsync(args).ConfigureAwait(false);

namespace Cosmos.Tool
{
    internal static class Cli
    {
        private const string Usage = """
            usage:
              cosmos-tool visa --sample constellation --seed N --out DIR
              cosmos-tool seismo --sample constellation --seed N --out DIR
              cosmos-tool placement-check FILE [--sample constellation]
            """;

        public static async Task<int> RunAsync(string[] args)
        {
            try
            {
                if (args.Length == 0)
                {
                    await Console.Error.WriteLineAsync(Usage).ConfigureAwait(false);
                    return 2;
                }

                var opts = Parse(args.Skip(1).ToArray(), out var positional);
                using var cts = new CancellationTokenSource(TimeSpan.FromMinutes(10));
                return args[0] switch
                {
                    "visa" => await VisaAsync(opts, cts.Token).ConfigureAwait(false),
                    "seismo" => await SeismoAsync(opts, cts.Token).ConfigureAwait(false),
                    "placement-check" => await PlacementCheckAsync(positional, opts).ConfigureAwait(false),
                    _ => await UnknownAsync(args[0]).ConfigureAwait(false),
                };
            }
            catch (ArgumentException ex)
            {
                await Console.Error.WriteLineAsync($"error: {ex.Message}\n{Usage}").ConfigureAwait(false);
                return 2;
            }
        }

        private static async Task<int> UnknownAsync(string cmd)
        {
            await Console.Error.WriteLineAsync($"unknown command '{cmd}'\n{Usage}").ConfigureAwait(false);
            return 2;
        }

        private static Dictionary<string, string> Parse(string[] args, out List<string> positional)
        {
            var d = new Dictionary<string, string>(StringComparer.Ordinal);
            positional = [];
            for (var i = 0; i < args.Length; i++)
            {
                if (args[i].StartsWith("--", StringComparison.Ordinal))
                {
                    if (i + 1 >= args.Length)
                    {
                        throw new ArgumentException($"{args[i]} needs a value");
                    }

                    d[args[i][2..]] = args[++i];
                }
                else
                {
                    positional.Add(args[i]);
                }
            }

            return d;
        }

        internal static IOrbitalSample Sample(Dictionary<string, string> opts)
        {
            var name = opts.GetValueOrDefault("sample", "constellation");
            return name switch
            {
                "constellation" => new Constellation.ConstellationSample(),
                _ => throw new ArgumentException($"unknown sample '{name}'"),
            };
        }

        private static int Seed(Dictionary<string, string> opts) =>
            int.Parse(opts.GetValueOrDefault("seed", "7"), System.Globalization.CultureInfo.InvariantCulture);

        private static string Out(Dictionary<string, string> opts) =>
            opts.TryGetValue("out", out var o) ? o : throw new ArgumentException("--out is required");

        private static async Task<int> VisaAsync(Dictionary<string, string> opts, CancellationToken ct)
        {
            var sample = Sample(opts);
            var seed = Seed(opts);
            var dir = Directory.CreateDirectory(Out(opts)).FullName;
            var command = $"cosmos-tool visa --sample {sample.Name} --seed {seed}";
            var docs = await new VisaRunner(sample, seed).RunAllAsync(command, ct).ConfigureAwait(false);
            foreach (var d in docs)
            {
                var path = Path.Combine(dir, $"visa-{d.Caller}-{d.Callee}.json");
                await File.WriteAllTextAsync(path, JsonSerializer.Serialize(d, OrbitalJson.Documents) + "\n", ct).ConfigureAwait(false);
                Console.WriteLine($"{(d.Granted ? "granted" : "denied ")} {d.Caller} -> {d.Callee} ({d.Results.Count(r => r.Passed)}/{d.Results.Count} runs passed)");
            }

            return 0;
        }

        private static async Task<int> SeismoAsync(Dictionary<string, string> opts, CancellationToken ct)
        {
            var sample = Sample(opts);
            var seed = Seed(opts);
            var dir = Directory.CreateDirectory(Out(opts)).FullName;
            var command = $"cosmos-tool seismo --sample {sample.Name} --seed {seed}";
            var (report, pins) = await new SeismographRunner(sample, seed).RunAsync(command, ct).ConfigureAwait(false);
            await File.WriteAllTextAsync(Path.Combine(dir, "findings.json"), JsonSerializer.Serialize(report, OrbitalJson.Documents) + "\n", ct).ConfigureAwait(false);
            var ns = opts.GetValueOrDefault("namespace", "Constellation.Tests.Contracts");
            foreach (var pin in pins)
            {
                var path = Path.Combine(dir, pin.Finding.ContractFile);
                Directory.CreateDirectory(Path.GetDirectoryName(path)!);
                await File.WriteAllTextAsync(path, ContractWriter.Render(pin, sample.GetType(), ns), ct).ConfigureAwait(false);
            }

            Console.WriteLine($"{report.Scenarios.Count} scenarios, {report.Findings.Count} hidden assumptions");
            foreach (var f in report.Findings)
            {
                Console.WriteLine($"  {f.Provider} -> {f.Consumer}: {f.Perturbation} ({f.ContractFile})");
            }

            return 0;
        }

        private static async Task<int> PlacementCheckAsync(List<string> positional, Dictionary<string, string> opts)
        {
            if (positional.Count != 1)
            {
                throw new ArgumentException("placement-check needs exactly one file");
            }

            Placement placement;
            try
            {
                placement = Placement.Load(positional[0]);
            }
            catch (Exception ex) when (ex is JsonException or IOException or OrbitalPlacementException)
            {
                await Console.Error.WriteLineAsync($"✖ {positional[0]}: {ex.Message}").ConfigureAwait(false);
                return 1;
            }

            await using var host = OrbitalTestHost.Create(Sample(opts).Configure);
            var errors = PlacementRules.Validate(placement, host.Runtime.Implementations, placement.AllowUnvisaed);
            if (errors.Count > 0)
            {
                foreach (var e in errors)
                {
                    await Console.Error.WriteLineAsync($"✖ {e}").ConfigureAwait(false);
                }

                return 1;
            }

            var remote = placement.Edges.Count(e => e.Mode == BoundaryMode.Remote);
            Console.WriteLine($"✔ {positional[0]}: {placement.Units.Count} units, {placement.Edges.Count} edges ({remote} remote, all with granted Visas)");
            return 0;
        }
    }
}
