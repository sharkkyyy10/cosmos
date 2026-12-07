using Cosmos.Orbital;
using Cosmos.Orbital.Testing;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Http.Resilience;

namespace Constellation;

/// <summary>The sample application Seismograph, Visa and the tests run against.</summary>
public sealed class ConstellationSample : IOrbitalSample
{
    public string Name => "constellation";

    public IReadOnlyList<Type> ScenarioTypes => [typeof(Scenarios)];

    public void Configure(OrbitalOptions options)
    {
        ArgumentNullException.ThrowIfNull(options);
        options.AddComponent<ICatalog, Catalog>();
        options.AddComponent<ICart, Cart>();
        options.ConfigureRemoteClient("cart", "catalog", b => b.AddStandardResilienceHandler(FastResilience));
    }

    /// <summary>Standard resilience with timings small enough for in-memory fault runs.</summary>
    public static void FastResilience(HttpStandardResilienceOptions o)
    {
        ArgumentNullException.ThrowIfNull(o);
        o.AttemptTimeout.Timeout = TimeSpan.FromMilliseconds(250);
        o.TotalRequestTimeout.Timeout = TimeSpan.FromSeconds(2);
        o.CircuitBreaker.SamplingDuration = TimeSpan.FromSeconds(1);
        o.Retry.MaxRetryAttempts = 3;
        o.Retry.Delay = TimeSpan.FromMilliseconds(5);
        o.Retry.UseJitter = false;
        o.Retry.BackoffType = Polly.DelayBackoffType.Constant;
    }
}

public sealed class Scenarios
{
    [SeismoScenario]
    public static async Task CartListsProductNames(OrbitalTestHost host, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(host);
        var cart = host.Get<ICart>();
        await cart.Add("sku-2", ct);
        await cart.Add("sku-1", ct);
        var names = await cart.Names(ct);
        Expect.Equal("Desk,Lamp", string.Join(',', names), "cart names");
    }
}
