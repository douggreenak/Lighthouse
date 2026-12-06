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
        Assert.Equal(0, s.HitSource(10 + a.SX * 400, 20 + a.SY * 300, R));
        s.MoveSource(0, 210, 220, R);
        Assert.Equal(0.5, a.SX, 9);
        Assert.Equal(2.0 / 3, a.SY, 9);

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
