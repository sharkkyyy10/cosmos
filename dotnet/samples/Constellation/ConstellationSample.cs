using Cosmos.Orbital;
using Cosmos.Orbital.Testing;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Http.Resilience;

namespace Constellation;

/// <summary>
/// Four components with three planted hidden assumptions and one planted resilience bug: the
/// checkout -> pricing client has no timeout and no retry. <see cref="ResilientConstellationSample"/>
/// is the same application with that bug fixed.
/// </summary>
public class ConstellationSample : IOrbitalSample
{
    public virtual string Name => "constellation";

    public IReadOnlyList<Type> ScenarioTypes => [typeof(Scenarios)];

    protected virtual bool ResilientCheckoutPricing => false;

    public void Configure(OrbitalOptions options)
    {
        ArgumentNullException.ThrowIfNull(options);
        options.AddComponent<ICatalog, Catalog>();
        options.AddComponent<IPricing, Pricing>();
        options.AddComponent<ICart, Cart>();
        options.AddComponent<ICheckout, Checkout>(c => c.ReadsFrom("cart", CheckoutJson.Strict));
        options.ConfigureRemoteClient("cart", "catalog", b => b.AddStandardResilienceHandler(FastResilience));
        options.ConfigureRemoteClient("cart", "pricing", b => b.AddStandardResilienceHandler(FastResilience));
        options.ConfigureRemoteClient("checkout", "cart", b => b.AddStandardResilienceHandler(FastResilience));
        if (ResilientCheckoutPricing)
        {
            options.ConfigureRemoteClient("checkout", "pricing", b => b.AddStandardResilienceHandler(FastResilience));
        }
    }

    /// <summary>Standard resilience with timings small enough for in-memory fault runs.</summary>
    public static void FastResilience(HttpStandardResilienceOptions o)
    {
        ArgumentNullException.ThrowIfNull(o);
        o.AttemptTimeout.Timeout = TimeSpan.FromSeconds(1);
        o.TotalRequestTimeout.Timeout = TimeSpan.FromSeconds(5);
        o.CircuitBreaker.SamplingDuration = TimeSpan.FromSeconds(2);
        o.Retry.MaxRetryAttempts = 3;
        o.Retry.Delay = TimeSpan.FromMilliseconds(5);
        o.Retry.UseJitter = false;
        o.Retry.BackoffType = Polly.DelayBackoffType.Constant;
    }
}

/// <summary>The planted version with the standard resilience handler on checkout -> pricing.</summary>
public sealed class ResilientConstellationSample : ConstellationSample
{
    public override string Name => "constellation-resilient";

    protected override bool ResilientCheckoutPricing => true;
}

public sealed class Scenarios
{
    [SeismoScenario]
    public static async Task CartShowsNewestItem(OrbitalTestHost host, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(host);
        var cart = host.Get<ICart>();
        await cart.Add("sku-1", ct);
        await cart.Add("sku-3", ct);
        Expect.Equal("Chair", await cart.Newest(ct), "newest item");
    }

    [SeismoScenario]
    public static async Task CartSummaryShowsTotal(OrbitalTestHost host, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(host);
        var cart = host.Get<ICart>();
        await cart.Add("sku-1", ct);
        Expect.Equal("1 items, total 1.10 EUR", await cart.Summary(ct), "cart summary");
    }

    [SeismoScenario]
    public static async Task CheckoutPaysForCart(OrbitalTestHost host, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(host);
        var cart = host.Get<ICart>();
        await cart.Add("sku-1", ct);
        await cart.Add("sku-2", ct);
        var receipt = await host.Get<ICheckout>().Pay(ct);
        Expect.True(receipt.Accepted, "the quote to match the catalog prices");
        Expect.Equal(2, receipt.Items, "items paid");
        Expect.Equal(3.60m, receipt.Total, "total paid");
    }
}
