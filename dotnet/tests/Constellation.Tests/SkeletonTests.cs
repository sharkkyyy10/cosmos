using Constellation;
using Cosmos.Seismograph;

namespace Constellation.Tests;

public sealed class SkeletonTests
{
    [Fact]
    public async Task Seismograph_finds_no_assumption_in_the_skeleton()
    {
        var (report, _) = await new SeismographRunner(new ConstellationSample(), 7).RunAsync("test", CancellationToken.None);
        Assert.Empty(report.Findings);
        Assert.NotEmpty(report.Scenarios);
    }
}
