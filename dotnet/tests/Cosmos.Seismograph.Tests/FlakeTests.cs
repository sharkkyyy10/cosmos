using Cosmos.Orbital;
using Cosmos.Orbital.Testing;
using Cosmos.Seismograph;

namespace Cosmos.Seismograph.Tests;

[Component("source")]
public interface ISource
{
    Task<IReadOnlyList<int>> Numbers(CancellationToken ct);
}

[Component("reader")]
public interface IReader
{
    Task<int> First(CancellationToken ct);
}

public sealed class Source : ISource
{
    public Task<IReadOnlyList<int>> Numbers(CancellationToken ct) => Task.FromResult<IReadOnlyList<int>>([1, 2, 3]);
}

/// <summary>Depends on order only on every other call: under reordering it fails in some repeats, not all.</summary>
public sealed class Reader(ISource source) : IReader
{
    private static int _calls;

    public async Task<int> First(CancellationToken ct)
    {
        var n = await source.Numbers(ct).ConfigureAwait(false);
        return Interlocked.Increment(ref _calls) % 2 == 0 ? n.Min() : n[0];
    }
}

public sealed class FlakySample : IOrbitalSample
{
    public string Name => "flaky";

    public IReadOnlyList<Type> ScenarioTypes => [typeof(FlakyScenarios)];

    public void Configure(OrbitalOptions options)
    {
        ArgumentNullException.ThrowIfNull(options);
        options.AddComponent<ISource, Source>();
        options.AddComponent<IReader, Reader>();
    }
}

public sealed class FlakyScenarios
{
    [SeismoScenario]
    public static async Task ReaderReturnsOne(OrbitalTestHost host, CancellationToken ct)
    {
        ArgumentNullException.ThrowIfNull(host);
        Expect.Equal(1, await host.Get<IReader>().First(ct), "first number");
    }
}

public sealed class FlakeTests
{
    [Fact]
    public async Task A_failure_in_only_some_repeats_is_not_a_finding()
    {
        var (report, _) = await new SeismographRunner(new FlakySample(), 7).RunAsync("test", CancellationToken.None);
        Assert.Empty(report.Findings);
        Assert.Equal(["FlakyScenarios.ReaderReturnsOne"], report.Scenarios);
    }
}
