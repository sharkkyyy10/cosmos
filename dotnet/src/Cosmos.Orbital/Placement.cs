using System.Security.Cryptography;
using System.Text.Json;

namespace Cosmos.Orbital;

/// <summary>placement.json: units, edge modes and the Visa stamp each Remote edge relies on.</summary>
public sealed record Placement(
    int PlacementVersion,
    IReadOnlyList<PlacementUnit> Units,
    IReadOnlyList<PlacementEdge> Edges,
    bool AllowUnvisaed = false)
{
    public static Placement Load(string path) => Parse(File.ReadAllText(path));

    public static Placement Parse(string json) =>
        JsonSerializer.Deserialize<Placement>(json, OrbitalJson.Documents)
        ?? throw new OrbitalPlacementException("placement.json is empty");

    public PlacementEdge? Find(string caller, string callee) =>
        Edges.FirstOrDefault(e => e.Caller == caller && e.Callee == callee);
}

public sealed record PlacementUnit(string Name, IReadOnlyList<string> Components);

public sealed record PlacementEdge(string Caller, string Callee, BoundaryMode Mode, VisaStamp? Visa = null);

/// <summary>The part of a Visa that placement.json carries for the startup gate.</summary>
public sealed record VisaStamp(
    string Verdict,
    string CallerAssemblySha256,
    string CalleeAssemblySha256,
    string ScenarioSuiteSha256,
    int Seed);

/// <summary>Thrown when a placement violates the rules Orbital enforces at startup.</summary>
public sealed class OrbitalPlacementException : Exception
{
    public OrbitalPlacementException(string message) : base(message) { }

    public OrbitalPlacementException(string message, Exception inner) : base(message, inner) { }

    public OrbitalPlacementException() { }
}

/// <summary>The rules shared by Orbital's startup gate and <c>Cosmos.Tool placement-check</c>.</summary>
public static class PlacementRules
{
    public const string VisaCommand =
        "dotnet run --project dotnet/src/Cosmos.Tool -- visa --sample <sample> --seed <n> --out <dir>";

    public static string AssemblySha256(Type type)
    {
        var location = type.Assembly.Location;
        if (string.IsNullOrEmpty(location))
        {
            return Convert.ToHexStringLower(SHA256.HashData(type.Assembly.ManifestModule.ModuleVersionId.ToByteArray()));
        }

        using var stream = File.OpenRead(location);
        return Convert.ToHexStringLower(SHA256.HashData(stream));
    }

    /// <summary>Every violation of the placement rules; empty means the placement is acceptable.</summary>
    public static IReadOnlyList<string> Validate(
        Placement placement,
        IReadOnlyDictionary<string, Type> implementations,
        bool allowUnvisaed)
    {
        ArgumentNullException.ThrowIfNull(placement);
        ArgumentNullException.ThrowIfNull(implementations);
        var errors = new List<string>();
        if (placement.PlacementVersion != 1)
        {
            errors.Add($"placement_version must be 1 (found {placement.PlacementVersion})");
        }

        var unitOf = new Dictionary<string, string>(StringComparer.Ordinal);
        foreach (var unit in placement.Units)
        {
            foreach (var c in unit.Components)
            {
                if (!implementations.ContainsKey(c))
                {
                    errors.Add($"unit '{unit.Name}' names unknown component '{c}'");
                }
                else if (!unitOf.TryAdd(c, unit.Name))
                {
                    errors.Add($"component '{c}' is placed in more than one unit");
                }
            }
        }

        foreach (var c in implementations.Keys.Where(c => !unitOf.ContainsKey(c)).Order(StringComparer.Ordinal))
        {
            errors.Add($"component '{c}' is not placed in any unit");
        }

        var seen = new HashSet<(string, string)>();
        foreach (var e in placement.Edges)
        {
            var name = $"{e.Caller} -> {e.Callee}";
            if (!seen.Add((e.Caller, e.Callee)))
            {
                errors.Add($"edge {name} appears twice");
            }

            if (!implementations.TryGetValue(e.Caller, out var callerType) || !implementations.TryGetValue(e.Callee, out var calleeType))
            {
                errors.Add($"edge {name} names an unknown component");
                continue;
            }

            var crosses = unitOf.TryGetValue(e.Caller, out var u1) && unitOf.TryGetValue(e.Callee, out var u2) && u1 != u2;
            if (crosses && e.Mode != BoundaryMode.Remote)
            {
                errors.Add($"edge {name} crosses units '{u1}' and '{unitOf[e.Callee]}' but is {e.Mode}; it must be Remote");
            }

            if (e.Mode != BoundaryMode.Remote || allowUnvisaed)
            {
                continue;
            }

            if (e.Visa is null)
            {
                errors.Add($"edge {name} is Remote but has no Visa; obtain one with: {VisaCommand}");
            }
            else if (e.Visa.Verdict != "granted")
            {
                errors.Add($"edge {name} is Remote but its Visa was denied; fix the faults it lists, then: {VisaCommand}");
            }
            else if (e.Visa.CallerAssemblySha256 != AssemblySha256(callerType) || e.Visa.CalleeAssemblySha256 != AssemblySha256(calleeType))
            {
                errors.Add($"edge {name} has a Visa for different assemblies than the ones loaded; renew it with: {VisaCommand}");
            }
        }

        return errors;
    }
}
