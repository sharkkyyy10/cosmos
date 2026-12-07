using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Routing;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;

namespace Cosmos.Orbital;

public static class OrbitalServiceCollectionExtensions
{
    /// <summary>Register Orbital, its components and one HttpClient per possible Remote edge.</summary>
    public static IServiceCollection AddOrbital(this IServiceCollection services, Action<OrbitalOptions> configure)
    {
        ArgumentNullException.ThrowIfNull(configure);
        var options = new OrbitalOptions();
        configure(options);
        services.AddSingleton(options);
        services.AddLogging();
        services.AddHttpClient();
        var callers = options.Components.Select(c => c.Name).Append(OrbitalRuntime.Host).Append(OrbitalRuntime.Scenario).ToList();
        foreach (var caller in callers)
        {
            foreach (var callee in options.Components)
            {
                var name = callee.Name;
                var builder = services.AddHttpClient(OrbitalRuntime.ClientName(caller, name), c =>
                    c.BaseAddress = options.Endpoints.TryGetValue(name, out var uri) ? uri : new Uri($"http://{name}.orbital/"));
                if (options.RemoteHandler is { } handler)
                {
                    var from = caller;
                    builder.ConfigurePrimaryHttpMessageHandler(sp => handler(sp, from, name));
                }

                if (options.RemoteClients.TryGetValue((caller, name), out var extra))
                {
                    extra(builder);
                }
            }
        }

        services.AddSingleton<OrbitalRuntime>();
        services.AddSingleton<OrbitalDispatcher>();
        foreach (var d in options.Components)
        {
            var contract = d.Contract;
            services.AddSingleton(contract, sp => sp.GetRequiredService<OrbitalRuntime>().CreateBoundary(contract, OrbitalRuntime.Host));
        }

        services.AddHostedService<OrbitalGate>();
        return services;
    }

    /// <summary>Serve this process's components to Remote callers at <c>POST /orbital/{component}/{method}</c>.</summary>
    public static IEndpointConventionBuilder MapOrbital(this IEndpointRouteBuilder endpoints) =>
        endpoints.MapPost("/orbital/{component}/{method}", async (HttpContext ctx, string component, string method, OrbitalDispatcher dispatcher) =>
        {
            using var reader = new StreamReader(ctx.Request.Body);
            var body = await reader.ReadToEndAsync(ctx.RequestAborted).ConfigureAwait(false);
            var json = await dispatcher.DispatchAsync(component, method, body, ctx.RequestAborted).ConfigureAwait(false);
            return Results.Content(json, "application/json");
        });
}

/// <summary>Resolves the runtime when the host starts, so an invalid placement stops startup.</summary>
internal sealed class OrbitalGate(OrbitalRuntime runtime) : IHostedService
{
    public Task StartAsync(CancellationToken cancellationToken)
    {
        _ = runtime.Components.Count;
        return Task.CompletedTask;
    }

    public Task StopAsync(CancellationToken cancellationToken) => Task.CompletedTask;
}
