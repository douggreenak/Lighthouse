using System.Text.Json.Nodes;
using Lighthouse.Core;
using Xunit;

namespace Lighthouse.Core.Tests;

public class SpotTests
{
    private static readonly MaskGeometry.Rect R = new(10, 20, 400, 300);

    [Fact]
    public void PlacingMovingAndEntries()
    {
        var s = new SpotSet();
        Assert.Empty(s.Entries());
        var a = s.Add(110, 120, R)!;
        Assert.Equal(0.25, a.TX, 9);
        Assert.Equal(1.0 / 3, a.TY, 9);
        Assert.True(a.SX > a.TX);
        Assert.Equal(a.TY, a.SY);
        var edge = s.Add(400, 120, R)!;
        Assert.True(edge.SX < edge.TX);
        Assert.Null(s.Add(5, 5, R));
        Assert.Same(edge, s.Current);
        Assert.Equal((0, true), s.Hit(10 + a.SX * 400, 20 + a.SY * 300, R));
        Assert.Equal((0, false), s.Hit(112, 121, R));
        Assert.Null(s.Hit(200, 250, R));
        var was = a.Clone();
        s.Drag(0, true, was, 40, 30, R);
        Assert.Equal(was.TX, a.TX, 9);
        Assert.Equal(was.SX + 0.1, a.SX, 9);
        s.Drag(0, false, was, 40, -30, R);              // the whole spot
        Assert.Equal(0.35, a.TX, 9);
        Assert.Equal(was.SX + 0.1, a.SX, 9);
        s.Drag(0, false, was, 4000, 0, R);
        Assert.Equal(1.0, a.TX, 9);
        s.Selected = 0;
        Assert.True(s.Change(radius: 0.05));
        Assert.Equal(0.05, a.Radius, 9);
        Assert.NotEqual(0.05, edge.Radius);
        Assert.False(s.Change(radius: 0.05));
        var third = s.Add(200, 250, R)!;
        Assert.Equal(0.05, third.Radius, 9);
        Assert.True(s.RemoveSelected());
        Assert.DoesNotContain(third, s.Spots);
        Assert.False(s.RemoveSelected());

        var e = Assert.Single(s.Entries());
        Assert.Equal("retouch", e["operation"]!.GetValue<string>());
        Assert.Equal(2, ((JsonArray)e["spots"]!).Count);
        s.Commit(s.Entries());
        Assert.True(s.Active);
        s.Spots.Clear();
        var off = Assert.Single(s.Entries());
        Assert.False(off["enabled"]!.GetValue<bool>());
        s.Commit([off]);
        Assert.Empty(s.Entries());
    }

    [Fact]
    public void ReadsTheHistoryBack()
    {
        var history = new JsonArray(new JsonObject
        {
            ["operation"] = "retouch", ["multi_priority"] = 0, ["enabled"] = true,
            ["spots"] = new JsonArray(
                new JsonObject { ["algo"] = "clone", ["target"] = new JsonArray(0.3, 0.4), ["source"] = new JsonArray(0.6, 0.4), ["radius"] = 0.05 },
                new JsonObject { ["algo"] = "fill", ["target"] = new JsonArray(0.1, 0.1), ["radius"] = 0.02 }),
        });
        var back = SpotSet.FromHistory(history);
        Assert.True(back.Active);
        var one = Assert.Single(back.Spots);
        Assert.Equal("clone", one.Algo);
        Assert.Equal(0.05, one.Radius, 9);
        Assert.Empty(SpotSet.FromHistory(new JsonArray(new JsonObject { ["operation"] = "retouch", ["multi_priority"] = 0, ["enabled"] = false })).Spots);
    }
}
