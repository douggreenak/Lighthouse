using Lighthouse.Core;
using Xunit;

namespace Lighthouse.Core.Tests;

public class SlideshowTests
{
    [Fact]
    public void A_looping_show_comes_round()
    {
        var s = new SlideshowState<int>([1, 2, 3], interval: 3);
        Assert.Equal(1, s.Current);
        Assert.Equal("1 / 3", s.Position);
        Assert.Equal(3, s.Interval);
        Assert.Equal(2, s.Upcoming());
        Assert.True(s.Next()); Assert.True(s.Next());
        Assert.Equal(3, s.Current);
        Assert.Equal(1, s.Upcoming());
        Assert.True(s.Next());
        Assert.Equal(1, s.Current);
        Assert.True(s.Prev());
        Assert.Equal(3, s.Current);
    }

    [Fact]
    public void A_show_that_does_not_loop_stops_on_the_last_photo()
    {
        var s = new SlideshowState<int>([1, 2], loop: false);
        Assert.True(s.Next());
        Assert.Equal(2, s.Current);
        Assert.Equal(0, s.Upcoming());
        Assert.False(s.Next());
        Assert.False(s.Playing);
        Assert.True(s.Prev());
        Assert.Equal(1, s.Current);
        Assert.True(s.Toggle());
        Assert.False(s.Toggle());
    }

    [Fact]
    public void Shuffle_keeps_every_photo_and_repeats_with_the_same_seed()
    {
        var a = new SlideshowState<int>([1, 2, 3, 4, 5, 6], shuffle: true, seed: 7);
        Assert.Equal([1, 2, 3, 4, 5, 6], a.Items.OrderBy(x => x));
        Assert.NotEqual([1, 2, 3, 4, 5, 6], a.Items);
        Assert.Equal(a.Items, new SlideshowState<int>([1, 2, 3, 4, 5, 6], shuffle: true, seed: 7).Items);
    }

    [Fact]
    public void Speed_stays_within_the_choices()
    {
        var s = new SlideshowState<int>([1], interval: 99);
        Assert.Equal(5, s.Interval);
        Assert.Equal(0, s.Upcoming());
        s.Interval = SlideshowState<int>.Intervals[0];
        Assert.Equal(2, s.Faster());
        Assert.Equal(3, s.Slower());
        s.Interval = SlideshowState<int>.Intervals[^1];
        Assert.Equal(12, s.Slower());
        var e = new SlideshowState<int>([]);
        Assert.False(e.Next()); Assert.False(e.Prev());
        Assert.Equal("0 / 0", e.Position);
    }
}

public class LocationTests
{
    [Fact]
    public void Parses_rows_and_drops_unusable_ones()
    {
        var rows = Location.Parse("""
            [{"imgid":1,"filename":"a.jpg","latitude":64.8,"longitude":-147.7},
             {"imgid":2,"filename":"b.jpg","latitude":95,"longitude":0},
             {"imgid":3,"filename":"c.jpg"}]
            """);
        Assert.Single(rows);
        Assert.Equal(new Location(1, "a.jpg", 64.8, -147.7), rows[0]);
    }

    [Fact]
    public void Not_json_gives_nothing()
    {
        Assert.Empty(Location.Parse("oops"));
        Assert.Empty(Location.Parse(""));
        Assert.Empty(Location.Parse(null));
        Assert.Empty(Location.Parse("[]"));
    }

    [Fact]
    public void The_map_page_loads_leaflet_and_talks_to_the_window()
    {
        var html = Location.MapHtml();
        Assert.Contains("leaflet", html);
        Assert.Contains("tile.openstreetmap.org", html);
        Assert.Contains("OpenStreetMap", html);
        Assert.Contains("function setPins", html);
        Assert.Contains("function setPlacing", html);
    }
}

public class PrintOptionTests
{
    [Fact]
    public void The_print_file_is_a_large_jpeg_of_one_photo()
    {
        var a = PrintOptions.Arguments(7, @"C:\t\p.jpg");
        Assert.Equal(7, a["input"]!["imgid"]!.GetValue<int>());
        Assert.Equal("jpeg", a["format"]!.GetValue<string>());
        Assert.Equal(PrintOptions.LongEdge, a["width"]!.GetValue<int>());
        Assert.True(a["high_quality"]!.GetValue<bool>());
        Assert.Equal("lighthouse-print-7.jpg", PrintOptions.FileName(7));
    }
}


public class MaskNudgeTests
{
    [Fact]
    public void Moves_and_stays_on_the_picture()
    {
        var g = new LocalAdjustment(0, false);
        Assert.True(MaskGeometry.Nudge(g, 1, 0));
        Assert.Equal(0.5 + MaskGeometry.NudgeStep, g.X, 9);
        Assert.Equal(0.5, g.Y);
        var f = new LocalAdjustment(0, false);
        MaskGeometry.Nudge(f, 1, 0, fine: true);
        Assert.Equal(0.5 + MaskGeometry.NudgeStep / 5, f.X, 9);
        g.X = 0.999; MaskGeometry.Nudge(g, 1, 0);
        Assert.Equal(1, g.X);
    }

    [Fact]
    public void Turns_and_sizes()
    {
        var g = new LocalAdjustment(0, false);
        MaskGeometry.Nudge(g, -1, 0, resize: true);
        Assert.Equal(355, g.Rotation, 9);
        var e = new LocalAdjustment(0, true);
        var before = e.RadiusX;
        MaskGeometry.Nudge(e, 0, -1, resize: true);
        Assert.True(e.RadiusX > before);
        MaskGeometry.Nudge(e, 0, 1, resize: true); MaskGeometry.Nudge(e, 0, 1, resize: true);
        Assert.True(e.RadiusX < before);
    }

    [Fact]
    public void A_brush_stays_put()
    {
        var b = new LocalAdjustment(0, false) { Brush = true };
        Assert.False(MaskGeometry.Nudge(b, 1, 0));
    }
}

public class SubjectTests
{
    private const string Outline = """{"type":"path","border":0.003,"nodes":[[0.1,0.1,0.1,0.1,0.1,0.1],[0.9,0.1,0.9,0.1,0.9,0.1],[0.5,0.9,0.5,0.9,0.5,0.9]]}""";

    [Fact]
    public void The_default_mask_model_is_chosen()
    {
        var list = System.Text.Json.Nodes.JsonNode.Parse("""[{"id":"d","task":"denoise","default":true},{"id":"a","task":"mask"},{"id":"b","task":"mask","default":true,"status":"downloaded"}]""");
        Assert.Equal(("b", true), LocalAdjustment.MaskModel(list));
        Assert.Equal(("a", false), LocalAdjustment.MaskModel(System.Text.Json.Nodes.JsonNode.Parse("""[{"id":"a","task":"mask"}]""")));
        Assert.Null(LocalAdjustment.MaskModel(System.Text.Json.Nodes.JsonNode.Parse("""[{"id":"d","task":"denoise"}]""")));
    }

    [Fact]
    public void A_subject_becomes_an_adjustment_with_its_outline()
    {
        var a = LocalAdjustment.Subject(System.Text.Json.Nodes.JsonNode.Parse(Outline), []);
        Assert.NotNull(a);
        Assert.True(a!.Path);
        Assert.Equal(3, a.Nodes.Count);
        a.Values["exposure.exposure"] = 1;
        var shape = a.Entries()[0]["mask"]!["shapes"]![0]!;
        Assert.Equal("path", shape["type"]!.GetValue<string>());
        Assert.Equal(3, shape["nodes"]!.AsArray().Count);
        Assert.Empty(MaskGeometry.Handles(a, new MaskGeometry.Rect(0, 0, 100, 100)));
        Assert.False(MaskGeometry.Nudge(a, 1, 0));
        Assert.Null(LocalAdjustment.Subject(System.Text.Json.Nodes.JsonNode.Parse("""{"type":"brush"}"""), []));

        // a precise selection: a matte kept by the engine, sent as it is and read back
        var m = LocalAdjustment.Subject(System.Text.Json.Nodes.JsonNode.Parse("""{"type":"raster","matte":"abc.png"}"""), [])!;
        Assert.True(m.Raster);
        Assert.Equal("abc.png", m.Mask()["shapes"]![0]!["matte"]!.GetValue<string>());
        var history = new System.Text.Json.Nodes.JsonArray(new System.Text.Json.Nodes.JsonObject
        {
            ["operation"] = "exposure", ["multi_priority"] = 1, ["enabled"] = true, ["mask"] = m.Mask(),
            ["fields"] = new System.Text.Json.Nodes.JsonObject { ["exposure"] = 1.0 },
        });
        Assert.Equal("abc.png", LocalAdjustment.FromHistory(history)[0].Matte);
        var six = Enumerable.Range(1, 6).Select(k => new LocalAdjustment(k, false)).ToList();
        Assert.Null(LocalAdjustment.Subject(System.Text.Json.Nodes.JsonNode.Parse(Outline), six));
    }

    [Fact]
    public void A_saved_subject_reads_back()
    {
        var h = System.Text.Json.Nodes.JsonNode.Parse("[{\"operation\":\"exposure\",\"multi_priority\":1,\"enabled\":true,\"fields\":{\"exposure\":1.0},\"mask\":{\"shapes\":[" + Outline + "],\"opacity\":80,\"invert\":true}}]");
        var back = LocalAdjustment.FromHistory(h);
        Assert.Single(back);
        Assert.True(back[0].Path);
        Assert.Equal(3, back[0].Nodes.Count);
        Assert.Equal(80, back[0].Opacity);
    }
}
