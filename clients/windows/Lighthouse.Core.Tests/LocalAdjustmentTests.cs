using System.Text.Json.Nodes;
using Lighthouse.Core;
using Xunit;

namespace Lighthouse.Core.Tests;

public class LocalAdjustmentTests
{
    [Fact]
    public void EntriesRoundTripThroughHistory()
    {
        var a = LocalAdjustment.New(false, [])!;
        a.Values["exposure.exposure"] = 1.5;
        a.Values["shadhi.shadows"] = 25;
        a.Rotation = 180; a.Y = 0.4;
        var b = LocalAdjustment.New(true, [a])!;
        b.Values["colorbalancergb.saturation_global"] = -40;
        b.Invert = true;
        Assert.Equal([1, 2], new[] { a.K, b.K });

        var entries = LocalAdjustment.Stack([a, b]);
        Assert.Equal(new HashSet<string> { "exposure", "colorbalancergb", "shadhi" },
                     entries.Select(e => e["operation"]!.GetValue<string>()).ToHashSet());
        Assert.All(entries, e => { Assert.True(e["create"]!.GetValue<bool>()); Assert.NotNull(e["mask"]); });

        // what the engine would report back: params as fields, the mask beside them
        var history = new JsonArray();
        foreach (var e in entries)
            history.Add(new JsonObject
            {
                ["operation"] = e["operation"]!.GetValue<string>(), ["multi_priority"] = e["multi_priority"]!.GetValue<int>(),
                ["enabled"] = true, ["fields"] = e["params"]!.DeepClone(), ["mask"] = e["mask"]!.DeepClone(),
            });
        var back = LocalAdjustment.FromHistory(history);
        Assert.Equal([1, 2], back.Select(x => x.K).ToArray());
        Assert.Equal(1.5, back[0].Value("exposure.exposure"), 9);
        Assert.Equal(25, back[0].Value("shadhi.shadows"), 9);
        Assert.False(back[0].Ellipse);
        Assert.Equal(180, back[0].Rotation);
        Assert.Equal(0.4, back[0].Y, 9);
        Assert.True(back[1].Ellipse);
        Assert.True(back[1].Invert);
        Assert.Equal(0.25, back[1].RadiusX, 9);

        // a module put back to neutral switches its instance off; removing drops the adjustment
        var c = back[0];
        c.Values["shadhi.shadows"] = 0;
        Assert.Contains(c.Entries(), e => e["operation"]!.GetValue<string>() == "shadhi" && e["enabled"]?.GetValue<bool>() == false);
        c.Removed = true;
        Assert.All(c.Entries(), e => Assert.False(e["enabled"]!.GetValue<bool>()));
        var full = Enumerable.Range(1, 6).Select(k => new LocalAdjustment(k, false)).ToList();
        Assert.Null(LocalAdjustment.New(false, full));
    }
}
