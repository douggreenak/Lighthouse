using System.Text.Json.Nodes;
using Lighthouse.Core;
using Xunit;

namespace Lighthouse.Core.Tests;

public class LightroomTests
{
    [Fact]
    public void OnlyNonDefaultStepsCountAsEdited()
    {
        var auto = JsonNode.Parse("[{\"operation\":\"colorin\"},{\"operation\":\"colorout\"},{\"operation\":\"gamma\"},{\"operation\":\"flip\"}]");
        Assert.False(Lightroom.IsEdited(JsonNode.Parse("[]")));
        Assert.False(Lightroom.IsEdited(auto));
        Assert.True(Lightroom.IsEdited(JsonNode.Parse("[{\"operation\":\"colorin\"},{\"operation\":\"bilat\"}]")));
    }

    const string Xmp = """
        <x:xmpmeta><rdf:Description crs:Version="15.0" crs:ProcessVersion="11.0"
           crs:Exposure2012="+0.50" crs:Contrast2012="+20" crs:Highlights2012="-35"
           crs:Shadows2012="+15" crs:Whites2012="0" crs:Vibrance="+25" crs:Saturation="-10"
           crs:Sharpness="40" crs:Temperature="5200" crs:Tint="+4" crs:Clarity2012="+12"
           crs:HueAdjustmentRed="+10" crs:GrainAmount="20" crs:GrainSize="50"
           crs:ToneCurvePV2012Red="x"/></x:xmpmeta>
        """;

    const string Lua = """
        s = {
          AutoLateralCA = 0,
          Exposure2012 = -1.25,
          Contrast2012 = 10,
          ProcessVersion = "11.0",
          ToneCurvePV2012 = { 0, 0, 128, 140, 255, 255, },
          Shadows2012 = 40,
          GradientBasedCorrections = { { CorrectionAmount = 1, LocalExposure2012 = 0.3, }, },
          Dehaze = 12,
        }
        """;

    [Fact]
    public void CropEdgesBecomeCropPercentages()
    {
        var (v, un) = Lightroom.ToValues(new Dictionary<string, string>
        {
            ["HasCrop"] = "True", ["CropLeft"] = "0.1", ["CropTop"] = "0", ["CropRight"] = "0.9", ["CropBottom"] = "1", ["CropAngle"] = "2.5",
        });
        Assert.Equal(10, v["crop.cx"], 9);
        Assert.Equal(90, v["crop.cw"], 9);
        Assert.DoesNotContain("crop.cy", v.Keys);
        Assert.Equal(["CropAngle"], un);
        var real = Lightroom.ParseLua("s = { AILook = {  },\nColorGradeBlending = 50,\nDefringeGreenHueHi = 60,\nEnableDistractionRemoval = true,\nHDRMaxValue = 2.3,\nFilterList = {  },\nSharpenRadius = 1,\nGrainSize = 25,\nMaskGroupBasedCorrections = { { x = 1 } },\nSharpenRadius2 = 3 }");
        Assert.Equal(new[] { "MaskGroupBasedCorrections", "SharpenRadius2" }, Lightroom.ToValues(real).Unmapped);   // settings nobody touched are not reported
        Assert.DoesNotContain("crop.cx", Lightroom.ToValues(new Dictionary<string, string> { ["HasCrop"] = "False", ["CropLeft"] = "0.1" }).Values.Keys);
    }

    [Fact]
    public void SidecarSettingsBecomeSliderValues()
    {
        var x = Lightroom.ParseXmp(Xmp);
        Assert.Equal("+0.50", x["Exposure2012"]);
        var (v, un) = Lightroom.ToValues(x);
        Assert.Equal(0.5, v["exposure.exposure"]);
        Assert.Equal(-35, v["shadhi.highlights"]);
        Assert.Equal(40, v["sharpen.amount"]);
        Assert.Equal(5200, v["channelmixerrgb.temperature"]);
        Assert.Equal(15, v["grain.scale"], 9);                 // Lightroom's 0-100 size is scaled to 1-30
        Assert.DoesNotContain("toneequal.whites", v.Keys);     // a neutral setting is no edit
        Assert.DoesNotContain("Tint", un);
        Assert.Equal(10, v["colorequal.hue_red"]);
        Assert.DoesNotContain("ProcessVersion", un);
    }

    [Fact]
    public void CatalogTableSurvivesNestedTables()
    {
        var l = Lightroom.ParseLua(Lua);
        Assert.Equal("-1.25", l["Exposure2012"]);
        Assert.Equal("40", l["Shadows2012"]);
        Assert.Equal("12", l["Dehaze"]);                       // after a nested table
        Assert.Equal("11.0", l["ProcessVersion"]);
        Assert.Equal("0,0;128,140;255,255", l["ToneCurvePV2012"]);
        Assert.DoesNotContain("CorrectionAmount", l.Keys);
        var (v, un) = Lightroom.ToValues(l);
        Assert.Equal(-1.25, v["exposure.exposure"]);
        Assert.Contains("GradientBasedCorrections", un);
        Assert.DoesNotContain("ToneCurvePV2012", un);             // the curve is carried over
        var cs = Lightroom.ToCurves(l);
        Assert.Equal([0], cs.Keys.ToArray());
        Assert.Equal(140.0 / 255, cs[0][1].Y, 9);
        var stack = Lightroom.CurveStack(l);
        Assert.Single(stack);
        Assert.Equal("rgbcurve", stack[0]["operation"]!.GetValue<string>());
    }

    [Fact]
    public void ReadsCurvesFromSidecarElements()
    {
        var x = Lightroom.ParseXmp("<crs:ToneCurvePV2012Blue><rdf:Seq><rdf:li>0, 0</rdf:li><rdf:li>100, 80</rdf:li><rdf:li>255, 255</rdf:li></rdf:Seq></crs:ToneCurvePV2012Blue>"
            + "<crs:ToneCurvePV2012><rdf:Seq><rdf:li>0, 0</rdf:li><rdf:li>255, 255</rdf:li></rdf:Seq></crs:ToneCurvePV2012>");
        Assert.Equal("0,0;100,80;255,255", x["ToneCurvePV2012Blue"]);
        Assert.Equal([3], Lightroom.ToCurves(x).Keys.ToArray());   // a flat curve is no edit
        Assert.Null(Lightroom.ParseCurve("0,0;0,255"));
        Assert.Null(Lightroom.ParseCurve("junk"));
    }

    [Fact]
    public void ValuesAreClamped()
    {
        var (v, _) = Lightroom.ToValues(new Dictionary<string, string> { ["Exposure2012"] = "99", ["Temperature"] = "0" });
        Assert.Equal(5, v["exposure.exposure"]);
        Assert.DoesNotContain("channelmixerrgb.temperature", v.Keys);
    }
}

public class CullingTests
{
    static PhotoState P(int id, int rating = 0, bool rejected = false, params string[] labels) => new(id, rating, rejected, labels);

    [Theory]
    [InlineData('3', 3)] [InlineData('0', 0)]
    public void DigitsRate(char c, int stars) => Assert.Equal(new CullAction.Rating(stars), Culling.ActionFor(c));

    [Fact]
    public void KeysMapToActions()
    {
        Assert.IsType<CullAction.Reject>(Culling.ActionFor('x'));
        Assert.Equal(new CullAction.Label("blue"), Culling.ActionFor('9'));
        Assert.Null(Culling.ActionFor('q'));
        Assert.IsType<CullAction.Flag>(Culling.ActionFor('p'));
    }

    [Fact]
    public void FlaggingToggles()
    {
        var a = new PhotoState(1, 0, false, [], false);
        var b = new PhotoState(2, 0, false, [], true);
        var (calls, after) = Culling.Plan([a, b], new CullAction.Flag());
        Assert.Equal("tag_images", calls[0].Tool);
        Assert.False(calls[0].Arguments["remove"]!.GetValue<bool>());
        Assert.True(after[1].Flagged && after[2].Flagged);
        var (calls2, after2) = Culling.Plan([b], new CullAction.Flag());
        Assert.True(calls2[0].Arguments["remove"]!.GetValue<bool>());
        Assert.False(after2[2].Flagged);
        Assert.Equal(Culling.FlagTag, new LibraryFilter(Flagged: true).Query()["tag"]!.GetValue<string>());
    }

    [Fact]
    public void RatingClearsTheRejectFlag()
    {
        var (calls, after) = Culling.Plan([P(1, 2, true), P(2)], new CullAction.Rating(4));
        Assert.Single(calls);
        Assert.Equal("set_rating", calls[0].Tool);
        Assert.Equal(4, after[1].Rating);
        Assert.False(after[1].Rejected);
    }

    [Fact]
    public void RejectingTwiceGivesBackTheStars()
    {
        var (calls, _) = Culling.Plan([P(1, 3), P(2, 3)], new CullAction.Reject());
        Assert.Equal(true, calls[0].Arguments["reject"]!.GetValue<bool>());
        var (back, after) = Culling.Plan([P(1, 3, true), P(2, 5, true)], new CullAction.Reject());
        Assert.Equal(2, back.Count);                           // one call per distinct stars
        Assert.Equal(3, back[0].Arguments["rating"]!.GetValue<int>());
        Assert.False(after[2].Rejected);
        Assert.Equal(5, after[2].Rating);
    }

    [Fact]
    public void LabelsToggle()
    {
        var (calls, after) = Culling.Plan([P(1, 0, false, "red"), P(2)], new CullAction.Label("red"));
        Assert.True(calls[0].Arguments["toggle"]!.GetValue<bool>());
        Assert.Empty(after[1].Labels);
        Assert.Equal(["red"], after[2].Labels);
    }
}

public class FilterTests
{
    static JsonNode Im(int id, string path, int rating, bool rej = false) =>
        new JsonObject { ["imgid"] = id, ["path"] = path, ["rating"] = rating, ["rejected"] = rej };

    [Fact]
    public void QueryOnlyCarriesWhatIsSet()
    {
        Assert.Empty(new LibraryFilter().Query());
        var q = new LibraryFilter(3, "red", true).Query(7);
        Assert.Equal(7, q["film_roll"]!.GetValue<int>());
        Assert.Equal(3, q["rating"]!.GetValue<int>());
        Assert.Equal("red", q["color"]!.GetValue<string>());
        Assert.True(q["rejected"]!.GetValue<bool>());
        Assert.False(new LibraryFilter(Sort: "name").Active);
        Assert.True(new LibraryFilter(1).Active);
    }

    [Fact]
    public void Orders()
    {
        var images = new[] { Im(3, "/p/b.jpg", 5), Im(1, "/p/C.jpg", 2), Im(2, "/p/a.jpg", 5, true) };
        Assert.Equal([1, 2, 3], new LibraryFilter().Order(images).Select(i => i["imgid"]!.GetValue<int>()));
        Assert.Equal([2, 3, 1], new LibraryFilter(Sort: "name").Order(images).Select(i => i["imgid"]!.GetValue<int>()));
        Assert.Equal([3, 1, 2], new LibraryFilter(Sort: "rating").Order(images).Select(i => i["imgid"]!.GetValue<int>()));
    }

    [Fact]
    public void SearchesNamesAndReverses()
    {
        var images = new[] { Im(3, "/p/b.jpg", 5), Im(1, "/p/C.jpg", 2), Im(2, "/q/A2.jpg", 5) };
        int[] ids(LibraryFilter f) => f.Order(images).Select(i => i["imgid"]!.GetValue<int>()).ToArray();
        Assert.Equal([2], ids(new LibraryFilter(Text: " a2 ")));
        Assert.True(new LibraryFilter(Text: "x").Active);
        Assert.False(new LibraryFilter(Text: "  ").Active);
        Assert.Equal([3, 2, 1], ids(new LibraryFilter(Ascending: false)));
        var labeled = new[] { new JsonObject { ["imgid"] = 1, ["path"] = "a", ["color_labels"] = new JsonArray("blue") },
                              new JsonObject { ["imgid"] = 2, ["path"] = "b" },
                              new JsonObject { ["imgid"] = 3, ["path"] = "c", ["color_labels"] = new JsonArray("red") } };
        Assert.Equal([3, 1, 2], new LibraryFilter(Sort: "label").Order(labeled).Select(i => i["imgid"]!.GetValue<int>()));
    }
}

public class CullModeFilterTests
{
    static JsonNode Im(int id, int rating, bool rej = false) =>
        new JsonObject { ["imgid"] = id, ["path"] = "/p/" + id + ".jpg", ["rating"] = rating, ["rejected"] = rej };

    [Fact]
    public void UnratedKeepsOnlyUndecidedPhotos()
    {
        var f = new LibraryFilter(Unrated: true);
        Assert.True(f.Active);
        var kept = f.Order([Im(1, 0), Im(2, 3), Im(3, 0, true), Im(4, 0)]).Select(i => i["imgid"]!.GetValue<int>());
        Assert.Equal([1, 4], kept);
        Assert.False(new LibraryFilter().Active);
    }
}

public class HistogramTests
{
    [Fact]
    public void CountsAndClipping()
    {
        // two RGBA pixels: pure white, pure black
        byte[] px = [255, 255, 255, 255, 0, 0, 0, 255];
        var h = Histogram.Compute(px, 2, 1, 8, 4);
        Assert.Equal(2, h.Pixels);
        Assert.Equal(1, h.Red[255]);
        Assert.Equal(1, h.Blue[0]);
        Assert.Equal(1, h.ClippedHighlights);
        Assert.Equal(1, h.ClippedShadows);
        Assert.Equal(0.5, h.HighlightFraction);
    }

    [Fact]
    public void BgraIsReadWithRedThird()
    {
        byte[] px = [0, 0, 200, 255];           // B G R A
        var h = Histogram.Compute(px, 1, 1, 4, 4, redAt: 2);
        Assert.Equal(1, h.Red[200]);
        Assert.Equal(1, h.Blue[0]);
    }
}

public class PresetTests
{
    [Fact]
    public void NamesAreParsedAndGrouped()
    {
        var p = Preset.Parse("_l10n_darktable|_l10n_camera styles|Canon|EOS 5D");
        Assert.True(p.BuiltIn);
        Assert.Equal("EOS 5D", p.Title);
        Assert.Equal("camera styles / Canon", p.Group);
        Assert.False(Preset.Parse("My look").BuiltIn);
    }

    [Fact]
    public void MineComeFirstAndBuiltInsAreCapped()
    {
        var list = new List<Preset> { Preset.Parse("Warm") };
        for (var i = 0; i < 90; i++) list.Add(Preset.Parse($"_l10n_cam|Canon|M{i}"));
        var sec = Preset.Sections(list);
        Assert.Equal("My presets", sec[0].Heading);
        Assert.Equal(Preset.BuiltInShown, sec[1].Items.Count);
        Assert.Equal(90, Preset.Sections(list, "m")[1].Items.Count);
    }

    [Fact]
    public void RevertCall()
    {
        Assert.Equal("reset_history", Preset.RevertCall(0, null).Tool);
        var c = Preset.RevertCall(3, null);
        Assert.Equal("render", c.Tool);
        Assert.Equal(3, c.Arguments["history_end"]!.GetValue<int>());
        Assert.NotEmpty(c.Arguments["stack"]!.AsArray());
    }
}

public class ExportTests
{
    [Fact]
    public void DenoiseSaysHowFarItIsAndWhatCameOfIt()
    {
        Assert.True(DenoiseRun.IsRaw(@"C:\x\a.CR3"));
        Assert.False(DenoiseRun.IsRaw(@"C:\x\a.jpg"));
        var r = new DenoiseRun(1) { Fraction = 0.345 };
        Assert.Equal("Denoising, 34%", r.Progress().Text);
        r.Finished(7);
        Assert.True(r.Over);
        Assert.Equal("The denoised photo is ready", r.Summary());
        r = new DenoiseRun(4);
        r.Finished(7);
        r.Fraction = 0.5;
        Assert.Equal(("Denoising 2 of 4", 0.375), r.Progress());
        r.WentWrong("not a raw photo");
        r.Cancelled = true;
        Assert.Equal("Denoise stopped after 1 of 4 photos", r.Summary());
        r = new DenoiseRun(2);
        r.Finished(7);
        r.WentWrong("not a raw photo");
        Assert.Equal("Denoised 1 of 2 photos. The first problem: not a raw photo", r.Summary());
    }

    [Fact]
    public void AnExportGoesOnPastABadPhotoAndGivesUpWhenNothingWorks()
    {
        var r = new ExportRun(5, @"C:\out\Wedding prints");
        r.Exported();
        r.WentWrong("the file is missing");
        Assert.False(r.Over);
        Assert.Equal(("Exporting 3 of 5", 0.4), ExportRun.Progress([r]));
        for (var i = 0; i < 3; i++) r.Exported();
        Assert.True(r.Over);
        Assert.Equal(("Exported 4 of 5 photos to Wedding prints. The first problem: the file is missing", true), r.Summary());

        r = new ExportRun(200, @"C:\out");
        for (var i = 0; i < 3; i++) r.WentWrong("disk full");
        Assert.True(r.Over);
        Assert.Equal(("Export failed: disk full", false), r.Summary());

        r = new ExportRun(20, @"C:\out");
        r.Exported();
        r.Cancelled = true;
        Assert.True(r.Over);
        Assert.Equal(("Export stopped after 1 of 20 photos", true), r.Summary());
    }

    [Fact]
    public void LongEdgeIsABoundingBox()
    {
        var a = ExportOptions.Arguments([1, 2], @"C:\out", "jpeg", 90, 1920);
        Assert.Equal(1920, a["width"]!.GetValue<int>());
        Assert.Equal(1920, a["height"]!.GetValue<int>());
        Assert.Equal(90, a["quality"]!.GetValue<int>());
        var b = ExportOptions.Arguments([1], @"C:\out", "png", null, 0);
        Assert.False(b.ContainsKey("width"));
        Assert.False(b.ContainsKey("quality"));
    }
}

public class SettingsTests
{
    [Fact]
    public void CopiesTheLatestPlainSettingsOfEachModule()
    {
        var h = JsonNode.Parse("""
        [
          {"operation":"exposure","enabled":true,"multi_priority":0,"fields":{"exposure":0.3}},
          {"operation":"exposure","enabled":true,"multi_priority":0,"fields":{"exposure":0.5}},
          {"operation":"colorin","enabled":true,"multi_priority":0,"fields":{"x":1}},
          {"operation":"sharpen","enabled":false,"multi_priority":1,"fields":{"radius":2}},
          {"operation":"curve","enabled":true,"multi_priority":0,"fields":{"nodes":[1,2]}},
          {"operation":"colorbalancergb","enabled":false,"multi_priority":0,"fields":{"saturation":2.0}}
        ]
        """);
        var s = Settings.StackFromHistory(h);
        Assert.Equal(["colorbalancergb", "exposure"], s.Select(e => e!["operation"]!.GetValue<string>()).ToArray());
        Assert.Equal(0.5, s[1]!["params"]!["exposure"]!.GetValue<double>());
        Assert.False(s[0]!["enabled"]!.GetValue<bool>());
        // tone curves travel as curves; anything else that holds points or shapes stays with its photo
        var p = Settings.StackFromHistory(JsonNode.Parse("""
        [ {"operation":"rgbcurve","multi_priority":7,"partial":true,"fields":{},"curves":[{"channel":0,"nodes":[[0,0],[1,1]]}]},
          {"operation":"retouch","partial":true,"fields":{"formid":0}},
          {"operation":"vignette","fields":{"center.x":0.2}} ]
        """));
        Assert.Equal(["rgbcurve", "vignette"], p.Select(e => e!["operation"]!.GetValue<string>()).ToArray());
        Assert.Equal(7, p[0]!["multi_priority"]!.GetValue<int>());
        Assert.NotNull(p[0]!["curve"]);
        Assert.Equal("a.jpg has no edits to copy", Settings.Describe(0, "a.jpg"));
        Assert.Equal("Copied 1 edit from a.jpg", Settings.Describe(1, "a.jpg"));
    }
}

public class LightroomPresetTests
{
    [Fact]
    public void ReadsLrtemplateAndXmpPresets()
    {
        var lrt = "s = {\n\ttitle = \"Warm Pop\",\n\tvalue = {\n\t\tsettings = {\n\t\t\tExposure2012 = 0.5,\n\t\t\tToneCurvePV2012 = {\n\t\t\t\t{ 0, 0 }, { 255, 255 },\n\t\t\t},\n\t\t\tVibrance = 15,\n\t\t},\n\t},\n}\n";
        var (name, crs) = Lightroom.ParsePreset(lrt, "x.lrtemplate");
        Assert.Equal("Warm Pop", name);
        Assert.Equal("0.5", crs["Exposure2012"]);
        Assert.Equal("15", crs["Vibrance"]);
        Assert.Equal(0.5, Lightroom.ToValues(crs).Values["exposure.exposure"], 6);
        var (n2, c2) = Lightroom.ParsePreset("<x:xmpmeta><rdf:Description crs:PresetType=\"Normal\" crs:Exposure2012=\"+0.50\" crs:Name=\"Cool Fade\"/></x:xmpmeta>", "p.xmp");
        Assert.Equal("Cool Fade", n2);
        Assert.Equal(0.5, Lightroom.ToValues(c2).Values["exposure.exposure"], 6);
    }
}

public class IngestTests
{
    [Fact]
    public void ArgumentsAndSummary()
    {
        var a = Ingest.Arguments("/card", "/photos", " {name}.{ext} ", "/bak", "Warm", "trip, 2026 ,,");
        Assert.Equal("{name}.{ext}", a["rename"]!.GetValue<string>());
        Assert.Equal(["trip", "2026"], a["keywords"]!.AsArray().Select(k => k!.GetValue<string>()).ToArray());
        Assert.Equal("/bak", a["backup"]!.GetValue<string>());
        Assert.Equal("Warm", a["style"]!.GetValue<string>());
        Assert.False(Ingest.Arguments("/c", "/p", "", "", "", "").ContainsKey("rename"));
        Assert.Equal("Imported 1 new photo, 2 already there, 3 backed up",
            Ingest.Summary(JsonNode.Parse("{\"import\":{\"imported\":1},\"already_in_destination\":2,\"backed_up\":3}")));
    }

    [Theory]
    [InlineData(16, 0, 0, "16 photos imported")]
    [InlineData(1, 2, 3, "1 photo imported, 2 already here, 3 could not be read")]
    [InlineData(0, 4, 0, "These photos are already here")]
    [InlineData(0, 0, 0, "No photos found there")]
    public void ImportSentence(int imported, int already, int failed, string words) =>
        Assert.Equal(words, Ingest.ImportWords(new JsonObject { ["imported"] = imported, ["already"] = already, ["failed"] = failed }));

    [Fact]
    public void QuickFiltersListWhatExists()
    {
        var c = ViewCounts.Of(JsonNode.Parse("""
            [{"rating":4,"color_labels":["Red"]},{"rating":2,"flagged":true},{"rating":5,"rejected":true,"edited":true},{}]
            """)!.AsArray());
        Assert.Equal(4, c.Total);
        Assert.Equal(1, c["label:red"]);
        Assert.Equal(2, c["stars:1"]);
        Assert.Equal(0, c["stars:5"]);
        Assert.Equal(["edited", "flagged", "rejected", "label:red", "stars:4", "stars:2"],
            new[] { "edited", "flagged", "rejected", "label:red", "label:blue", "stars:5", "stars:4", "stars:3", "stars:2", "stars:1" }.Where(c.Listed));
    }
}

public class LightroomCollectionTests
{
    [Fact]
    public void BlackAndWhiteTakesTheColorOut()
    {
        var (v, un) = Lightroom.ToValues(new Dictionary<string, string> { ["ConvertToGrayscale"] = "True", ["GrayMixerRed"] = "-20" });
        Assert.Equal(-100, v["colorbalancergb.saturation_global"]);
        Assert.Equal(-100, v["colorbalancergb.chroma_global"]);
        Assert.Equal(["GrayMixer"], un);
        var (none, noneUn) = Lightroom.ToValues(new Dictionary<string, string> { ["ConvertToGrayscale"] = "False" });
        Assert.Empty(none);
        Assert.Empty(noneUn);
    }

    [Fact]
    public void LocalAdjustmentsAreReadFromTheCatalog()
    {
        const string lua = """
            s = { MaskGroupBasedCorrections = { { CorrectionActive = true,
            CorrectionAmount = 1,
            CorrectionMasks = { { MaskInverted = false,
            Masks = { { Dabs = { "d 0.475595 0.143125",
            "d 0.494292 0.154181" },
            Flow = 1,
            Radius = 0.098521,
            What = "Mask/Paint" } },
            What = "Mask/Aggregate" } },
            LocalCurveRefineSaturation = 100,
            LocalExposure2012 = 0.25,
            What = "Correction" },
            { CorrectionActive = true,
            CorrectionAmount = 1,
            CorrectionMasks = { { Angle = 0,
            Bottom = 0.75,
            Feather = 50,
            Flipped = true,
            Left = 0.25,
            MaskInverted = false,
            Right = 0.75,
            Top = 0.25,
            What = "Mask/CircularGradient" } },
            LocalContrast2012 = 0.2,
            What = "Correction" },
            { CorrectionActive = true,
            CorrectionMasks = { { What = "Mask/Image" } },
            LocalExposure2012 = 1,
            What = "Correction" } } }
            """;
        var (found, unread) = LightroomLocal.Adjustments(lua, 16.0 / 9);
        Assert.Equal(["Mask/Image"], unread);
        Assert.Equal(2, found.Count);
        Assert.True(found[0].Brush);
        Assert.Equal((0.475595, 0.143125), found[0].Points[0]);
        Assert.Equal(0.098521, found[0].BrushSize, 9);
        Assert.Equal(1.0, found[0].Values["exposure.exposure"]);
        Assert.True(found[1].Ellipse);
        Assert.Equal(0.5, found[1].X, 9);
        Assert.Equal(0.25 * 16 / 9, found[1].RadiusX, 9);
        Assert.Equal(0.25, found[1].RadiusY, 9);
        Assert.False(found[1].Invert);
        Assert.Equal([1, 2], LocalAdjustment.Stack(found).Select(e => e["multi_priority"]!.GetValue<int>()).ToArray());
    }

    [Fact]
    public void FileNamesSortAsPeopleCountThem()
    {
        var names = new[] { "IMG_10.jpg", "img_2.jpg", "IMG_1.jpg" };
        Assert.Equal(["IMG_1.jpg", "img_2.jpg", "IMG_10.jpg"], names.OrderBy(LibraryFilter.NaturalKey, StringComparer.Ordinal).ToArray());
    }

    [Fact]
    public void UpdateScriptKeepsAccentedFolders()
    {
        var path = Path.GetTempFileName();
        try
        {
            Updater.WriteScript(path, "'C:\\Users\\José'");
            Assert.Equal(new byte[] { 0xEF, 0xBB, 0xBF }, File.ReadAllBytes(path).Take(3).ToArray());
        }
        finally { File.Delete(path); }
    }

    [Fact]
    public void SmartCollectionRulesAreEvaluated()
    {
        const double now = 1_800_000_000;
        var images = new List<SmartRules.Image>
        {
            new(1, 5, "Red", 1, now - 86400 * 3, now - 3600, "DNG", 0, "/p/a.dng"),
            new(2, 0, "", 0, now - 86400 * 90, now - 86400 * 10, "JPG", 2, "/p/b.jpg"),
            new(3, 3, "Blue", -1, null, null, "MOV", 1, "/p/c.mov"),
        };
        static string Rule(string combine, params string[] rules) =>
            "s = {\n" + string.Concat(rules.Select(r => "\t{\n" + r + "\t},\n")) + $"\tcombine = \"{combine}\",\n}}";
        Assert.Equal([1L], SmartRules.Members(Rule("intersect", "criteria = \"rating\",\noperation = \">=\",\nvalue = 4,\n"), images, now));
        Assert.Equal([1L], SmartRules.Members(Rule("intersect", "criteria = \"labelColor\",\noperation = \"==\",\nvalue = 1,\n"), images, now));
        Assert.Equal([1L], SmartRules.Members(Rule("intersect", "criteria = \"keywords\",\noperation = \"empty\",\n"), images, now));
        Assert.Equal([1L], SmartRules.Members(Rule("intersect",
            "criteria = \"captureTime\",\noperation = \"inLast\",\nvalue = 1,\nvalue_units = \"months\",\n"), images, now));
        Assert.Equal([3L], SmartRules.Members(Rule("intersect", "criteria = \"fileFormat\",\noperation = \"==\",\nvalue = \"VIDEO\",\n"), images, now));
        var two = new[] { "criteria = \"rating\",\noperation = \">=\",\nvalue = 3,\n", "criteria = \"pick\",\noperation = \"==\",\nvalue = 1,\n" };
        Assert.Equal([1L], SmartRules.Members(Rule("intersect", two), images, now));
        Assert.Equal([1L, 3L], SmartRules.Members(Rule("union", two), images, now));
        Assert.Null(SmartRules.Members(Rule("intersect", "criteria = \"colorProfile\",\noperation = \"==\",\nvalue = \"sRGB\",\n"), images, now));
        Assert.Null(SmartRules.Members("s = {}", images, now));
    }

    [Fact]
    public void CollectionsAreReadWithTheirSetsAndSmartOnesListed()
    {
        var path = Path.Combine(Path.GetTempPath(), $"collections-{Guid.NewGuid():N}.lrcat");
        try
        {
            using (var db = new Microsoft.Data.Sqlite.SqliteConnection($"Data Source={path}"))
            {
                db.Open();
                using var cmd = db.CreateCommand();
                cmd.CommandText = """
                    CREATE TABLE AgLibraryRootFolder(id_local INTEGER PRIMARY KEY, absolutePath TEXT);
                    CREATE TABLE AgLibraryFolder(id_local INTEGER PRIMARY KEY, pathFromRoot TEXT, rootFolder INT);
                    CREATE TABLE AgLibraryFile(id_local INTEGER PRIMARY KEY, baseName TEXT, extension TEXT, folder INT);
                    CREATE TABLE Adobe_images(id_local INTEGER PRIMARY KEY, rootFile INT);
                    CREATE TABLE AgLibraryCollection(id_local INTEGER PRIMARY KEY, name TEXT, creationId TEXT, parent INT);
                    CREATE TABLE AgLibraryCollectionImage(id_local INTEGER PRIMARY KEY, collection INT, image INT);
                    INSERT INTO AgLibraryRootFolder VALUES (1, '/photos/');
                    INSERT INTO AgLibraryFolder VALUES (1, '', 1);
                    INSERT INTO AgLibraryFile VALUES (1, 'a', 'jpg', 1);
                    INSERT INTO Adobe_images VALUES (1, 1);
                    INSERT INTO AgLibraryCollection VALUES (1, 'Trips', 'com.adobe.ag.library.group', NULL);
                    INSERT INTO AgLibraryCollection VALUES (2, 'Iceland', 'com.adobe.ag.library.collection', 1);
                    INSERT INTO AgLibraryCollection VALUES (3, 'Best', 'com.adobe.ag.library.smart_collection', NULL);
                    INSERT INTO AgLibraryCollectionImage VALUES (1, 2, 1);
                    INSERT INTO AgLibraryCollectionImage VALUES (2, 3, 1);
                    """;
                cmd.ExecuteNonQuery();
            }
            var (collections, smart) = Lightroom.Collections(path);
            Assert.Equal(["/photos/a.jpg"], collections["Trips|Iceland"]);
            Assert.Single(collections);
            Assert.Equal(["Best"], smart);
        }
        finally
        {
            Microsoft.Data.Sqlite.SqliteConnection.ClearAllPools();
            File.Delete(path);
        }
    }
}

public class LibraryRestoreTests
{
    private static void Make(string path, int n)
    {
        using var db = new Microsoft.Data.Sqlite.SqliteConnection($"Data Source={path};Pooling=False");
        db.Open();
        using var cmd = db.CreateCommand();
        cmd.CommandText = "CREATE TABLE images(id INTEGER);" + string.Concat(Enumerable.Range(0, n).Select(i => $"INSERT INTO images VALUES ({i});"));
        cmd.ExecuteNonQuery();
    }

    [Fact]
    public void ARestoreReplacesTheLibraryAndKeepsTheOldOne()
    {
        var dir = Path.Combine(Path.GetTempPath(), "restore-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(dir);
        try
        {
            string lib = Path.Combine(dir, "library.db"), bak = Path.Combine(dir, "old.db"), bad = Path.Combine(dir, "bad.db");
            Make(lib, 5); Make(bak, 2);
            File.WriteAllText(bad, "not a database");
            Assert.Equal(2, LibraryRestore.Check(bak));
            Assert.Throws<LibraryRestore.RestoreException>(() => LibraryRestore.Restore(lib, bad));
            Assert.Equal(5, LibraryRestore.Check(lib));
            var kept = LibraryRestore.Restore(lib, bak);
            Assert.Equal(2, LibraryRestore.Check(lib));
            Assert.Equal(5, LibraryRestore.Check(kept));
        }
        finally { Microsoft.Data.Sqlite.SqliteConnection.ClearAllPools(); Directory.Delete(dir, true); }
    }
}

public class CropMathTests
{
    [Fact]
    public void CentersTheLargestCropOfAShape()
    {
        Assert.Equal((0, 0, 100, 100), CropMath.ForAspect(null, 1.5));
        var (l, t, r, b) = CropMath.ForAspect(1, 1.5);       // a square out of a 3:2 photo
        Assert.Equal(0, t); Assert.Equal(100, b);
        Assert.Equal(100 / 1.5, r - l, 6);
        Assert.Equal(50, (l + r) / 2, 6);
        var (l2, t2, r2, b2) = CropMath.ForAspect(2, 1.5);   // wider than the photo: trim the top and bottom
        Assert.Equal((0, 100), (l2, r2));
        Assert.Equal(75, b2 - t2, 6);
    }
}

public class CardTests
{
    private static void Touch(string root, string rel)
    {
        var f = Path.Combine(root, rel);
        Directory.CreateDirectory(Path.GetDirectoryName(f)!);
        File.WriteAllText(f, "x");
    }

    [Fact]
    public void CardFolderAndCount()
    {
        var t = Path.Combine(Path.GetTempPath(), "cards-" + Guid.NewGuid());
        try
        {
            var card = Path.Combine(t, "EOS_DIGITAL");
            for (var i = 0; i < 3; i++) Touch(card, $"DCIM/100CANON/IMG_000{i}.CR2");
            Touch(card, "DCIM/100CANON/IMG_0000.JPG");
            Touch(card, "DCIM/100CANON/._IMG_0001.JPG");     // macOS resource fork debris
            Touch(card, "DCIM/100CANON/MVI_0001.THM");
            Touch(card, "MISC/AUTPRINT.MRK");
            var found = Cards.Source(card);
            Assert.Equal("DCIM", Path.GetFileName(found!.Value.Folder));
            Assert.Equal(4, found.Value.Count);

            var lower = Path.Combine(t, "SD");
            Touch(lower, "dcim/100/a.jpg");                   // FAT cards vary in case
            Assert.Equal(1, Cards.Source(lower)!.Value.Count);

            var empty = Path.Combine(t, "EMPTY");
            Directory.CreateDirectory(Path.Combine(empty, "DCIM", "100CANON"));
            Assert.Null(Cards.Source(empty));                 // a card with nothing on it is not offered

            var drive = Path.Combine(t, "BACKUP");            // an external drive of photos is a library, not a card
            for (var i = 0; i < 5; i++) Touch(drive, $"Photos/p{i}.jpg");
            Assert.Null(Cards.Source(drive));
            Assert.Null(Cards.Source(null));
            Assert.Null(Cards.Source(Path.Combine(t, "nope")));
        }
        finally { Directory.Delete(t, true); }
    }

    [Fact]
    public void MessageWording()
    {
        Assert.Equal("EOS_DIGITAL inserted: 1 photo", Cards.Message("EOS_DIGITAL", 1));
        Assert.Equal("A camera card inserted: 12 photos", Cards.Message(null, 12));
        Assert.Equal("X inserted: many photos", Cards.Message("X", Cards.MaxScan));
    }
}

public class LongStrokeTests
{
    [Fact]
    public void PaintingPastAFullStrokeCarriesOnInANewOne()
    {
        var a = LocalAdjustment.New(false, [], true)!;
        var r = new MaskGeometry.Rect(0, 0, 1000, 1000);
        for (var i = 0; i < 2500; i++)
            Assert.True(MaskGeometry.Paint(a, 100 + i % 80 * 10, 100 + i / 80 * 25, r), $"point {i}");
        var runs = a.Strokes();
        Assert.Equal([900, 900, 702], runs.Select(s => s.Count).ToArray());
        Assert.Equal(runs[0][^1], runs[1][0]);
    }
}

public class FilmstripOrderTests
{
    [Fact]
    public void OldestFirstUndatedLastBurstsByName()
    {
        var photos = new[] { (Id: 1, Taken: 0L, Name: "a.jpg"), (Id: 2, Taken: 500L, Name: "b10.jpg"), (Id: 3, Taken: 100L, Name: "z.jpg"),
                             (Id: 4, Taken: 500L, Name: "B02.jpg") };
        var order = LibraryFilter.Filmstrip(photos, p => p.Taken, p => p.Name, p => p.Id).Select(p => p.Id);
        Assert.Equal([3, 4, 2, 1], order.ToArray());
    }
}

public class EditedFilterTests
{
    [Fact]
    public void ShowsOnlyPhotosWithEdits()
    {
        var images = (JsonArray)JsonNode.Parse("""[{"imgid":1},{"imgid":2,"edited":true}]""")!;
        Assert.Equal([2], new LibraryFilter(Edited: true).Order(images.Select(i => i!)).Select(i => i["imgid"]!.GetValue<int>()).ToArray());
    }
}

public class CompanionTests
{
    [Fact]
    public void NewPinIsSixDigits()
    {
        for (var i = 0; i < 50; i++) { var p = CompanionSettings.NewPin(); Assert.Equal(6, p.Length); Assert.True(CompanionSettings.IsValidPin(p)); }
    }

    [Fact]
    public void DefaultsAreOffWithASteadyPortAndChoicesAreRemembered()
    {
        var file = Path.Combine(Path.GetTempPath(), "lh-companion-" + Guid.NewGuid().ToString("N") + ".json");
        try
        {
            var s = CompanionSettings.Load(file);
            Assert.False(s.On);
            Assert.Equal(8765, s.Port);
            Assert.True(CompanionSettings.IsValidPin(s.Pin));
            new CompanionSettings(true, "123456", 9000).Save(file);
            Assert.Equal(new CompanionSettings(true, "123456", 9000), CompanionSettings.Load(file));
            File.WriteAllText(file, "{\"on\":true,\"pin\":\"12ab\",\"port\":-5}");      // damaged: replaced, not trusted
            var d = CompanionSettings.Load(file);
            Assert.True(CompanionSettings.IsValidPin(d.Pin));
            Assert.Equal(8765, d.Port);
            File.WriteAllText(file, "not json");
            Assert.False(CompanionSettings.Load(file).On);
        }
        finally { File.Delete(file); }
    }

    [Fact]
    public void StatusParses()
    {
        var s = CompanionStatus.Parse("{\"running\":true,\"port\":8765,\"pin\":\"042042\",\"clients\":2,\"urls\":[\"http://10.0.0.5:8765/\"]}");
        Assert.True(s.Running);
        Assert.Equal(8765, s.Port);
        Assert.Equal("042042", s.Pin);
        Assert.Equal(2, s.Clients);
        Assert.Equal(["http://10.0.0.5:8765/"], s.Urls);
        Assert.False(CompanionStatus.Parse("not json").Running);
    }
}

public class MergeSettingsTests
{
    [Fact]
    public void DefaultsMatchTheEngine()
    {
        Assert.Equal(new Dictionary<string, double> { ["align"] = 1, ["contrast"] = 1, ["saturation"] = 1, ["exposure"] = 0, ["quality"] = 95 }, MergeSettings.Defaults("hdr"));
        Assert.Equal(new Dictionary<string, double> { ["confidence"] = 0.6, ["crop"] = 1, ["scans"] = 0, ["quality"] = 95 }, MergeSettings.Defaults("panorama"));
    }

    [Fact]
    public void StoredSettingsStayInRange()
    {
        var m = MergeSettings.Merged("hdr", new Dictionary<string, double> { ["contrast"] = 9, ["quality"] = 10, ["nonsense"] = 4 });
        Assert.Equal(2, m["contrast"]);
        Assert.Equal(50, m["quality"]);
        Assert.False(m.ContainsKey("nonsense"));
        Assert.Equal(1, m["align"]);
    }

    [Fact]
    public void RecordParsesAndKnowsWhenItCanBeRedone()
    {
        var r = MergeRecord.Parse("{\"mode\":\"panorama\",\"settings\":{\"confidence\":0.3,\"crop\":0},\"hide_sources\":true,\"sources\":[{\"present\":true},{\"present\":true}]}");
        Assert.Equal("panorama", r!.Mode);
        Assert.Equal(0.3, r.Settings["confidence"]);
        Assert.True(r.HideSources);
        Assert.True(r.CanRedo);
        Assert.False(MergeRecord.Parse("{\"mode\":\"hdr\",\"sources\":[{\"present\":true},{\"present\":false}]}")!.CanRedo);
        Assert.Null(MergeRecord.Parse("not json"));
    }

    [Fact]
    public void PrefsRememberAChoice()
    {
        var old = Prefs.File;
        Prefs.File = Path.Combine(Path.GetTempPath(), "lh-prefs-" + Guid.NewGuid().ToString("N") + ".json");
        try
        {
            Assert.False(Prefs.GetBool("x"));
            Prefs.Set("x", true);
            Assert.True(Prefs.GetBool("x"));
            File.WriteAllText(Prefs.File, "garbage");
            Assert.False(Prefs.GetBool("x"));
        }
        finally { File.Delete(Prefs.File); Prefs.File = old; }
    }
}

public class RelinkTests
{
    [Fact]
    public void LastPartReadsAnySystemsPath()
    {
        Assert.Equal("Trip", RollInfo.LastPart("/Users/me/Photos/Trip"));
        Assert.Equal("Trip", RollInfo.LastPart("D:\\Photos\\Trip\\"));
        Assert.Equal("", RollInfo.LastPart(""));
    }

    [Fact]
    public void FolderStatusSaysWhatIsWrong()
    {
        var rows = FolderStatus.Parse("""[{"film_roll":1,"folder":"/v/Alaska","state":"offline"},{"film_roll":2,"folder":"D:\\Utah","state":"missing"}]""")!;
        Assert.Equal(["offline", "missing"], rows.Select(r => r.State));
        Assert.StartsWith("Network share or drive disconnected (Alaska)", FolderStatus.Summary(rows));
        Assert.Equal("The photos in Utah were moved or deleted.", FolderStatus.Summary([rows[1]]));
        Assert.Equal("", FolderStatus.Summary([new FolderStatus(1, "/a", "ok")]));
    }

    [Fact]
    public void CandidatesTryTheFolderOfTheSameNameFirst()
    {
        var r = new RollInfo(1, "", "/Users/me/Photos/Trip", 1, false);
        Assert.Equal([Path.Combine("D:\\Photos", "Trip"), "D:\\Photos"], RollInfo.Candidates(r, "D:\\Photos"));
        Assert.Equal("Trip", r.Title);
    }

    [Fact]
    public void ParseKeepsTheFields()
    {
        var r = RollInfo.Parse("[{\"film_roll\":7,\"name\":\"Trip\",\"folder\":\"/p/Trip\",\"images\":4,\"in_project\":true}]");
        Assert.Equal([new RollInfo(7, "Trip", "/p/Trip", 4, true)], r);
    }
}

public class ProjectSyncTests
{
    private static string Temp() => Directory.CreateDirectory(Path.Combine(Path.GetTempPath(), "lh-sync-" + Guid.NewGuid().ToString("N"))).FullName;

    private static Project Make(string root)
    {
        var share = Directory.CreateDirectory(Path.Combine(root, "share", "P.library")).FullName;
        File.WriteAllText(Path.Combine(root, "share", "P.lighthouse"), "{}");     // the write back looks for it
        return new Project(Path.Combine(root, "share", "P.lighthouse"), "P", Path.Combine(root, "work", "P.library"), share);
    }

    [Fact]
    public void NothingIsWrittenIntoAnUnpluggedShare()
    {
        var root = Temp();
        try
        {
            var p = Make(root);
            Write("v1", Path.Combine(p.Remote!, "library.db"), 100);
            ProjectSync.Prepare(p);
            Write("v2", Path.Combine(p.ConfigDir, "library.db"));
            Directory.Delete(Path.Combine(root, "share"), true);        // an unmounted share leaves its
            Directory.CreateDirectory(p.Remote!);                       // mount folder behind, empty
            Assert.False(ProjectSync.Push(p));
            Assert.Empty(Directory.EnumerateFileSystemEntries(p.Remote!));
        }
        finally { Directory.Delete(root, true); }
    }

    private static void Write(string text, string file, int ageSeconds = 0)
    {
        File.WriteAllText(file, text);
        File.SetLastWriteTimeUtc(file, DateTime.UtcNow.AddSeconds(-ageSeconds));
    }

    [Fact]
    public void FirstOpenCopiesTheCatalogAndPushWritesItBack()
    {
        var root = Temp();
        try
        {
            var p = Make(root);
            Write("v1", Path.Combine(p.Remote!, "library.db"), 100);
            Write("keep", Path.Combine(p.Remote!, ".hidden"));
            Assert.Null(ProjectSync.Prepare(p));
            Assert.Equal("v1", File.ReadAllText(Path.Combine(p.ConfigDir, "library.db")));
            Assert.False(File.Exists(Path.Combine(p.ConfigDir, ".hidden")));        // scratch is not state
            Write("v2", Path.Combine(p.ConfigDir, "library.db"));
            Assert.True(ProjectSync.Push(p));
            Assert.Equal("v2", File.ReadAllText(Path.Combine(p.Remote!, "library.db")));
        }
        finally { Directory.Delete(root, true); }
    }

    [Fact]
    public void ChangeOnTheShareAloneIsTaken()
    {
        var root = Temp();
        try
        {
            var p = Make(root);
            Write("v1", Path.Combine(p.Remote!, "library.db"), 100);
            ProjectSync.Prepare(p);
            Write("changed on share", Path.Combine(p.Remote!, "library.db"), 10);
            Assert.Null(ProjectSync.Prepare(p));
            Assert.Equal("changed on share", File.ReadAllText(Path.Combine(p.ConfigDir, "library.db")));
        }
        finally { Directory.Delete(root, true); }
    }

    [Fact]
    public void ChangeOnBothSidesKeepsTheLocalVersionBeside()
    {
        var root = Temp();
        try
        {
            var p = Make(root);
            Write("v1", Path.Combine(p.Remote!, "library.db"), 100);
            ProjectSync.Prepare(p);
            Write("local edit!", Path.Combine(p.ConfigDir, "library.db"), 20);
            Write("share edit", Path.Combine(p.Remote!, "library.db"), 10);
            Assert.NotNull(ProjectSync.Prepare(p));
            Assert.Equal("share edit", File.ReadAllText(Path.Combine(p.ConfigDir, "library.db")));
            Assert.Contains(Directory.GetDirectories(Path.GetDirectoryName(p.ConfigDir)!), d => d.Contains(".conflict-"));
        }
        finally { Directory.Delete(root, true); }
    }

    [Fact]
    public void AwayShareFailsPushQuietly()
    {
        var root = Temp();
        try
        {
            var notAFolder = Path.Combine(root, "afile");
            File.WriteAllText(notAFolder, "x");
            var p = Make(root) with { Remote = Path.Combine(notAFolder, "x") };      // a folder cannot be made inside a file, on any system
            Directory.CreateDirectory(p.ConfigDir);
            Write("x", Path.Combine(p.ConfigDir, "library.db"));
            Assert.False(ProjectSync.Push(p));
        }
        finally { Directory.Delete(root, true); }
    }

    [Fact]
    public void WorkDirIsPerProjectFile()
    {
        var s1 = Path.Combine(Path.GetTempPath(), "s", "A.lighthouse");
        var w = Path.Combine(Path.GetTempPath(), "w");
        var a = ProjectSync.WorkDir(s1, w);
        Assert.NotEqual(a, ProjectSync.WorkDir(Path.Combine(Path.GetTempPath(), "t", "A.lighthouse"), w));
        Assert.StartsWith("A-", Path.GetFileName(a));
        Assert.EndsWith(".library", a);
        Assert.True(ProjectSync.IsNetworkPath(@"\\server\share\A.lighthouse"));
    }
}

public class EngineDeathTests
{
    [Fact]
    public void DeathIsDescribedByStatusAndLastWords()
    {
        Assert.Equal("The engine exited with status 3.", EngineClient.DescribeDeath(3, "\n  \n"));
        Assert.StartsWith("The engine crashed (exit code 0xC0000005).", EngineClient.DescribeDeath(unchecked((int)0xC0000005), "boom\n\ntrace"));
        Assert.EndsWith("boom\ntrace", EngineClient.DescribeDeath(1, "boom\n\ntrace"));
        Assert.Equal("The engine stopped answering.", EngineClient.DescribeDeath(null, ""));
    }
}

public class CullUndoTests
{
    private static PhotoState S(int id, int r, bool rej, string[] labels, bool flag = false) => new(id, r, rej, labels, flag);

    [Fact]
    public void StarsComeBackBeforeTheRejectFlag()
    {
        var c = Culling.UndoCalls([(S(1, 3, false, []), S(1, 3, true, []))]);
        Assert.Single(c);
        Assert.Equal("set_rating", c[0].Tool);
        Assert.Equal(3, c[0].Arguments["rating"]!.GetValue<int>());
    }

    [Fact]
    public void RejectedPhotosAreRejectedAgainAfterTheirStars()
    {
        var c = Culling.UndoCalls([(S(7, 2, true, []), S(7, 5, false, []))]);
        Assert.Equal(2, c.Count);
        Assert.True(c[1].Arguments["reject"]!.GetValue<bool>());
    }

    [Fact]
    public void FlagsAndLabelsAreRestored()
    {
        var c = Culling.UndoCalls([(S(4, 0, false, ["red"], true), S(4, 0, false, ["blue"]))]);
        Assert.False(c.First(x => x.Tool == "tag_images").Arguments["remove"]!.GetValue<bool>());
        Assert.Equal(["blue", "red"], c.Where(x => x.Tool == "set_color_label").Select(x => x.Arguments["color"]!.GetValue<string>()));
    }

    [Fact]
    public void NothingChangedIsNoCalls() => Assert.Empty(Culling.UndoCalls([(S(1, 1, false, []), S(1, 1, false, []))]));
}

public class AiRemoveTests
{
    [Fact]
    public void PaintedStrokesAreCovered()
    {
        List<List<(double X, double Y)>> line = [[(0.3, 0.5), (0.5, 0.5)]];
        var spots = AiRemove.PlanPainted(line, 0.02, 1, null);
        Assert.True(spots.Count > 3);
        foreach (var x in new[] { 0.3, 0.4, 0.5 })
            Assert.Contains(spots, s => Math.Sqrt(Math.Pow(s.TX - x, 2) + Math.Pow(s.TY - 0.5, 2)) <= s.Radius);
        Assert.Single(AiRemove.PlanPainted([[(0.6, 0.6)]], 0.03, 1.5, null));
        var all = Enumerable.Range(0, 11).Select(y => new List<(double X, double Y)> { (0, y / 10.0), (1, y / 10.0) }).ToList();
        Assert.Empty(AiRemove.PlanPainted(all, 0.1, 1, null));
    }

    private static List<double[]> Square(double cx, double cy, double h) =>
        new[] { (cx - h, cy - h), (cx + h, cy - h), (cx + h, cy + h), (cx - h, cy + h) }.Select(p => new[] { p.Item1, p.Item2, p.Item1, p.Item2, p.Item1, p.Item2 }).ToList();

    [Fact]
    public void ASmallObjectGetsOneCircleOverIt()
    {
        var spots = AiRemove.Plan(Square(0.5, 0.5, 0.03), 1.5, null);
        var s = Assert.Single(spots);
        Assert.Equal(0.5, s.TX, 2);
        Assert.Equal("heal", s.Algo);
        Assert.True(Math.Abs(s.SX - s.TX) > 0.01);
    }

    [Fact]
    public void ABigObjectIsTiledAndAHugeOneRefused()
    {
        var tiled = AiRemove.Plan(Square(0.5, 0.5, 0.15), 1, null);
        Assert.True(tiled.Count > 1);
        Assert.All(tiled, s => Assert.Equal("clone", s.Algo));      // overlapping circles copy
        Assert.Empty(AiRemove.Plan(Square(0.5, 0.5, 0.4), 1, null));
    }

    [Fact]
    public void TheSourceComesFromLikePixelsOutsideTheObject()
    {
        int w = 60, h = 40;
        var rgb = new byte[w * h * 3];
        for (var y = 0; y < h; y++) for (var x = 0; x < w; x++) for (var c = 0; c < 3; c++) rgb[3 * (y * w + x) + c] = (byte)(x < w / 2 ? 20 : 220);
        var spots = AiRemove.Plan(Square(0.75, 0.5, 0.04), 1.5, new AiRemove.Pixels(w, h, rgb));
        Assert.True(Assert.Single(spots).SX > 0.5);
    }
}

public class BrushStrokeTests
{
    private static void Stroke(LocalAdjustment a, bool subtract, params (double, double)[] pts)
    {
        a.BeginStroke(subtract);
        a.Points.AddRange(pts);
    }

    [Fact]
    public void PressesMakeSeparateStrokesWithTheirOwnBrush()
    {
        var a = new LocalAdjustment(1, false, true) { BrushSize = 0.05 };
        Stroke(a, false, (0.1, 0.1), (0.2, 0.1));
        a.BrushSize = 0.1;
        Stroke(a, false, (0.8, 0.8), (0.9, 0.8));
        Assert.Equal(2, a.Strokes().Count);
        Assert.Equal(0.05, a.StrokeBrush(0).Size);
        Assert.Equal(0.1, a.StrokeBrush(1).Size);
        var shapes = (System.Text.Json.Nodes.JsonArray)a.Mask()["shapes"]!;
        Assert.Equal(2, shapes.Count);
        Assert.Equal(2, ((System.Text.Json.Nodes.JsonArray)shapes[0]!["points"]!).Count);
    }

    [Fact]
    public void ErasingIsSentAsSubtractAndAnOnlyErasedBrushHasNoMask()
    {
        var a = new LocalAdjustment(1, false, true);
        Stroke(a, true, (0.5, 0.5));
        Assert.True(a.Empty);
        Stroke(a, false, (0.4, 0.4));
        Assert.False(a.Empty);
        var shapes = (System.Text.Json.Nodes.JsonArray)a.Mask()["shapes"]!;
        Assert.Equal("subtract", shapes[0]!["op"]!.GetValue<string>());
        Assert.Null(shapes[1]!["op"]);
    }

    [Fact]
    public void StrengthenAndFeatherAreInTheMaskOnlyWhenSet()
    {
        var a = new LocalAdjustment(1, false, true);
        Stroke(a, false, (0.5, 0.5));
        Assert.Null(a.Mask()["strengthen"]);
        Assert.Null(a.Mask()["feather"]);
        a.Strengthen = true; a.Feather = 0.3;
        Assert.True(a.Mask()["strengthen"]!.GetValue<bool>());
        Assert.Equal(0.3, a.Mask()["feather"]!.GetValue<double>());
        var g = new LocalAdjustment(2, true) { Feather = 0.2 };
        Assert.Equal(0.2, g.Mask()["feather"]!.GetValue<double>());
    }

    [Fact]
    public void StrokesComeBackFromHistory()
    {
        var a = new LocalAdjustment(1, false, true);
        Stroke(a, false, (0.1, 0.1), (0.2, 0.2));
        Stroke(a, true, (0.7, 0.7));
        a.Strengthen = true; a.Feather = 0.1;
        System.Text.Json.Nodes.JsonNode history = new System.Text.Json.Nodes.JsonArray(new System.Text.Json.Nodes.JsonObject
        {
            ["operation"] = "exposure", ["multi_priority"] = 1, ["enabled"] = true, ["mask"] = a.Mask(),
            ["fields"] = new System.Text.Json.Nodes.JsonObject { ["exposure"] = 1.0 },
        });
        var back = LocalAdjustment.FromHistory(history).Single();
        Assert.Equal(2, back.Strokes().Count);
        Assert.True(back.StrokeBrush(1).Subtract);
        Assert.True(back.Strengthen);
        Assert.Equal(0.1, back.Feather, 6);
    }

    [Fact]
    public void APaintedPointFollowsAStrokeBreakWithoutTheDistanceCheck()
    {
        var a = new LocalAdjustment(1, false, true);
        var r = new MaskGeometry.Rect(0, 0, 100, 100);
        a.BeginStroke();
        Assert.True(MaskGeometry.Paint(a, 50, 50, r));
        a.BeginStroke();
        Assert.True(MaskGeometry.Paint(a, 50, 50, r));
        Assert.Equal(2, a.Strokes().Count);
    }
}

public class PhotoInfoTests
{
    [Fact]
    public void LinesCarryTheFileCameraAndExposure()
    {
        var meta = System.Text.Json.Nodes.JsonNode.Parse("""
            {"filename":"a.nef","dimensions":{"width":6000,"height":4000},
             "camera":{"maker":"NIKON CORPORATION","model":"NIKON Z 6","lens":"24-70mm f/4"},
             "exif":{"exposure":0.004,"aperture":4.0,"focal_length":35,"iso":400,"datetime_taken":"2024:05:06 12:34:56"}}
            """);
        Assert.Equal(["a.nef", "6000 × 4000 px (24.0 MP)", "NIKON Z 6", "24-70mm f/4", "1/250 s  ·  f/4  ·  35 mm  ·  ISO 400", "2024-05-06 12:34:56"], PhotoInfo.Lines(meta));
    }

    [Fact]
    public void MissingFieldsAreLeftOut()
    {
        var meta = System.Text.Json.Nodes.JsonNode.Parse("""{"filename":"b.jpg","exif":{"iso":0,"datetime_taken":"0000:00:00 00:00:00"}}""");
        Assert.Equal(["b.jpg"], PhotoInfo.Lines(meta));
        Assert.Empty(PhotoInfo.Lines(null));
    }
}

public class ErrorLogTests
{
    [Fact]
    public void AnErrorIsAppendedWithItsDetails()
    {
        var old = ErrorLog.File;
        ErrorLog.File = Path.Combine(Path.GetTempPath(), "lh-err-" + Guid.NewGuid().ToString("N"), "app-errors.log");
        try
        {
            ErrorLog.Write("first", new InvalidOperationException("boom"));
            ErrorLog.Write("second", null);
            var text = File.ReadAllText(ErrorLog.File);
            Assert.Contains("first", text);
            Assert.Contains("boom", text);
            Assert.Contains("second", text);
        }
        finally { try { Directory.Delete(Path.GetDirectoryName(ErrorLog.File)!, true); } catch (IOException) { } ErrorLog.File = old; }
    }
}

public class BrushRasterTests
{
    [Fact]
    public void AnErasingStrokeCutsOutWhatIsUnderIt()
    {
        var a = new LocalAdjustment(1, false, true) { BrushSize = 0.1 };
        a.BeginStroke(); a.Points.AddRange([(0.1, 0.5), (0.9, 0.5)]);
        a.BeginStroke(true); a.Points.AddRange([(0.5, 0.3), (0.5, 0.7)]);
        var c = BrushRaster.Coverage(a, 100, 100);
        Assert.Equal(1f, c[50 * 100 + 20]);      // painted, away from the erase
        Assert.Equal(0f, c[50 * 100 + 50]);      // erased where the second stroke crosses
        Assert.Equal(0f, c[10 * 100 + 10]);      // never painted
    }

    [Fact]
    public void OverlapsGetDarkerOnlyWhenStrengthened()
    {
        LocalAdjustment Two(bool strengthen)
        {
            var a = new LocalAdjustment(1, false, true) { BrushSize = 0.1, Strengthen = strengthen };
            a.BeginStroke(); a.Points.Add((0.5, 0.5));
            a.BeginStroke(); a.Points.Add((0.5, 0.5));
            return a;
        }
        Assert.Equal(1f, BrushRaster.Coverage(Two(false), 100, 100)[50 * 100 + 50]);
        Assert.Equal(1f, BrushRaster.Coverage(Two(true), 100, 100)[50 * 100 + 50]);       // two halves make a whole
        var one = new LocalAdjustment(1, false, true) { BrushSize = 0.1, Strengthen = true };
        one.BeginStroke(); one.Points.Add((0.5, 0.5));
        Assert.Equal(0.5f, BrushRaster.Coverage(one, 100, 100)[50 * 100 + 50]);
    }

    [Fact]
    public void CombinedMasksLoadAsTheyWereSaved()
    {
        var a = new LocalAdjustment(1, false) { Raster = true, Matte = "x.png", Invert = true };
        a.Values["exposure.exposure"] = 1;
        Assert.NotNull(a.Combine("add", new LocalAdjustment(1, true) { X = 0.3 }));
        Assert.NotNull(a.Combine("subtract", new LocalAdjustment(1, false) { Softness = 0.6 }));
        var brush = a.Combine("add", new LocalAdjustment(1, false, true))!.Shape;
        foreach (var y in new[] { 0.2, 0.3 }) { brush.BeginStroke(); brush.Points.Add((0.6, y)); brush.Points.Add((0.8, y)); }
        a.Eraser().BeginStroke();
        a.Eraser().Points.Add((0.1, 0.8));
        a.Limit = LocalAdjustment.RangeSpec.New("luminance");
        var ops = ((JsonArray)a.Mask()["shapes"]!).Select(s => s!["op"]?.GetValue<string>()).ToArray();
        Assert.Equal(new[] { null, null, "subtract", null, null, "subtract", "intersect" }, ops);
        var history = new JsonArray(new JsonObject
        {
            ["operation"] = "exposure", ["multi_priority"] = 1, ["enabled"] = true, ["fields"] = new JsonObject { ["exposure"] = 1.0 },
            ["mask"] = a.Mask(),
        });
        var back = Assert.Single(LocalAdjustment.FromHistory(history));
        Assert.True(back.Raster && back.Invert && back.Erasable);
        Assert.Equal(new[] { "Plus radial", "Without linear gradient", "Plus brush" }, back.Parts.Select(p => p.Name));
        Assert.Equal(2, back.Parts[2].Shape.Strokes().Count);
        Assert.Equal(a.Mask().ToJsonString(), back.Mask().ToJsonString());
        var twin = back.Duplicate([back])!;
        Assert.Equal(2, twin.K);
        Assert.Empty(twin.ActiveOps);
        Assert.Equal(back.Mask().ToJsonString(), twin.Mask().ToJsonString());
        twin.Parts[0].Shape.X = 0.9;
        Assert.Equal(0.3, back.Parts[0].Shape.X);
        back.Combine("add", new LocalAdjustment(1, true));
        Assert.Null(back.Combine("add", new LocalAdjustment(1, true)));
    }

    [Fact]
    public void ErasingPartOfADrawnMaskSurvivesAReload()
    {
        var a = new LocalAdjustment(1, ellipse: true);
        a.Values["exposure.exposure"] = 1;
        var brush = a.Eraser();
        brush.BrushSize = 0.1;
        brush.BeginStroke();
        brush.Points.Add((0.5, 0.5));
        var shapes = (JsonArray)a.Mask()["shapes"]!;
        Assert.Equal(2, shapes.Count);
        Assert.Equal("subtract", shapes[1]!["op"]!.GetValue<string>());
        var history = new JsonArray(new JsonObject
        {
            ["operation"] = "exposure", ["multi_priority"] = 1, ["enabled"] = true, ["fields"] = new JsonObject { ["exposure"] = 1.0 },
            ["mask"] = a.Mask(),
        });
        var back = Assert.Single(LocalAdjustment.FromHistory(history));
        Assert.True(back.Ellipse);
        Assert.Equal(0.1, back.Erase!.BrushSize, 6);
        Assert.Single(back.Erase.Strokes());
        Assert.Equal(2, ((JsonArray)back.Clone().Mask()["shapes"]!).Count);
    }

    [Fact]
    public void ClosedStacksShowOnePhoto()
    {
        static JsonNode P(int id, int stack) => new JsonObject { ["imgid"] = id, ["stack"] = stack };
        var listed = new List<JsonNode> { P(1, 2), P(2, 2), P(3, 0), P(4, 9), P(5, 9) };
        var (shown, counts) = Stacks.Collapse(listed, new HashSet<int>());
        Assert.Equal([2, 3, 4], shown.Select(i => i["imgid"]!.GetValue<int>()));
        Assert.Equal(2, counts[2]);
        Assert.Equal(2, counts[4]);      // the top is not listed: the first stands for the stack
        Assert.Equal(4, Stacks.Collapse(listed, new HashSet<int> { 2 }).Shown.Count);
        // photo 5 is a copy of photo 1, made later: beside it, not at the end
        Assert.Equal([5, 1, 2, 3], Stacks.ImportOrder([P(1, 5), P(2, 0), P(3, 0), P(5, 5)]).Select(i => i["imgid"]!.GetValue<int>()));
    }

    [Fact]
    public void ARangePickedFromThePhotoTakesItsBrightnessOrHue()
    {
        var light = LocalAdjustment.RangeSpec.New("luminance").Around(128, 128, 128);
        Assert.Equal((0.35, 0.65), (light.Low, light.High));
        Assert.Equal(240, LocalAdjustment.RangeSpec.New("color").Around(10, 10, 200).Hue);
        Assert.Equal(215, LocalAdjustment.RangeSpec.New("color").Around(90, 90, 90).Hue);
    }

    [Fact]
    public void APickedColorIsNamedAsTheMixerNamesIt()
    {
        Assert.Equal("Blue", MixerColor.Of(20, 80, 220));
        Assert.Equal("Red", MixerColor.Of(200, 20, 30));
        Assert.Null(MixerColor.Of(120, 122, 121));
    }
}
