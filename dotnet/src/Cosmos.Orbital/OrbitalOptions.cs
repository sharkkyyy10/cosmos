using System.Reflection;
using System.Text.Json;
using Microsoft.Extensions.DependencyInjection;

namespace Cosmos.Orbital;

/// <summary>One registered component.</summary>
public sealed class ComponentDescriptor
{
    internal ComponentDescriptor(Type contract, Type implementation)
    {
        var attr = contract.GetCustomAttribute<ComponentAttribute>()
            ?? throw new ArgumentException($"{contract.Name} is not marked [Component(\"name\")]", nameof(contract));
        if (!contract.IsInterface)
        {
            throw new ArgumentException($"{contract.Name} must be an interface", nameof(contract));
        }

        var dupes = contract.GetMethods().GroupBy(m => m.Name).Where(g => g.Count() > 1).Select(g => g.Key).ToList();
        if (dupes.Count > 0)
        {
            throw new ArgumentException($"{contract.Name} overloads {string.Join(", ", dupes)}; component methods need unique names", nameof(contract));
        }

        Name = attr.Name;
        Contract = contract;
        Implementation = implementation;
    }

    public string Name { get; }

    public Type Contract { get; }

    public Type Implementation { get; }

    internal Dictionary<string, Action<JsonSerializerOptions>> Reads { get; } = new(StringComparer.Ordinal);

    internal JsonSerializerOptions OptionsFor(string callee)
    {
        if (!Reads.TryGetValue(callee, out var configure))
        {
            return OrbitalJson.Payload;
        }

        var o = new JsonSerializerOptions(OrbitalJson.Payload);
        configure(o);
        o.MakeReadOnly(populateMissingResolver: true);
        return o;
    }
}

/// <summary>Fluent configuration of one component.</summary>
public sealed class ComponentBuilder
{
    internal ComponentBuilder(ComponentDescriptor descriptor) => Descriptor = descriptor;

    internal ComponentDescriptor Descriptor { get; }

    /// <summary>JSON settings this component uses when it reads what <paramref name="callee"/> returns.</summary>
    public ComponentBuilder ReadsFrom(string callee, Action<JsonSerializerOptions> configure)
    {
        Descriptor.Reads[callee] = configure;
        return this;
    }
}

/// <summary>Configuration for <see cref="OrbitalServiceCollectionExtensions.AddOrbital"/>.</summary>
public sealed class OrbitalOptions
{
    private readonly Dictionary<(string Caller, string Callee), BoundaryMode> _modes = [];

    internal List<ComponentDescriptor> Components { get; } = [];

    internal Dictionary<(string Caller, string Callee), Action<IHttpClientBuilder>> RemoteClients { get; } = [];

    /// <summary>Placement to enforce. When null, every edge uses <see cref="DefaultMode"/>.</summary>
    public Placement? Placement { get; set; }

    /// <summary>Mode for edges the placement does not mention.</summary>
    public BoundaryMode DefaultMode { get; set; } = BoundaryMode.Local;

    /// <summary>Allow Remote edges without a Visa (Development only; every such call logs a warning).</summary>
    public bool AllowUnvisaed { get; set; }

    /// <summary>Base address per callee for Remote edges (default <c>http://{name}.orbital/</c>).</summary>
    public Dictionary<string, Uri> Endpoints { get; } = new(StringComparer.Ordinal);

    /// <summary>Replace the transport of Remote edges (tests and Visas use an in-memory transport).</summary>
    public Func<IServiceProvider, string, string, HttpMessageHandler>? RemoteHandler { get; set; }

    /// <summary>Observers and rewriters of serialized responses.</summary>
    public List<IBoundaryInterceptor> Interceptors { get; } = [];

    public OrbitalOptions AddComponent<TContract, TImplementation>(Action<ComponentBuilder>? configure = null)
        where TContract : class
        where TImplementation : class, TContract
    {
        var d = new ComponentDescriptor(typeof(TContract), typeof(TImplementation));
        if (Components.Any(c => c.Name == d.Name))
        {
            throw new ArgumentException($"component '{d.Name}' is registered twice");
        }

        configure?.Invoke(new ComponentBuilder(d));
        Components.Add(d);
        return this;
    }

    /// <summary>Force the mode of one edge (overrides the placement; used by test hosts).</summary>
    public OrbitalOptions Edge(string caller, string callee, BoundaryMode mode)
    {
        _modes[(caller, callee)] = mode;
        return this;
    }

    /// <summary>Configure the HttpClient of one Remote edge, for example with a resilience handler.</summary>
    public OrbitalOptions ConfigureRemoteClient(string caller, string callee, Action<IHttpClientBuilder> configure)
    {
        RemoteClients[(caller, callee)] = configure;
        return this;
    }

    internal BoundaryMode ModeOf(string caller, string callee)
    {
        if (_modes.TryGetValue((caller, callee), out var forced))
        {
            return forced;
        }

        return Placement?.Find(caller, callee)?.Mode ?? DefaultMode;
    }

    internal IEnumerable<(string Caller, string Callee)> ForcedEdges => _modes.Keys;
}
