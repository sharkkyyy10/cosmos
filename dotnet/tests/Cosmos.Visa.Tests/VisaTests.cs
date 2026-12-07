using Constellation;
using Cosmos.Visa;

namespace Cosmos.Visa.Tests;

public sealed class VisaTests
{
    [Fact]
    public async Task A_resilient_edge_is_granted_under_every_fault()
    {
        var docs = await new VisaRunner(new ConstellationSample(), 7).RunAllAsync("test", CancellationToken.None);
        var visa = Assert.Single(docs, d => d.Caller == "cart" && d.Callee == "catalog");
        Assert.True(visa.Granted, string.Join("\n", visa.Results.Where(r => !r.Passed).Select(r => $"{r.Fault}: {r.Detail}")));
        Assert.Equal(VisaRunner.FaultMatrix.Count, visa.Results.Select(r => r.Fault).Distinct().Count());
    }
}
