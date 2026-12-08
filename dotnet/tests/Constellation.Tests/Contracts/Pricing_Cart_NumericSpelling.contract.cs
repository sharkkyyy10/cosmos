// Pinned assumption found by Seismograph: cart relies on pricing spelling numbers exactly as it does now (for example 1.10, not 1.1).
// It passes at baseline and fails under numeric-spelling in every seeded repeat.
// Either promote the assumption into the contract or fix cart, then delete this file.
using Cosmos.Seismograph;
using Xunit;

namespace Constellation.Tests.Contracts;

[Trait("cosmos", "pinned-assumption")]
public sealed class Pricing_Cart_NumericSpelling
{
    private const string Snapshot = """
        [{"total":1.10,"currency":"EUR","validUntil":"2026-01-01T01:00:00\u002B00:00","promoCode":null,"lines":[{"sku":"sku-1","price":1.10}]}]
        """;

    [Fact]
    public async Task Pricing_still_spells_numbers_the_same()
    {
        await PinnedAssumption.VerifyAsync(
            new Constellation.ConstellationSample(),
            "Scenarios.CartSummaryShowsTotal",
            "pricing",
            "cart",
            Perturbation.NumericSpelling,
            Snapshot);
    }
}
