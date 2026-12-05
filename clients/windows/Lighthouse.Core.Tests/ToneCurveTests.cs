using System.Text.Json.Nodes;
using Lighthouse.Core;
using Xunit;

namespace Lighthouse.Core.Tests;

public class ToneCurveTests
{
    [Fact]
    public void EditingRules()
    {
        var c = new ToneCurve();
        Assert.True(c.IsIdentity);
        Assert.Null(c.Entry());
        c.Active = true;
        Assert.False(c.Entry()!["enabled"]!.GetValue<bool>());

        Assert.Equal(1, c.Add(0.5, 0.7));
        Assert.Null(c.Add(0.505, 0.2));                 // too close to the node at 0.5
        c.Move(1, 0.99, 2);                             // clamped
        Assert.Equal(0.99, c.Nodes[1].X, 9);
        Assert.Equal(1, c.Nodes[1].Y);
        c.Move(0, 0.3, 0.1);                            // an end node only moves up and down
        Assert.Equal((0.0, 0.1), c.Nodes[0]);
        c.Remove(0); c.Remove(2);
        Assert.Equal(3, c.Nodes.Count);                 // the ends stay
        c.Remove(1);
        Assert.Equal(2, c.Nodes.Count);
        c.Remove(0);
        Assert.Equal(2, c.Nodes.Count);
        Assert.Equal(0, c.Nearest(0.01, 0.1));
        Assert.Null(c.Nearest(0.5, 0.9));
    }

    [Fact]
    public void EntryAndHistoryRoundTrip()
    {
        var c = new ToneCurve { Kind = "catmull" };
        c.Add(0.25, 0.4);
        c.Add(0.75, 0.7);
        var e = c.Entry()!;
        Assert.Equal("catmull", e["curve"]!["type"]!.GetValue<string>());
        var nodes = e["curve"]!["nodes"]!.AsArray();
        Assert.Equal(4, nodes.Count);

        var history = new JsonArray(new JsonObject
        {
            ["operation"] = "rgbcurve", ["multi_priority"] = 0, ["enabled"] = true,
            ["curves"] = new JsonArray(new JsonObject { ["channel"] = 0, ["type"] = "catmull", ["nodes"] = nodes.DeepClone() }),
        });
        var back = ToneCurve.FromHistory(history);
        Assert.Equal(c.Nodes, back.Nodes);
        Assert.Equal("catmull", back.Kind);
        Assert.True(back.Active);
        Assert.True(ToneCurve.FromHistory(new JsonArray(new JsonObject { ["operation"] = "rgbcurve", ["enabled"] = false })).IsIdentity);

        // the drawn line passes through the nodes and never leaves the frame
        var pts = c.Sample();
        Assert.Equal(65, pts.Count);
        Assert.Equal(0.4, pts[16].Y, 9);
        Assert.All(pts, p => Assert.InRange(p.Y, 0, 1));
    }

    [Fact]
    public void ChannelCurvesAreTheirOwnInstance()
    {
        var none = new[] { new ToneCurve(), new ToneCurve(), new ToneCurve() };
        Assert.Null(ToneCurve.ChannelsEntry(none, false));
        Assert.Equal(false, ToneCurve.ChannelsEntry(none, true)!["enabled"]!.GetValue<bool>());
        var red = new ToneCurve { Kind = "cubic" };
        red.Add(0.5, 0.7);
        var e = ToneCurve.ChannelsEntry(new[] { red, new ToneCurve(), new ToneCurve() }, false)!;
        Assert.Equal(7, e["multi_priority"]!.GetValue<int>());
        var curves = e["curve"]!.AsArray();
        Assert.Equal(3, curves.Count);
        Assert.Equal("independent", curves[0]!["mode"]!.GetValue<string>());
        Assert.Equal("cubic", curves[0]!["type"]!.GetValue<string>());
        Assert.Equal(2, curves[2]!["nodes"]!.AsArray().Count);

        var history = new JsonArray(new JsonObject
        {
            ["operation"] = "rgbcurve", ["multi_priority"] = 7, ["enabled"] = true,
            ["curves"] = new JsonArray(new JsonObject
            {
                ["channel"] = 2, ["type"] = "monotone",
                ["nodes"] = new JsonArray(new JsonArray(0.0, 0.0), new JsonArray(0.5, 0.4), new JsonArray(1.0, 1.0)),
            }),
        });
        var back = ToneCurve.ChannelsFromHistory(history);
        Assert.Equal(0.4, back[2].Nodes[1].Y, 9);
        Assert.True(back[0].IsIdentity);
        Assert.True(ToneCurve.FromHistory(history).IsIdentity);   // the linked curve ignores that instance
    }
}
