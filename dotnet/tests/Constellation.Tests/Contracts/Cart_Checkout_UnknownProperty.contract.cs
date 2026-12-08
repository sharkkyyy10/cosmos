// Pinned assumption found by Seismograph: checkout relies on cart never adding properties to its responses.
// It passes at baseline and fails under unknown-property in every seeded repeat.
// Either promote the assumption into the contract or fix checkout, then delete this file.
using Cosmos.Seismograph;
using Xunit;

namespace Constellation.Tests.Contracts;

[Trait("cosmos", "pinned-assumption")]
public sealed class Cart_Checkout_UnknownProperty
{
    private const string Snapshot = """
        [{"skus":["sku-1","sku-2"],"count":2,"note":null}]
        """;

    [Fact]
    public async Task Cart_still_sends_no_extra_properties()
    {
        await PinnedAssumption.VerifyAsync(
            new Constellation.ConstellationSample(),
            "Scenarios.CheckoutPaysForCart",
            "cart",
            "checkout",
            Perturbation.UnknownProperty,
            Snapshot);
    }
}
