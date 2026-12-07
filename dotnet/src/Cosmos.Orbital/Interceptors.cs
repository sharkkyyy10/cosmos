using System.Reflection;
using System.Text.Json.Nodes;

namespace Cosmos.Orbital;

/// <summary>One crossing of a component edge.</summary>
public sealed record BoundaryCall(string Caller, string Callee, MethodInfo Method, Type ResultType, BoundaryMode Mode);

/// <summary>Sees, and may rewrite, the serialized result of a call before the caller reads it.</summary>
public interface IBoundaryInterceptor
{
    /// <summary>Return the node the caller will deserialize (return <paramref name="result"/> to observe only).</summary>
    JsonNode? OnResponse(BoundaryCall boundary, JsonNode? result);

    /// <summary>Called after the caller has the result, with the call's wall-clock duration.</summary>
    void OnCompleted(BoundaryCall boundary, TimeSpan elapsed, Exception? failure) { }
}
