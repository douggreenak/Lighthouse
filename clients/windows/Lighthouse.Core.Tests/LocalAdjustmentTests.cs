using System.Text.Json.Nodes;
using Lighthouse.Core;
using Xunit;

namespace Lighthouse.Core.Tests;

public class BrushTests
{
    [Fact]
    public void ABrushSendsNothingUntilPaintedThenRoundTrips()
    {
        var a = LocalAdjustment.New(false, [], true)!;
        a.Values["exposure.exposure"] = 1.0;
        Assert.True(a.Empty);
        Assert.Empty(a.Entries());

        var rect = new MaskGeometry.Rect(10, 20, 400, 300);
        Assert.True(MaskGeometry.Paint(a, 50, 100, rect));
        Assert.False(MaskGeometry.Paint(a, 50.5, 100, rect));      // too close to the last point
        Assert.True(MaskGeometry.Paint(a, 150, 100, rect));
        a.BrushSize = 0.08; a.Hardness = 0.7; a.Flow = 0.6;
        var e = Assert.Single(a.Entries());
        var shape = (JsonObject)e["mask"]!["shapes"]![0]!;
        Assert.Equal("brush", shape["type"]!.GetValue<string>());
        Assert.Equal(2, ((JsonArray)shape["points"]!).Count);
        Assert.Equal(0.08, shape["size"]!.GetValue<double>(), 9);
        Assert.Empty(MaskGeometry.Handles(a, rect));

        var history = new JsonArray(new JsonObject
        {
            ["operation"] = "exposure", ["multi_priority"] = 1, ["enabled"] = true,
            ["fields"] = e["params"]!.DeepClone(), ["mask"] = e["mask"]!.DeepClone(),
        });
        var back = Assert.Single(LocalAdjustment.FromHistory(history));
        Assert.True(back.Brush);
        Assert.Equal(2, back.Points.Count);
        Assert.Equal(0.1, back.Points[0].X, 9);
        Assert.Equal(0.7, back.Hardness, 9);
        Assert.Equal(0.6, back.Flow, 9);
    }
}

public class LocalAdjustmentTests
{
    [Fact]
    public void EveryMaskSliderKeepsWhatItIsSetTo()
    {
        foreach (var slider in LocalAdjustment.Sliders)
        {
            var a = new LocalAdjustment(1, false);
            a.Set(slider.Key, slider.Hi);
            Assert.Equal(slider.Hi, a.Value(slider.Key));
        }
    }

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
