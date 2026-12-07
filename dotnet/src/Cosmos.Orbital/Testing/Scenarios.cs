using System.Reflection;
using System.Security.Cryptography;
using System.Text;

namespace Cosmos.Orbital.Testing;

/// <summary>Marks <c>Task Run(OrbitalTestHost host, CancellationToken ct)</c> as a consumer scenario.</summary>
[AttributeUsage(AttributeTargets.Method, Inherited = false)]
public sealed class SeismoScenarioAttribute : Attribute;

/// <summary>A sample application: its components, wiring and consumer scenarios.</summary>
public interface IOrbitalSample
{
    string Name { get; }

    void Configure(OrbitalOptions options);

    IReadOnlyList<Type> ScenarioTypes { get; }
}

/// <summary>One discovered scenario.</summary>
public sealed class Scenario
{
    private readonly MethodInfo _method;

    internal Scenario(MethodInfo method)
    {
        _method = method;
        Name = $"{method.DeclaringType!.Name}.{method.Name}";
    }

    public string Name { get; }

    public Type DeclaringType => _method.DeclaringType!;

    public async Task RunAsync(OrbitalTestHost host, CancellationToken ct)
    {
        var target = _method.IsStatic ? null : Activator.CreateInstance(_method.DeclaringType!);
        try
        {
            await ((Task)_method.Invoke(target, [host, ct])!).ConfigureAwait(false);
        }
        catch (TargetInvocationException ex) when (ex.InnerException is not null)
        {
            System.Runtime.ExceptionServices.ExceptionDispatchInfo.Capture(ex.InnerException).Throw();
        }
    }
}

public static class ScenarioCatalog
{
    public static IReadOnlyList<Scenario> Discover(IEnumerable<Type> types) =>
        types.SelectMany(t => t.GetMethods(BindingFlags.Public | BindingFlags.Instance | BindingFlags.Static))
            .Where(m => m.GetCustomAttribute<SeismoScenarioAttribute>() is not null)
            .Where(m => m.ReturnType == typeof(Task) && m.GetParameters().Select(p => p.ParameterType).SequenceEqual([typeof(OrbitalTestHost), typeof(CancellationToken)]))
            .Select(m => new Scenario(m))
            .OrderBy(s => s.Name, StringComparer.Ordinal)
            .ToList();

    /// <summary>Hash of the scenario names and the assemblies that define them.</summary>
    public static string SuiteSha256(IReadOnlyList<Scenario> scenarios)
    {
        ArgumentNullException.ThrowIfNull(scenarios);
        var sb = new StringBuilder();
        foreach (var asm in scenarios.Select(s => s.DeclaringType).Distinct().OrderBy(t => t.FullName, StringComparer.Ordinal))
        {
            sb.Append(PlacementRules.AssemblySha256(asm)).Append('\n');
        }

        foreach (var s in scenarios)
        {
            sb.Append(s.Name).Append('\n');
        }

        return Convert.ToHexStringLower(SHA256.HashData(Encoding.UTF8.GetBytes(sb.ToString())));
    }
}

/// <summary>Thrown by a scenario whose expectation does not hold.</summary>
public sealed class ScenarioFailedException : Exception
{
    public ScenarioFailedException(string message) : base(message) { }

    public ScenarioFailedException() { }

    public ScenarioFailedException(string message, Exception inner) : base(message, inner) { }
}

/// <summary>Minimal assertions for scenarios (no test framework dependency).</summary>
public static class Expect
{
    public static void True(bool condition, string what)
    {
        if (!condition)
        {
            throw new ScenarioFailedException($"expected {what}");
        }
    }

    public static void Equal<T>(T expected, T actual, string what)
    {
        if (!EqualityComparer<T>.Default.Equals(expected, actual))
        {
            throw new ScenarioFailedException($"{what}: expected {expected}, got {actual}");
        }
    }
}
