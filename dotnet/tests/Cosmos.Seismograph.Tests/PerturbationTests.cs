using System.Text.Json.Nodes;
using Cosmos.Orbital;
using Cosmos.Seismograph;

namespace Cosmos.Seismograph.Tests;

public sealed class PerturbationTests
{
    public sealed record Line(string Sku, decimal Price, double Weight, string? Note);

    public sealed record Basket([property: Ordered] IReadOnlyList<Line> Fixed, IReadOnlyList<Line> Loose);

    private static JsonNode Sample() => JsonNode.Parse("""
        {"fixed":[{"sku":"a","price":1.10,"weight":1,"note":null},{"sku":"b","price":2,"weight":2.5,"note":"x"}],
         "loose":[{"sku":"c","price":3.00,"weight":3,"note":null},{"sku":"d","price":4.5,"weight":4,"note":"y"}]}
        """)!;

    [Fact]
    public void Reorder_skips_ordered_arrays()
    {
        var (node, changed) = Perturbations.Apply(Perturbation.ReorderArrays, Sample(), typeof(Basket), null, new Random(1));
        Assert.True(changed);
        Assert.Equal("a", node!["fixed"]![0]!["sku"]!.GetValue<string>());
        Assert.Equal("d", node["loose"]![0]!["sku"]!.GetValue<string>());
    }

    [Fact]
    public void Numeric_spelling_alternates_decimals_and_integral_doubles()
    {
        var (node, changed) = Perturbations.Apply(Perturbation.NumericSpelling, Sample(), typeof(Basket), null, new Random(1));
        Assert.True(changed);
        Assert.Equal("1.1", node!["fixed"]![0]!["price"]!.ToJsonString());
        Assert.Equal("2.0", node["fixed"]![1]!["price"]!.ToJsonString());
        Assert.Equal("1.0", node["fixed"]![0]!["weight"]!.ToJsonString());
        Assert.Equal("2.5", node["fixed"]![1]!["weight"]!.ToJsonString());
    }

    [Fact]
    public void Null_and_absent_swap_only_for_optional_properties()
    {
        var (node, _) = Perturbations.Apply(Perturbation.NullAbsent, Sample(), typeof(Basket), null, new Random(1));
        var first = node!["fixed"]![0]!.AsObject();
        Assert.False(first.ContainsKey("note"));
        Assert.True(first.ContainsKey("sku"));
    }

    [Fact]
    public void Unknown_property_is_added_to_every_object()
    {
        var (node, _) = Perturbations.Apply(Perturbation.UnknownProperty, Sample(), typeof(Basket), null, new Random(1));
        Assert.Equal(1, node!["__probe"]!.GetValue<int>());
        Assert.Equal(1, node["loose"]![1]!["__probe"]!.GetValue<int>());
    }

    [Fact]
    public void Timestamp_jitter_needs_a_declared_tolerance()
    {
        Assert.False(Perturbations.Declared(Perturbation.TimestampJitter, typeof(Basket)));
    }
}

public sealed class MorePerturbationTests
{
    public sealed record Stamp(string Id, [property: Tolerance(250)] DateTimeOffset At, DateTimeOffset Exact);

    [Fact]
    public void Shuffle_changes_property_order_only()
    {
        var node = JsonNode.Parse("""{"id":"a","at":"2026-01-01T00:00:00+00:00","exact":"2026-01-01T00:00:00+00:00"}""")!;
        var (shuffled, changed) = Perturbations.Apply(Perturbation.ShuffleProperties, node, typeof(Stamp), null, new Random(3));
        Assert.True(changed);
        Assert.NotEqual(node.ToJsonString(), shuffled!.ToJsonString());
        Assert.Equal(PinnedAssumption.Project(Perturbation.ReorderArrays, node), PinnedAssumption.Project(Perturbation.ReorderArrays, shuffled));
    }

    [Fact]
    public void Timestamp_jitter_moves_only_declared_timestamps_within_tolerance()
    {
        Assert.True(Perturbations.Declared(Perturbation.TimestampJitter, typeof(Stamp)));
        var node = JsonNode.Parse("""{"id":"a","at":"2026-01-01T00:00:00+00:00","exact":"2026-01-01T00:00:00+00:00"}""")!;
        var (j, changed) = Perturbations.Apply(Perturbation.TimestampJitter, node, typeof(Stamp), null, new Random(5));
        Assert.True(changed);
        var at = j!["at"]!.GetValue<DateTimeOffset>();
        var delta = Math.Abs((at - new DateTimeOffset(2026, 1, 1, 0, 0, 0, TimeSpan.Zero)).TotalMilliseconds);
        Assert.InRange(delta, 1, 250);
        Assert.Equal("2026-01-01T00:00:00+00:00", j["exact"]!.GetValue<string>());
    }
}
