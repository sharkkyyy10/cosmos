using Constellation;
using Cosmos.Orbital;
using Cosmos.Orbital.Testing;

namespace Cosmos.Orbital.Tests;

public sealed class BoundaryTests
{
    private static readonly string[] Skus = ["sku-3", "sku-1"];

    [Theory]
    [InlineData(BoundaryMode.Local)]
    [InlineData(BoundaryMode.LocalSerialized)]
    public async Task Every_mode_returns_the_same_result(BoundaryMode mode)
    {
        await using var host = OrbitalTestHost.Create(o =>
        {
            new ConstellationSample().Configure(o);
            o.DefaultMode = mode;
        });
        var cart = host.Get<ICart>();
        foreach (var s in Skus)
        {
            await cart.Add(s, CancellationToken.None);
        }

        Assert.Equal("Chair", await cart.Newest(CancellationToken.None));
        Assert.Equal("2 items, total 76.10 EUR", await cart.Summary(CancellationToken.None));
    }

    [Fact]
    public async Task Remote_mode_goes_through_the_transport()
    {
        await using var host = OrbitalTestHost.Create(o =>
        {
            new ConstellationSample().Configure(o);
            o.AllowUnvisaed = true;
            o.Edge("cart", "catalog", BoundaryMode.Remote);
            o.RemoteHandler = (sp, _, _) => new InMemoryTransport((OrbitalRuntime)sp.GetService(typeof(OrbitalRuntime))!);
        });
        var cart = host.Get<ICart>();
        await cart.Add("sku-2", CancellationToken.None);
        Assert.Equal("Desk", await cart.Newest(CancellationToken.None));
        var edge = Assert.Single(host.Runtime.Telemetry.Snapshot());
        Assert.Equal(("cart", "catalog", 1L), (edge.Caller, edge.Callee, edge.Calls));
        Assert.True(edge.Bytes > 0);
    }

    [Fact]
    public void A_remote_edge_without_a_visa_is_refused_at_startup()
    {
        var placement = new Placement(1, [new PlacementUnit("a", ["cart"]), new PlacementUnit("b", ["catalog"])],
            [new PlacementEdge("cart", "catalog", BoundaryMode.Remote)]);
        var ex = Assert.Throws<OrbitalPlacementException>(() => OrbitalTestHost.Create(o =>
        {
            new ConstellationSample().Configure(o);
            o.Placement = placement;
        }));
        Assert.Contains("cart -> catalog", ex.Message, StringComparison.Ordinal);
        Assert.Contains("cosmos.Tool -- visa".Replace("cosmos", "Cosmos", StringComparison.Ordinal), ex.Message, StringComparison.Ordinal);
    }

    [Fact]
    public void A_local_edge_across_units_is_a_violation()
    {
        var placement = new Placement(1, [new PlacementUnit("a", ["cart"]), new PlacementUnit("b", ["catalog"])],
            [new PlacementEdge("cart", "catalog", BoundaryMode.Local)]);
        var errors = PlacementRules.Validate(placement, new Dictionary<string, Type> { ["cart"] = typeof(Cart), ["catalog"] = typeof(Catalog) }, false);
        Assert.Contains(errors, e => e.Contains("must be Remote", StringComparison.Ordinal));
    }
}

public sealed class PlacementLoadingTests
{
    [Fact]
    public void Placement_json_written_by_the_python_reference_loads()
    {
        const string json = """
            {"placement_version": 1, "units": [{"name": "unit-0", "components": ["cart", "catalog"]}],
             "edges": [{"caller": "cart", "callee": "catalog", "mode": "Local", "visa": null}],
             "evidence": {"theta_mi_bits": 0.05}, "generated_by": "cosmos place --synthetic --seed 7"}
            """;
        var p = Placement.Parse(json);
        Assert.Equal(BoundaryMode.Local, Assert.Single(p.Edges).Mode);
        Assert.Equal(["cart", "catalog"], Assert.Single(p.Units).Components);
        Assert.Empty(PlacementRules.Validate(p, new Dictionary<string, Type> { ["cart"] = typeof(Constellation.Cart), ["catalog"] = typeof(Constellation.Catalog) }, false));
    }

    [Fact]
    public void Unknown_and_unplaced_components_are_violations()
    {
        var p = new Placement(1, [new PlacementUnit("u", ["cart", "ghost"])], []);
        var errors = PlacementRules.Validate(p, new Dictionary<string, Type> { ["cart"] = typeof(Constellation.Cart), ["catalog"] = typeof(Constellation.Catalog) }, false);
        Assert.Contains(errors, e => e.Contains("unknown component 'ghost'", StringComparison.Ordinal));
        Assert.Contains(errors, e => e.Contains("'catalog' is not placed", StringComparison.Ordinal));
    }
}
