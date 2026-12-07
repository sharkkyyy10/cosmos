using System.Collections.Concurrent;

namespace Cosmos.Orbital;

/// <summary>Per-edge call counts and bytes, the runtime coupling input of Liquid Topology.</summary>
public sealed class OrbitalTelemetry
{
    private readonly ConcurrentDictionary<(string, string), EdgeCounters> _edges = new();

    internal void Record(string caller, string callee, long requestBytes, long responseBytes)
    {
        var c = _edges.GetOrAdd((caller, callee), _ => new EdgeCounters());
        Interlocked.Increment(ref c.Calls);
        Interlocked.Add(ref c.Bytes, requestBytes + responseBytes);
    }

    /// <summary>A stable snapshot: (caller, callee, calls, bytes) sorted by edge.</summary>
    public IReadOnlyList<EdgeTelemetry> Snapshot() =>
        _edges.Select(kv => new EdgeTelemetry(kv.Key.Item1, kv.Key.Item2, Interlocked.Read(ref kv.Value.Calls), Interlocked.Read(ref kv.Value.Bytes)))
            .OrderBy(e => e.Caller, StringComparer.Ordinal)
            .ThenBy(e => e.Callee, StringComparer.Ordinal)
            .ToList();

    private sealed class EdgeCounters
    {
        public long Calls;
        public long Bytes;
    }
}

public sealed record EdgeTelemetry(string Caller, string Callee, long Calls, long Bytes);
