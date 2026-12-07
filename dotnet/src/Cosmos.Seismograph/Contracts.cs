using System.Globalization;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using Cosmos.Orbital;
using Cosmos.Orbital.Testing;

namespace Cosmos.Seismograph;

/// <summary>Writes and checks pinned-assumption contract tests.</summary>
public static class ContractWriter
{
    public static string Render(PinnedFinding pin, Type sampleType, string ns)
    {
        ArgumentNullException.ThrowIfNull(pin);
        ArgumentNullException.ThrowIfNull(sampleType);
        var f = pin.Finding;
        var cls = Path.GetFileName(f.ContractFile).Replace(".contract.cs", "", StringComparison.Ordinal);
        var what = PinnedAssumption.Describe(pin.Kind);
        var sb = new StringBuilder();
        sb.Append("// Pinned assumption found by Seismograph: ").Append(f.Consumer).Append(" relies on ").Append(f.Provider)
            .Append(' ').Append(what).Append(".\n");
        sb.Append("// It passes at baseline and fails under ").Append(f.Perturbation).Append(" in every seeded repeat.\n");
        sb.Append("// Either promote the assumption into the contract or fix ").Append(f.Consumer).Append(", then delete this file.\n");
        sb.Append("using Cosmos.Seismograph;\nusing Xunit;\n\n");
        sb.Append("namespace ").Append(ns).Append(";\n\n");
        sb.Append("[Trait(\"cosmos\", \"pinned-assumption\")]\n");
        sb.Append("public sealed class ").Append(cls).Append("\n{\n");
        sb.Append("    private const string Snapshot = \"\"\"\n        ").Append(pin.Snapshot).Append("\n        \"\"\";\n\n");
        sb.Append("    [Fact]\n");
        sb.Append("    public async Task ").Append(SeismographRunner.Pascal(f.Provider)).Append("_still_").Append(PinnedAssumption.Verb(pin.Kind)).Append("()\n    {\n");
        sb.Append("        await PinnedAssumption.VerifyAsync(\n");
        sb.Append("            new ").Append(sampleType.FullName).Append("(),\n");
        sb.Append("            \"").Append(pin.Scenario).Append("\",\n");
        sb.Append("            \"").Append(f.Provider).Append("\",\n");
        sb.Append("            \"").Append(f.Consumer).Append("\",\n");
        sb.Append("            Perturbation.").Append(pin.Kind.ToString()).Append(",\n");
        sb.Append("            Snapshot);\n    }\n}\n");
        return sb.ToString();
    }
}

/// <summary>Re-runs a scenario and checks the provider still behaves the way the consumer assumes.</summary>
public static class PinnedAssumption
{
    public static string Describe(Perturbation p) => p switch
    {
        Perturbation.ReorderArrays => "returning arrays in their current order",
        Perturbation.UnknownProperty => "never adding properties to its responses",
        Perturbation.ShuffleProperties => "keeping the current property order",
        Perturbation.NumericSpelling => "spelling numbers exactly as it does now (for example 1.10, not 1.1)",
        Perturbation.NullAbsent => "choosing between null and an absent property exactly as it does now",
        Perturbation.TimestampJitter => "returning exact timestamps",
        _ => throw new ArgumentOutOfRangeException(nameof(p)),
    };

    public static string Verb(Perturbation p) => p switch
    {
        Perturbation.ReorderArrays => "keeps_array_order",
        Perturbation.UnknownProperty => "sends_no_extra_properties",
        Perturbation.ShuffleProperties => "keeps_property_order",
        Perturbation.NumericSpelling => "spells_numbers_the_same",
        Perturbation.NullAbsent => "keeps_null_and_absent_apart",
        Perturbation.TimestampJitter => "returns_exact_timestamps",
        _ => throw new ArgumentOutOfRangeException(nameof(p)),
    };

    public static async Task VerifyAsync(IOrbitalSample sample, string scenario, string provider, string consumer, Perturbation p, string snapshot, CancellationToken ct = default)
    {
        ArgumentNullException.ThrowIfNull(sample);
        var s = ScenarioCatalog.Discover(sample.ScenarioTypes).Single(x => x.Name == scenario);
        var recorder = new ResponseRecorder();
        await using (var host = OrbitalTestHost.Create(o =>
        {
            sample.Configure(o);
            o.DefaultMode = BoundaryMode.LocalSerialized;
            o.Interceptors.Add(recorder);
        }))
        {
            await s.RunAsync(host, ct).ConfigureAwait(false);
        }

        var expected = Project(p, JsonNode.Parse(snapshot));
        var actual = Project(p, JsonNode.Parse(recorder.Snapshot(consumer, provider)));
        if (expected != actual)
        {
            throw new ScenarioFailedException($"{provider} no longer matches what {consumer} assumes ({Describe(p)}).\nexpected: {expected}\nactual:   {actual}");
        }
    }

    /// <summary>The part of a response the assumption depends on, as a canonical string.</summary>
    public static string Project(Perturbation p, JsonNode? node) => p switch
    {
        Perturbation.ReorderArrays => Canonical(node, sortProperties: true),
        Perturbation.UnknownProperty => string.Join("\n", Paths(node, "$").Order(StringComparer.Ordinal)),
        Perturbation.NumericSpelling => string.Join(",", Numbers(node)),
        _ => node?.ToJsonString() ?? "null",
    };

    private static string Canonical(JsonNode? node, bool sortProperties) => node switch
    {
        JsonObject o => "{" + string.Join(",", (sortProperties ? o.OrderBy(kv => kv.Key, StringComparer.Ordinal) : o.AsEnumerable())
            .Select(kv => JsonSerializer.Serialize(kv.Key) + ":" + Canonical(kv.Value, sortProperties))) + "}",
        JsonArray a => "[" + string.Join(",", a.Select(x => Canonical(x, sortProperties))) + "]",
        null => "null",
        _ => node.ToJsonString(),
    };

    private static IEnumerable<string> Paths(JsonNode? node, string at) => node switch
    {
        JsonObject o => o.SelectMany(kv => Paths(kv.Value, $"{at}.{kv.Key}").Prepend($"{at}.{kv.Key}")),
        JsonArray a => a.SelectMany((x, i) => Paths(x, $"{at}[{i.ToString(CultureInfo.InvariantCulture)}]")),
        _ => [],
    };

    private static IEnumerable<string> Numbers(JsonNode? node) => node switch
    {
        JsonObject o => o.SelectMany(kv => Numbers(kv.Value)),
        JsonArray a => a.SelectMany(Numbers),
        JsonValue v when v.GetValueKind() == JsonValueKind.Number => [v.ToJsonString()],
        _ => [],
    };
}
