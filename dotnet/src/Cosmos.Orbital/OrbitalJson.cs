using System.Text.Json;
using System.Text.Json.Serialization;

namespace Cosmos.Orbital;

/// <summary>Shared JSON settings for boundary payloads and Cosmos documents.</summary>
public static class OrbitalJson
{
    /// <summary>Payload options: web defaults (camelCase, case-insensitive reads).</summary>
    public static JsonSerializerOptions Payload { get; } = CreatePayload();

    /// <summary>Document options for placement.json, Visas and findings (snake_case, like the schemas).</summary>
    public static JsonSerializerOptions Documents { get; } = CreateDocuments();

    public static JsonSerializerOptions CreatePayload()
    {
        var o = new JsonSerializerOptions(JsonSerializerDefaults.Web);
        o.MakeReadOnly(populateMissingResolver: true);
        return o;
    }

    private static JsonSerializerOptions CreateDocuments()
    {
        var o = new JsonSerializerOptions
        {
            PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower,
            WriteIndented = true,
            DefaultIgnoreCondition = JsonIgnoreCondition.Never,
        };
        o.Converters.Add(new JsonStringEnumConverter());
        o.MakeReadOnly(populateMissingResolver: true);
        return o;
    }
}
