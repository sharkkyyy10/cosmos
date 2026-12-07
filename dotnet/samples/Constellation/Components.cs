using Cosmos.Orbital;

namespace Constellation;

public sealed record Product(string Sku, string Name, decimal ListPrice);

[Component("catalog")]
public interface ICatalog
{
    Task<IReadOnlyList<Product>> Lookup(IReadOnlyList<string> skus, CancellationToken ct);
}

[Component("cart")]
public interface ICart
{
    Task<int> Add(string sku, CancellationToken ct);

    Task<IReadOnlyList<string>> Names(CancellationToken ct);
}

public sealed class Catalog : ICatalog
{
    private static readonly Dictionary<string, Product> Products = new(StringComparer.Ordinal)
    {
        ["sku-1"] = new("sku-1", "Lamp", 19.90m),
        ["sku-2"] = new("sku-2", "Desk", 120.00m),
        ["sku-3"] = new("sku-3", "Chair", 75.50m),
    };

    public Task<IReadOnlyList<Product>> Lookup(IReadOnlyList<string> skus, CancellationToken ct) =>
        Task.FromResult<IReadOnlyList<Product>>(skus.Where(Products.ContainsKey).Select(s => Products[s]).ToList());
}

public sealed class Cart(ICatalog catalog) : ICart
{
    private readonly List<string> _skus = [];

    public Task<int> Add(string sku, CancellationToken ct)
    {
        _skus.Add(sku);
        return Task.FromResult(_skus.Count);
    }

    public async Task<IReadOnlyList<string>> Names(CancellationToken ct)
    {
        var products = await catalog.Lookup(_skus, ct).ConfigureAwait(false);
        return products.Select(p => p.Name).Order(StringComparer.Ordinal).ToList();
    }
}
