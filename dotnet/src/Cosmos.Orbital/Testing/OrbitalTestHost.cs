using Microsoft.Extensions.DependencyInjection;

namespace Cosmos.Orbital.Testing;

/// <summary>An in-process Orbital host for scenarios, Seismograph and Visa runs.</summary>
public sealed class OrbitalTestHost : IAsyncDisposable, IDisposable
{
    private readonly ServiceProvider _provider;

    private OrbitalTestHost(ServiceProvider provider)
    {
        _provider = provider;
        Runtime = provider.GetRequiredService<OrbitalRuntime>();
    }

    public OrbitalRuntime Runtime { get; }

    public IServiceProvider Services => _provider;

    public static OrbitalTestHost Create(Action<OrbitalOptions> configure)
    {
        var services = new ServiceCollection();
        services.AddOrbital(configure);
        return new OrbitalTestHost(services.BuildServiceProvider(new ServiceProviderOptions { ValidateOnBuild = false }));
    }

    /// <summary>The component as a scenario sees it (the scenario's own edge is never perturbed).</summary>
    public T Get<T>() where T : class => Runtime.CreateBoundary<T>(OrbitalRuntime.Scenario);

    public ValueTask DisposeAsync() => _provider.DisposeAsync();

    public void Dispose() => _provider.Dispose();
}
