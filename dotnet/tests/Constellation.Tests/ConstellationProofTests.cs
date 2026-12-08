using Cosmos.Orbital;
using Cosmos.Orbital.Testing;
using Cosmos.Seismograph;
using Cosmos.Visa;

namespace Constellation.Tests;

/// <summary>The end-to-end proof: planted assumptions found exactly, the planted resilience bug denied.</summary>
public sealed class ConstellationProofTests
{
    private static readonly string ContractsDir = Path.Combine(AppContext.BaseDirectory, "..", "..", "..", "Contracts");

    [Fact]
    public async Task Seismograph_finds_exactly_the_three_planted_assumptions()
    {
        var (report, _) = await new SeismographRunner(new ConstellationSample(), 7).RunAsync("test", CancellationToken.None);
        var found = report.Findings.Select(f => $"{f.Provider}->{f.Consumer}:{f.Perturbation}").Order(StringComparer.Ordinal).ToList();
        Assert.Equal(["cart->checkout:unknown-property", "catalog->cart:reorder-arrays", "pricing->cart:numeric-spelling"], found);
        Assert.Equal(3, report.Scenarios.Count);
    }

    [Fact]
    public async Task The_committed_contract_tests_are_exactly_what_Seismograph_emits()
    {
        var (_, pins) = await new SeismographRunner(new ConstellationSample(), 7).RunAsync("test", CancellationToken.None);
        var committed = Directory.GetFiles(ContractsDir, "*.contract.cs").Select(f => Path.GetFileName(f)).Order(StringComparer.Ordinal).ToList();
        Assert.Equal(pins.Select(p => Path.GetFileName(p.Finding.ContractFile)).Order(StringComparer.Ordinal).ToList(), committed);
        foreach (var pin in pins)
        {
            var expected = ContractWriter.Render(pin, typeof(ConstellationSample), "Constellation.Tests.Contracts");
            var actual = await File.ReadAllTextAsync(Path.Combine(ContractsDir, Path.GetFileName(pin.Finding.ContractFile)));
            Assert.Equal(expected, actual);
        }
    }

    [Fact]
    public async Task A_pinned_contract_fails_when_the_provider_changes_the_assumed_behaviour()
    {
        var (_, pins) = await new SeismographRunner(new ConstellationSample(), 7).RunAsync("test", CancellationToken.None);
        var pin = pins.Single(p => p.Kind == Perturbation.ReorderArrays);
        var reversed = System.Text.Json.Nodes.JsonNode.Parse(pin.Snapshot)!.AsArray().Select(r => r!.AsArray().Reverse().Select(x => x!.DeepClone()).ToArray());
        var changed = new System.Text.Json.Nodes.JsonArray(reversed.Select(a => (System.Text.Json.Nodes.JsonNode)new System.Text.Json.Nodes.JsonArray(a)).ToArray()).ToJsonString();
        await Assert.ThrowsAsync<ScenarioFailedException>(() =>
            PinnedAssumption.VerifyAsync(new ConstellationSample(), pin.Scenario, "catalog", "cart", Perturbation.ReorderArrays, changed));
    }

    [Fact]
    public async Task Visa_denies_checkout_to_pricing_until_the_resilience_handler_is_added()
    {
        var planted = await new VisaRunner(new ConstellationSample(), 7).RunAllAsync("test", CancellationToken.None);
        var denied = Assert.Single(planted, v => !v.Granted);
        Assert.Equal(("checkout", "pricing"), (denied.Caller, denied.Callee));
        Assert.Equal(["connection-reset", "http503", "timeout"], denied.Results.Where(r => !r.Passed).Select(r => r.Fault).Distinct().Order(StringComparer.Ordinal));

        var fixedVisas = await new VisaRunner(new ResilientConstellationSample(), 7).RunAllAsync("test", CancellationToken.None);
        Assert.All(fixedVisas, v => Assert.True(v.Granted, $"{v.Caller} -> {v.Callee}"));
    }

    [Fact]
    public async Task Orbital_refuses_an_unvisaed_remote_edge_and_starts_with_a_valid_visa()
    {
        var units = new[] { new PlacementUnit("shop", ["catalog", "cart", "checkout"]), new PlacementUnit("prices", ["pricing"]) };
        var without = new Placement(1, units, [new PlacementEdge("checkout", "pricing", BoundaryMode.Remote), new PlacementEdge("cart", "pricing", BoundaryMode.Remote, null)]);
        var ex = Assert.Throws<OrbitalPlacementException>(() => OrbitalTestHost.Create(o =>
        {
            new ResilientConstellationSample().Configure(o);
            o.Placement = without;
        }));
        Assert.Contains("checkout -> pricing is Remote but has no Visa", ex.Message, StringComparison.Ordinal);

        var visas = await new VisaRunner(new ResilientConstellationSample(), 7).RunAllAsync("test", CancellationToken.None);
        VisaStamp Stamp(string caller) => visas.Single(v => v.Caller == caller && v.Callee == "pricing").Stamp();
        var with = without with { Edges = [new PlacementEdge("checkout", "pricing", BoundaryMode.Remote, Stamp("checkout")), new PlacementEdge("cart", "pricing", BoundaryMode.Remote, Stamp("cart"))] };
        await using var host = OrbitalTestHost.Create(o =>
        {
            new ResilientConstellationSample().Configure(o);
            o.Placement = with;
            o.RemoteHandler = (sp, _, _) => new InMemoryTransport((OrbitalRuntime)sp.GetService(typeof(OrbitalRuntime))!);
        });
        var cart = host.Get<ICart>();
        await cart.Add("sku-2", CancellationToken.None);
        var receipt = await host.Get<ICheckout>().Pay(CancellationToken.None);
        Assert.True(receipt.Accepted);
        Assert.Contains(host.Runtime.Telemetry.Snapshot(), e => (e.Caller, e.Callee) == ("checkout", "pricing"));

        var stale = with with { Edges = [new PlacementEdge("checkout", "pricing", BoundaryMode.Remote, Stamp("checkout") with { CalleeAssemblySha256 = new string('0', 64) }), with.Edges[1]] };
        Assert.Throws<OrbitalPlacementException>(() => OrbitalTestHost.Create(o =>
        {
            new ResilientConstellationSample().Configure(o);
            o.Placement = stale;
        }));
    }
}
