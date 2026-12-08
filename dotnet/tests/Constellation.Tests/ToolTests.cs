using Cosmos.Tool;

namespace Constellation.Tests;

public sealed class ToolTests
{
    [Fact]
    public async Task Visa_seismo_and_placement_check_round_trip()
    {
        var dir = Directory.CreateTempSubdirectory("cosmos-tool-").FullName;
        try
        {
            Assert.Equal(0, await Cli.RunAsync(["seismo", "--sample", "constellation", "--seed", "7", "--out", Path.Combine(dir, "s")]));
            Assert.True(File.Exists(Path.Combine(dir, "s", "findings.json")));
            Assert.Equal(3, Directory.GetFiles(Path.Combine(dir, "s", "Contracts")).Length);

            var good = Path.Combine(dir, "good.json");
            await File.WriteAllTextAsync(good, """
                {"placement_version": 1, "units": [{"name": "all", "components": ["catalog", "pricing", "cart", "checkout"]}],
                 "edges": [{"caller": "checkout", "callee": "pricing", "mode": "Local", "visa": null}]}
                """);
            Assert.Equal(0, await Cli.RunAsync(["placement-check", good]));

            var bad = Path.Combine(dir, "bad.json");
            await File.WriteAllTextAsync(bad, """
                {"placement_version": 1, "units": [{"name": "a", "components": ["catalog", "cart", "checkout"]}, {"name": "b", "components": ["pricing"]}],
                 "edges": [{"caller": "checkout", "callee": "pricing", "mode": "Remote", "visa": null}]}
                """);
            Assert.Equal(1, await Cli.RunAsync(["placement-check", bad]));
            Assert.Equal(2, await Cli.RunAsync(["teleport"]));
        }
        finally
        {
            Directory.Delete(dir, true);
        }
    }
}
