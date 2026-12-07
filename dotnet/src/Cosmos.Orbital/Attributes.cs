namespace Cosmos.Orbital;

/// <summary>Marks an interface as an Orbital component with a stable, lowercase name.</summary>
[AttributeUsage(AttributeTargets.Interface, Inherited = false)]
public sealed class ComponentAttribute(string name) : Attribute
{
    public string Name { get; } = name;
}

/// <summary>The array's order is part of the contract; Seismograph will not reorder it.</summary>
[AttributeUsage(AttributeTargets.Property | AttributeTargets.ReturnValue, Inherited = false)]
public sealed class OrderedAttribute : Attribute;

/// <summary>A timestamp may move by up to this many milliseconds without breaking the contract.</summary>
[AttributeUsage(AttributeTargets.Property, Inherited = false)]
public sealed class ToleranceAttribute(int milliseconds) : Attribute
{
    public int Milliseconds { get; } = milliseconds;
}

/// <summary>How a call crosses a component edge.</summary>
public enum BoundaryMode
{
    /// <summary>Direct in-process call (zero copy).</summary>
    Local,

    /// <summary>In-process, but arguments and results round-trip through System.Text.Json.</summary>
    LocalSerialized,

    /// <summary>HTTP + JSON through an HttpClient from IHttpClientFactory.</summary>
    Remote,
}
