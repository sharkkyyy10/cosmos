using System.Collections;
using System.Globalization;
using System.Reflection;
using System.Text.Json;
using System.Text.Json.Nodes;
using Cosmos.Orbital;

namespace Cosmos.Seismograph;

/// <summary>The six boundary perturbations, each applied only where the declared contract allows it.</summary>
public enum Perturbation
{
    ReorderArrays,
    UnknownProperty,
    ShuffleProperties,
    NumericSpelling,
    NullAbsent,
    TimestampJitter,
}

public static class Perturbations
{
    public static readonly IReadOnlyList<Perturbation> All = Enum.GetValues<Perturbation>();

    public static string Slug(Perturbation p) => p switch
    {
        Perturbation.ReorderArrays => "reorder-arrays",
        Perturbation.UnknownProperty => "unknown-property",
        Perturbation.ShuffleProperties => "shuffle-properties",
        Perturbation.NumericSpelling => "numeric-spelling",
        Perturbation.NullAbsent => "null-absent",
        Perturbation.TimestampJitter => "timestamp-jitter",
        _ => throw new ArgumentOutOfRangeException(nameof(p)),
    };

    /// <summary>Apply <paramref name="p"/> to a serialized value of CLR type <paramref name="type"/>.</summary>
    /// <returns>The perturbed copy, and whether anything changed.</returns>
    public static (JsonNode? Node, bool Changed) Apply(Perturbation p, JsonNode? node, Type type, ICustomAttributeProvider? member, Random rng)
    {
        ArgumentNullException.ThrowIfNull(rng);
        var copy = node?.DeepClone();
        var ctx = new Walk(p, rng);
        var result = ctx.Visit(copy, type, member);
        return (result, ctx.Changed);
    }

    private sealed class Walk(Perturbation p, Random rng)
    {
        private static readonly NullabilityInfoContext Nullability = new();

        public bool Changed { get; private set; }

        public JsonNode? Visit(JsonNode? node, Type type, ICustomAttributeProvider? member)
        {
            type = Nullable.GetUnderlyingType(type) ?? type;
            switch (node)
            {
                case JsonArray arr:
                    return VisitArray(arr, ElementType(type), member);
                case JsonObject obj:
                    return VisitObject(obj, type);
                case JsonValue val:
                    return VisitValue(val, type, member);
                default:
                    return node;
            }
        }

        private JsonArray VisitArray(JsonArray arr, Type element, ICustomAttributeProvider? member)
        {
            var items = arr.Select(n => n?.DeepClone()).ToList();
            arr.Clear();
            var visited = items.Select(n => Visit(n, element, null)).ToList();
            var ordered = member?.IsDefined(typeof(OrderedAttribute), false) ?? false;
            if (p == Perturbation.ReorderArrays && !ordered && visited.Count > 1)
            {
                var perm = Enumerable.Range(0, visited.Count).OrderBy(_ => rng.Next()).ToList();
                if (perm.SequenceEqual(Enumerable.Range(0, visited.Count)))
                {
                    perm.Reverse();
                }

                var before = visited.Select(v => v?.ToJsonString()).ToList();
                visited = perm.Select(i => visited[i]).ToList();
                Changed |= !before.SequenceEqual(visited.Select(v => v?.ToJsonString()));
            }

            foreach (var v in visited)
            {
                arr.Add(v);
            }

            return arr;
        }

        private JsonObject VisitObject(JsonObject obj, Type type)
        {
            var props = type.GetProperties(BindingFlags.Public | BindingFlags.Instance)
                .ToDictionary(pi => JsonNamingPolicy.CamelCase.ConvertName(pi.Name), StringComparer.OrdinalIgnoreCase);
            var entries = obj.Select(kv => (kv.Key, Value: kv.Value?.DeepClone())).ToList();
            obj.Clear();
            var outEntries = new List<(string Key, JsonNode? Value)>();
            foreach (var (key, value) in entries)
            {
                if (props.TryGetValue(key, out var pi))
                {
                    if (p == Perturbation.NullAbsent && value is null && IsOptional(pi))
                    {
                        Changed = true;
                        continue;
                    }

                    outEntries.Add((key, Visit(value, pi.PropertyType, pi)));
                }
                else
                {
                    outEntries.Add((key, value));
                }
            }

            if (p == Perturbation.NullAbsent)
            {
                foreach (var (name, pi) in props.OrderBy(kv => kv.Key, StringComparer.Ordinal))
                {
                    if (IsOptional(pi) && !entries.Any(e => string.Equals(e.Key, name, StringComparison.OrdinalIgnoreCase)))
                    {
                        outEntries.Add((name, null));
                        Changed = true;
                    }
                }
            }

            if (p == Perturbation.UnknownProperty)
            {
                outEntries.Add(("__probe", JsonValue.Create(1)));
                Changed = true;
            }

            if (p == Perturbation.ShuffleProperties && outEntries.Count > 1)
            {
                var perm = Enumerable.Range(0, outEntries.Count).OrderBy(_ => rng.Next()).ToList();
                if (perm.SequenceEqual(Enumerable.Range(0, outEntries.Count)))
                {
                    perm.Reverse();
                }

                outEntries = perm.Select(i => outEntries[i]).ToList();
                Changed = true;
            }

            foreach (var (key, value) in outEntries)
            {
                obj[key] = value;
            }

            return obj;
        }

        private JsonNode VisitValue(JsonValue val, Type type, ICustomAttributeProvider? member)
        {
            var kind = val.GetValueKind();
            if (p == Perturbation.NumericSpelling && kind == JsonValueKind.Number)
            {
                var raw = val.ToJsonString();
                if (type == typeof(decimal) && decimal.TryParse(raw, NumberStyles.Float, CultureInfo.InvariantCulture, out var d))
                {
                    var trimmed = d / 1.000000000000000000000000000000000m;
                    var alt = raw.Contains('.', StringComparison.Ordinal) && trimmed.ToString(CultureInfo.InvariantCulture) != raw
                        ? trimmed.ToString(CultureInfo.InvariantCulture)
                        : (d * 1.0m).ToString(CultureInfo.InvariantCulture);
                    if (alt != raw)
                    {
                        Changed = true;
                        return JsonNode.Parse(alt)!;
                    }
                }
                else if ((type == typeof(double) || type == typeof(float)) && double.TryParse(raw, NumberStyles.Float, CultureInfo.InvariantCulture, out var x) && Math.Abs(x % 1) == 0 && Math.Abs(x) < 1e15)
                {
                    var alt = raw.Contains('.', StringComparison.Ordinal) ? ((long)x).ToString(CultureInfo.InvariantCulture) : $"{(long)x}.0";
                    Changed = true;
                    return JsonNode.Parse(alt)!;
                }
            }

            if (p == Perturbation.TimestampJitter && kind == JsonValueKind.String && member is PropertyInfo pi
                && pi.GetCustomAttribute<ToleranceAttribute>() is { } tol && tol.Milliseconds > 0
                && (type == typeof(DateTimeOffset) || type == typeof(DateTime)))
            {
                var ms = rng.Next(1, tol.Milliseconds + 1) * (rng.Next(2) == 0 ? -1 : 1);
                Changed = true;
                if (type == typeof(DateTimeOffset))
                {
                    var t = val.GetValue<DateTimeOffset>().AddMilliseconds(ms);
                    return JsonValue.Create(t)!;
                }

                return JsonValue.Create(val.GetValue<DateTime>().AddMilliseconds(ms))!;
            }

            return val;
        }

        private static bool IsOptional(PropertyInfo pi)
        {
            if (Nullable.GetUnderlyingType(pi.PropertyType) is not null)
            {
                return true;
            }

            return !pi.PropertyType.IsValueType && Nullability.Create(pi).ReadState == NullabilityState.Nullable;
        }

        private static Type ElementType(Type t)
        {
            if (t.IsArray)
            {
                return t.GetElementType()!;
            }

            var e = t.GetInterfaces().Append(t)
                .FirstOrDefault(i => i.IsGenericType && i.GetGenericTypeDefinition() == typeof(IEnumerable<>));
            return e?.GetGenericArguments()[0] ?? (typeof(IEnumerable).IsAssignableFrom(t) ? typeof(object) : t);
        }
    }

    /// <summary>Whether the declared contract allows <paramref name="p"/> anywhere in <paramref name="type"/>.</summary>
    public static bool Declared(Perturbation p, Type type) =>
        p != Perturbation.TimestampJitter || HasTolerance(type, []);

    private static bool HasTolerance(Type type, HashSet<Type> seen)
    {
        type = Nullable.GetUnderlyingType(type) ?? type;
        if (!seen.Add(type) || type.IsPrimitive || type == typeof(string) || type == typeof(decimal))
        {
            return false;
        }

        if (type.IsGenericType && type.GetGenericArguments().Any(a => HasTolerance(a, seen)))
        {
            return true;
        }

        if (type.IsArray && HasTolerance(type.GetElementType()!, seen))
        {
            return true;
        }

        return type.GetProperties(BindingFlags.Public | BindingFlags.Instance)
            .Any(pi => pi.IsDefined(typeof(ToleranceAttribute), false) || HasTolerance(pi.PropertyType, seen));
    }
}
