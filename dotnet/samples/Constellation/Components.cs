using System.Globalization;
using System.Text.Json;
using Cosmos.Orbital;

namespace Constellation;

public sealed record Product(string Sku, string Name, decimal ListPrice, DateTimeOffset AddedAt);

public sealed record QuoteLine(string Sku, decimal Price);

public sealed record Quote(decimal Total, string Currency, [property: Tolerance(1000)] DateTimeOffset ValidUntil, string? PromoCode, IReadOnlyList<QuoteLine> Lines);

public sealed record CartView(IReadOnlyList<string> Skus, int Count, string? Note);

public sealed record Receipt(int Items, decimal Total, string Currency, bool Accepted);

[Component("catalog")]
public interface ICatalog
{
    /// <summary>The products for the given skus, newest first (an implementation detail, not a contract).</summary>
    Task<IReadOnlyList<Product>> Lookup(IReadOnlyList<string> skus, CancellationToken ct);
}

[Component("pricing")]
public interface IPricing
{
    Task<Quote> Price(IReadOnlyList<string> skus, CancellationToken ct);
}

[Component("cart")]
public interface ICart
{
    Task<int> Add(string sku, CancellationToken ct);

    Task<CartView> View(CancellationToken ct);

    Task<string> Newest(CancellationToken ct);

    Task<string> Summary(CancellationToken ct);
}

[Component("checkout")]
public interface ICheckout
{
    Task<Receipt> Pay(CancellationToken ct);
}

internal static class Data
{
    public static readonly DateTimeOffset Epoch = new(2026, 1, 1, 0, 0, 0, TimeSpan.Zero);

    public static readonly IReadOnlyDictionary<string, Product> Products = new Dictionary<string, Product>(StringComparer.Ordinal)
    {
        ["sku-1"] = new("sku-1", "Lamp", 1.10m, Epoch.AddDays(1)),
        ["sku-2"] = new("sku-2", "Desk", 2.50m, Epoch.AddDays(2)),
        ["sku-3"] = new("sku-3", "Chair", 75.00m, Epoch.AddDays(3)),
    };
}

public sealed class Catalog : ICatalog
{
    public Task<IReadOnlyList<Product>> Lookup(IReadOnlyList<string> skus, CancellationToken ct) =>
        Task.FromResult<IReadOnlyList<Product>>(skus.Distinct().Where(Data.Products.ContainsKey).Select(s => Data.Products[s])
            .OrderByDescending(p => p.AddedAt).ToList());
}

public sealed class Pricing : IPricing
{
    public Task<Quote> Price(IReadOnlyList<string> skus, CancellationToken ct)
    {
        var lines = skus.Where(Data.Products.ContainsKey).Select(s => new QuoteLine(s, Data.Products[s].ListPrice)).ToList();
        return Task.FromResult(new Quote(lines.Sum(l => l.Price), "EUR", Data.Epoch.AddHours(1), null, lines));
    }
}

public sealed class Cart(ICatalog catalog, IPricing pricing) : ICart
{
    private readonly List<string> _skus = [];

    public Task<int> Add(string sku, CancellationToken ct)
    {
        _skus.Add(sku);
        return Task.FromResult(_skus.Count);
    }

    public Task<CartView> View(CancellationToken ct) => Task.FromResult(new CartView(_skus.ToList(), _skus.Count, null));

    /// <summary>Planted assumption 1: the first product returned is taken to be the newest.</summary>
    public async Task<string> Newest(CancellationToken ct)
    {
        var products = await catalog.Lookup(_skus, ct).ConfigureAwait(false);
        return products.Count == 0 ? "" : products[0].Name;
    }

    /// <summary>Planted assumption 3: the total's string form is used as-is (expects "1.10", not "1.1").</summary>
    public async Task<string> Summary(CancellationToken ct)
    {
        var quote = await pricing.Price(_skus, ct).ConfigureAwait(false);
        return string.Create(CultureInfo.InvariantCulture, $"{_skus.Count} items, total {quote.Total} {quote.Currency}");
    }
}

public sealed class Checkout(ICart cart, IPricing pricing) : ICheckout
{
    public async Task<Receipt> Pay(CancellationToken ct)
    {
        var view = await cart.View(ct).ConfigureAwait(false);
        var quote = await pricing.Price(view.Skus, ct).ConfigureAwait(false);
        var expected = view.Skus.Sum(s => Data.Products[s].ListPrice);
        return new Receipt(view.Count, quote.Total, quote.Currency, quote.Total == expected);
    }
}

/// <summary>Planted assumption 2: Checkout refuses any property it does not know when it reads the cart.</summary>
public static class CheckoutJson
{
    public static void Strict(JsonSerializerOptions options)
    {
        ArgumentNullException.ThrowIfNull(options);
        options.UnmappedMemberHandling = System.Text.Json.Serialization.JsonUnmappedMemberHandling.Disallow;
    }
}
