// Pinned assumption found by Seismograph: cart relies on catalog returning arrays in their current order.
// It passes at baseline and fails under reorder-arrays in every seeded repeat.
// Either promote the assumption into the contract or fix cart, then delete this file.
using Cosmos.Seismograph;
using Xunit;

namespace Constellation.Tests.Contracts;

[Trait("cosmos", "pinned-assumption")]
public sealed class Catalog_Cart_ReorderArrays
{
    private const string Snapshot = """
        [[{"sku":"sku-3","name":"Chair","listPrice":75.00,"addedAt":"2026-01-04T00:00:00\u002B00:00"},{"sku":"sku-1","name":"Lamp","listPrice":1.10,"addedAt":"2026-01-02T00:00:00\u002B00:00"}]]
        """;

    [Fact]
    public async Task Catalog_still_keeps_array_order()
    {
        await PinnedAssumption.VerifyAsync(
            new Constellation.ConstellationSample(),
            "Scenarios.CartShowsNewestItem",
            "catalog",
            "cart",
            Perturbation.ReorderArrays,
            Snapshot);
    }
}
