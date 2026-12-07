using System.Collections.Concurrent;
using System.Diagnostics;
using System.Reflection;
using System.Runtime.ExceptionServices;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Logging.Abstractions;

namespace Cosmos.Orbital;

/// <summary>Owns component instances and boundary proxies, and enforces the placement at startup.</summary>
public sealed class OrbitalRuntime
{
    /// <summary>Caller name for calls made by the application host.</summary>
    public const string Host = "host";

    /// <summary>Caller name for calls made by a test scenario (always Local unless forced).</summary>
    public const string Scenario = "scenario";

    private readonly OrbitalOptions _options;
    private readonly IServiceProvider _services;
    private readonly ILogger _log;
    private readonly Dictionary<string, ComponentDescriptor> _byName;
    private readonly Dictionary<Type, ComponentDescriptor> _byContract;
    private readonly ConcurrentDictionary<string, Lazy<object>> _instances = new(StringComparer.Ordinal);
    private readonly ConcurrentDictionary<MethodInfo, MethodInfo> _invokers = new();
    private static readonly MethodInfo InvokeTyped = typeof(OrbitalRuntime).GetMethod(nameof(InvokeSerializedAsync), BindingFlags.NonPublic | BindingFlags.Instance)!;

    public OrbitalRuntime(OrbitalOptions options, IServiceProvider services, ILogger<OrbitalRuntime>? log = null)
    {
        ArgumentNullException.ThrowIfNull(options);
        _options = options;
        _services = services;
        _log = log ?? NullLogger<OrbitalRuntime>.Instance;
        _byName = options.Components.ToDictionary(c => c.Name, StringComparer.Ordinal);
        _byContract = options.Components.ToDictionary(c => c.Contract);
        Telemetry = new OrbitalTelemetry();
        Validate();
    }

    public OrbitalTelemetry Telemetry { get; }

    public IReadOnlyCollection<ComponentDescriptor> Components => _options.Components;

    /// <summary>Implementation types by component name (what the Visa gate hashes).</summary>
    public IReadOnlyDictionary<string, Type> Implementations => _byName.ToDictionary(kv => kv.Key, kv => kv.Value.Implementation, StringComparer.Ordinal);

    public BoundaryMode ModeOf(string caller, string callee) =>
        caller == Scenario && !_options.ForcedEdges.Contains((caller, callee)) ? BoundaryMode.Local : _options.ModeOf(caller, callee);

    private void Validate()
    {
        var errors = new List<string>();
        if (_options.Placement is { } placement)
        {
            errors.AddRange(PlacementRules.Validate(placement, Implementations, _options.AllowUnvisaed || placement.AllowUnvisaed));
        }

        if (!_options.AllowUnvisaed)
        {
            foreach (var (caller, callee) in _options.ForcedEdges)
            {
                if (_options.ModeOf(caller, callee) == BoundaryMode.Remote && _options.Placement?.Find(caller, callee)?.Visa?.Verdict != "granted")
                {
                    errors.Add($"edge {caller} -> {callee} is forced Remote but has no Visa; obtain one with: {PlacementRules.VisaCommand}");
                }
            }

            if (_options.DefaultMode == BoundaryMode.Remote)
            {
                errors.Add("DefaultMode is Remote, which would make edges Remote without a Visa");
            }
        }

        if (errors.Count > 0)
        {
            throw new OrbitalPlacementException("Orbital refused the placement:\n  " + string.Join("\n  ", errors));
        }
    }

    /// <summary>A proxy for <paramref name="contract"/> as seen from <paramref name="caller"/>.</summary>
    public object CreateBoundary(Type contract, string caller)
    {
        ArgumentNullException.ThrowIfNull(contract);
        if (!_byContract.TryGetValue(contract, out var callee))
        {
            throw new InvalidOperationException($"{contract.Name} is not a registered component");
        }

        var proxy = DispatchProxy.Create(contract, typeof(BoundaryProxy));
        ((BoundaryProxy)proxy).Bind(this, caller, callee);
        return proxy;
    }

    public T CreateBoundary<T>(string caller) where T : class => (T)CreateBoundary(typeof(T), caller);

    internal object Implementation(string component)
    {
        var d = _byName.TryGetValue(component, out var found) ? found : throw new KeyNotFoundException($"unknown component '{component}'");
        return _instances.GetOrAdd(component, _ => new Lazy<object>(() => Activate(d))).Value;
    }

    internal ComponentDescriptor Descriptor(string component) => _byName[component];

    private object Activate(ComponentDescriptor d)
    {
        var ctor = d.Implementation.GetConstructors().OrderByDescending(c => c.GetParameters().Length).FirstOrDefault();
        var extra = ctor is null
            ? []
            : ctor.GetParameters().Where(p => _byContract.ContainsKey(p.ParameterType)).Select(p => CreateBoundary(p.ParameterType, d.Name)).ToArray();
        return ActivatorUtilities.CreateInstance(_services, d.Implementation, extra);
    }

    internal object? Invoke(string caller, ComponentDescriptor callee, MethodInfo method, object?[] args)
    {
        var mode = ModeOf(caller, callee.Name);
        if (mode == BoundaryMode.Local)
        {
            try
            {
                return method.Invoke(Implementation(callee.Name), args);
            }
            catch (TargetInvocationException ex) when (ex.InnerException is not null)
            {
                ExceptionDispatchInfo.Capture(ex.InnerException).Throw();
                throw;
            }
        }

        var ret = method.ReturnType;
        var resultType = ret == typeof(Task) ? typeof(object)
            : ret.IsGenericType && ret.GetGenericTypeDefinition() == typeof(Task<>) ? ret.GetGenericArguments()[0]
            : ret == typeof(void) ? typeof(object) : ret;
        var typed = _invokers.GetOrAdd(method, _ => InvokeTyped.MakeGenericMethod(resultType));
        var task = (Task)typed.Invoke(this, [caller, callee, method, args, mode])!;
        if (ret == typeof(Task) || (ret.IsGenericType && ret.GetGenericTypeDefinition() == typeof(Task<>)))
        {
            return task;
        }

        task.GetAwaiter().GetResult();
        return ret == typeof(void) ? null : task.GetType().GetProperty("Result")!.GetValue(task);
    }

    private async Task<T?> InvokeSerializedAsync<T>(string caller, ComponentDescriptor callee, MethodInfo method, object?[] args, BoundaryMode mode)
    {
        var ct = args.OfType<CancellationToken>().FirstOrDefault();
        var request = OrbitalDispatcher.SerializeArgs(method, args);
        var call = new BoundaryCall(caller, callee.Name, method, typeof(T), mode);
        var watch = Stopwatch.StartNew();
        Exception? error = null;
        try
        {
            string response;
            if (mode == BoundaryMode.LocalSerialized)
            {
                response = await new OrbitalDispatcher(this).DispatchAsync(callee.Name, method.Name, request, ct).ConfigureAwait(false);
            }
            else
            {
                WarnIfUnvisaed(caller, callee.Name);
                var client = _services.GetRequiredService<IHttpClientFactory>().CreateClient(ClientName(caller, callee.Name));
                using var content = new StringContent(request, Encoding.UTF8, "application/json");
                using var resp = await client.PostAsync(new Uri($"orbital/{callee.Name}/{method.Name}", UriKind.Relative), content, ct).ConfigureAwait(false);
                resp.EnsureSuccessStatusCode();
                response = await resp.Content.ReadAsStringAsync(ct).ConfigureAwait(false);
            }

            Telemetry.Record(caller, callee.Name, Encoding.UTF8.GetByteCount(request), Encoding.UTF8.GetByteCount(response));
            var node = JsonNode.Parse(response)?["result"];
            foreach (var i in _options.Interceptors)
            {
                node = i.OnResponse(call, node);
            }

            var options = _byName.TryGetValue(caller, out var reader) ? reader.OptionsFor(callee.Name) : OrbitalJson.Payload;
            return node is null ? default : node.Deserialize<T>(options);
        }
        catch (Exception ex)
        {
            error = ex;
            throw;
        }
        finally
        {
            foreach (var i in _options.Interceptors)
            {
                i.OnCompleted(call, watch.Elapsed, error);
            }
        }
    }

    private void WarnIfUnvisaed(string caller, string callee)
    {
        if (_options.Placement?.Find(caller, callee)?.Visa?.Verdict != "granted")
        {
            _log.LogWarning("Orbital: remote call {Caller} -> {Callee} has no granted Visa (allowed in Development only)", caller, callee);
        }
    }

    public static string ClientName(string caller, string callee) => $"orbital:{caller}->{callee}";
}

/// <summary>The DispatchProxy that sits on every component edge.</summary>
public class BoundaryProxy : DispatchProxy
{
    private OrbitalRuntime? _runtime;
    private string _caller = "";
    private ComponentDescriptor? _callee;

    internal void Bind(OrbitalRuntime runtime, string caller, ComponentDescriptor callee)
    {
        _runtime = runtime;
        _caller = caller;
        _callee = callee;
    }

    protected override object? Invoke(MethodInfo? targetMethod, object?[]? args)
    {
        ArgumentNullException.ThrowIfNull(targetMethod);
        return _runtime!.Invoke(_caller, _callee!, targetMethod, args ?? []);
    }
}

/// <summary>Runs a serialized call against the local implementation; shared by every transport.</summary>
public sealed class OrbitalDispatcher(OrbitalRuntime runtime)
{
    internal static string SerializeArgs(MethodInfo method, object?[] args)
    {
        var arr = new JsonArray();
        var ps = method.GetParameters();
        for (var i = 0; i < ps.Length; i++)
        {
            if (ps[i].ParameterType == typeof(CancellationToken))
            {
                continue;
            }

            arr.Add(JsonSerializer.SerializeToNode(args[i], ps[i].ParameterType, OrbitalJson.Payload));
        }

        return new JsonObject { ["args"] = arr }.ToJsonString();
    }

    public async Task<string> DispatchAsync(string component, string method, string requestJson, CancellationToken ct)
    {
        var d = runtime.Descriptor(component);
        var m = d.Contract.GetMethod(method) ?? throw new MissingMethodException(d.Contract.Name, method);
        var args = (JsonNode.Parse(requestJson)?["args"] as JsonArray) ?? [];
        var ps = m.GetParameters();
        var values = new object?[ps.Length];
        var k = 0;
        for (var i = 0; i < ps.Length; i++)
        {
            values[i] = ps[i].ParameterType == typeof(CancellationToken)
                ? ct
                : args[k++]?.Deserialize(ps[i].ParameterType, OrbitalJson.Payload);
        }

        object? raw;
        try
        {
            raw = m.Invoke(runtime.Implementation(component), values);
        }
        catch (TargetInvocationException ex) when (ex.InnerException is not null)
        {
            ExceptionDispatchInfo.Capture(ex.InnerException).Throw();
            throw;
        }

        object? result = null;
        var resultType = typeof(object);
        if (raw is Task task)
        {
            await task.ConfigureAwait(false);
            if (m.ReturnType.IsGenericType)
            {
                resultType = m.ReturnType.GetGenericArguments()[0];
                result = task.GetType().GetProperty("Result")!.GetValue(task);
            }
        }
        else if (m.ReturnType != typeof(void))
        {
            resultType = m.ReturnType;
            result = raw;
        }

        return new JsonObject { ["result"] = JsonSerializer.SerializeToNode(result, resultType, OrbitalJson.Payload) }.ToJsonString();
    }
}
