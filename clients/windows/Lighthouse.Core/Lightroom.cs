using System.Globalization;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using Microsoft.Data.Sqlite;

namespace Lighthouse.Core;

/// <summary>
/// Lightroom develop settings as slider values. Lightroom stores a photo's edits as "crs" settings:
/// attributes in an XMP sidecar (crs:Exposure2012="+0.50") or a Lua-style table in the catalog. Same
/// mapping as clients/linux/lighthouse_gtk/lightroom.py; what has no counterpart is reported by name.
/// </summary>
public static partial class Lightroom
{
    // Lightroom setting -> (slider key, scale)
    public static readonly IReadOnlyDictionary<string, (string Key, double Scale)> Map = new Dictionary<string, (string, double)>
    {
        ["Exposure2012"] = ("exposure.exposure", 1),
        ["Contrast2012"] = ("colorbalancergb.contrast", 1),
        ["Highlights2012"] = ("shadhi.highlights", 1),
        ["Shadows2012"] = ("shadhi.shadows", 1),
        ["Whites2012"] = ("toneequal.whites", 1),
        ["Blacks2012"] = ("exposure.black", 1),
        ["Texture"] = ("contrastntexture.gain_fine", 1),
        ["Clarity2012"] = ("contrastntexture.gain_coarse", 1),
        ["Dehaze"] = ("hazeremoval.strength", 1),
        ["Vibrance"] = ("colorbalancergb.vibrance", 1),
        ["ColorGradeGlobalHue"] = ("colorbalancergb.global_H", 1),
        ["ColorGradeGlobalSat"] = ("colorbalancergb.global_C", 1),
        ["SplitToningShadowHue"] = ("colorbalancergb.shadows_H", 1),
        ["SplitToningShadowSaturation"] = ("colorbalancergb.shadows_C", 1),
        ["ColorGradeShadowLum"] = ("colorbalancergb.shadows_Y", 1),
        ["ColorGradeMidtoneHue"] = ("colorbalancergb.midtones_H", 1),
        ["ColorGradeMidtoneSat"] = ("colorbalancergb.midtones_C", 1),
        ["SplitToningHighlightHue"] = ("colorbalancergb.highlights_H", 1),
        ["SplitToningHighlightSaturation"] = ("colorbalancergb.highlights_C", 1),
        ["Saturation"] = ("colorbalancergb.saturation_global", 1),
        ["Sharpness"] = ("sharpen.amount", 1),
        ["SharpenRadius"] = ("sharpen.radius", 1),
        ["LuminanceSmoothing"] = ("nlmeans.luma", 1),
        ["ColorNoiseReduction"] = ("nlmeans.chroma", 1),
        ["PostCropVignetteAmount"] = ("vignette.brightness", 1),
        ["PostCropVignetteMidpoint"] = ("vignette.scale", 1),
        ["PostCropVignetteFeather"] = ("vignette.falloff_scale", 1),
        ["GrainAmount"] = ("grain.strength", 1),
        ["GrainSize"] = ("grain.scale", 0.3),          // Lightroom 0-100, here 1-30
        ["HueAdjustmentRed"] = ("colorequal.hue_red", 1),
        ["HueAdjustmentOrange"] = ("colorequal.hue_orange", 1),
        ["HueAdjustmentYellow"] = ("colorequal.hue_yellow", 1),
        ["HueAdjustmentGreen"] = ("colorequal.hue_green", 1),
        ["HueAdjustmentAqua"] = ("colorequal.hue_cyan", 1),
        ["HueAdjustmentBlue"] = ("colorequal.hue_blue", 1),
        ["HueAdjustmentPurple"] = ("colorequal.hue_lavender", 1),
        ["HueAdjustmentMagenta"] = ("colorequal.hue_magenta", 1),
        ["SaturationAdjustmentRed"] = ("colorequal.sat_red", 1),
        ["SaturationAdjustmentOrange"] = ("colorequal.sat_orange", 1),
        ["SaturationAdjustmentYellow"] = ("colorequal.sat_yellow", 1),
        ["SaturationAdjustmentGreen"] = ("colorequal.sat_green", 1),
        ["SaturationAdjustmentAqua"] = ("colorequal.sat_cyan", 1),
        ["SaturationAdjustmentBlue"] = ("colorequal.sat_blue", 1),
        ["SaturationAdjustmentPurple"] = ("colorequal.sat_lavender", 1),
        ["SaturationAdjustmentMagenta"] = ("colorequal.sat_magenta", 1),
        ["LuminanceAdjustmentRed"] = ("colorequal.bright_red", 1),
        ["LuminanceAdjustmentOrange"] = ("colorequal.bright_orange", 1),
        ["LuminanceAdjustmentYellow"] = ("colorequal.bright_yellow", 1),
        ["LuminanceAdjustmentGreen"] = ("colorequal.bright_green", 1),
        ["LuminanceAdjustmentAqua"] = ("colorequal.bright_cyan", 1),
        ["LuminanceAdjustmentBlue"] = ("colorequal.bright_blue", 1),
        ["LuminanceAdjustmentPurple"] = ("colorequal.bright_lavender", 1),
        ["LuminanceAdjustmentMagenta"] = ("colorequal.bright_magenta", 1),
    };

    /// <summary>What a setting is when nobody touched it, where that is not zero: not worth reporting as lost.</summary>
    private static readonly Dictionary<string, double> Untouched = new()
    {
        ["ColorGradeBlending"] = 50,
        ["CurveRefineSaturation"] = 100,
        ["DefringeGreenHueHi"] = 60,
        ["DefringeGreenHueLo"] = 40,
        ["DefringePurpleHueHi"] = 70,
        ["DefringePurpleHueLo"] = 30,
        ["GrainSize"] = 25,
        ["GrainFrequency"] = 50,
        ["PerspectiveScale"] = 100,
        ["SharpenDetail"] = 25,
        ["SharpenRadius"] = 1,
        ["Sharpness"] = 40,
        ["UprightCenterNormX"] = 0.5,
        ["UprightCenterNormY"] = 0.5,
        ["UprightFocalLength35mm"] = 35,
        ["ColorNoiseReduction"] = 25,
        ["ColorNoiseReductionDetail"] = 50,
        ["ColorNoiseReductionSmoothness"] = 50,
        ["PostCropVignetteMidpoint"] = 50,
        ["PostCropVignetteFeather"] = 50,
        ["PostCropVignetteStyle"] = 1,
        ["SharpenEdgeMasking"] = 0,
    };

    private static readonly HashSet<string> Bookkeeping =
    [
        "ProcessVersion", "Version", "CameraProfile", "CameraProfileDigest", "HasSettings",
        "AlreadyApplied", "HasCrop", "CropConstrainToWarp", "WhiteBalance", "ToneCurveName2012",
        "LensProfileEnable", "LensManualDistortionAmount", "PerspectiveUpright",
        "UprightVersion", "UprightCenterMode", "AutoLateralCA", "OverrideLookVignette",
        "ConvertToGrayscale", "GrayMixerRed", "GrayMixerOrange", "GrayMixerYellow", "GrayMixerGreen", "GrayMixerAqua", "GrayMixerBlue", "GrayMixerPurple", "GrayMixerMagenta", "Look", "RawFileName", "SidecarForExtension",
        "HDRMaxValue", "HDREditMode", "UprightTransformCount", "EnableDistractionRemoval", "EnhanceDetailsVersion",
    ];

    [GeneratedRegex(@"\bcrs:([A-Za-z0-9]+)\s*=\s*(?:""([^""]*)""|'([^']*)')")]
    private static partial Regex XmpAttribute();

    public static readonly string[] CurveNames = ["ToneCurvePV2012", "ToneCurvePV2012Red", "ToneCurvePV2012Green", "ToneCurvePV2012Blue"];

    /// <summary>crs settings from an XMP sidecar. A tone curve is a list of points in an rdf:Seq element; it comes
    /// back as "x,y;x,y" with Lightroom's 0-255 values.</summary>
    public static Dictionary<string, string> ParseXmp(string text)
    {
        var d = new Dictionary<string, string>();
        // attributes in either kind of quote (single quotes are valid XML), and plain elements, which some tools write
        foreach (Match m in XmpAttribute().Matches(text))
            d[m.Groups[1].Value] = m.Groups[2].Success ? m.Groups[2].Value : m.Groups[3].Value;
        foreach (Match m in Regex.Matches(text, @"<crs:([A-Za-z0-9]+)>\s*([^<>\s][^<>]*?)\s*</crs:\1>"))
            d.TryAdd(m.Groups[1].Value, m.Groups[2].Value);
        foreach (Match m in Regex.Matches(text, @"<crs:(ToneCurvePV2012(?:Red|Green|Blue)?)>\s*<rdf:Seq>(.*?)</rdf:Seq>", RegexOptions.Singleline))
        {
            var pts = Regex.Matches(m.Groups[2].Value, @"<rdf:li>\s*([-\d.]+)\s*,\s*([-\d.]+)\s*</rdf:li>")
                .Select(p => p.Groups[1].Value + "," + p.Groups[2].Value).ToList();
            if (pts.Count > 0) d[m.Groups[1].Value] = string.Join(";", pts);
        }
        return d;
    }

    /// <summary>The stack that lays a preset's values over a photo with this history. Only the modules the preset sets
    /// are written, with their other sliders as they are; the rest of the edit is left alone.</summary>
    public static JsonArray PresetStack(JsonArray history, IReadOnlyDictionary<string, double> values)
    {
        var now = DevelopTable.ValuesFromHistory(history);
        foreach (var (k, v) in values) now[k] = v;
        var ops = values.Keys.Select(k => k.Split('.')[0]).ToHashSet();
        var on = history.Select(e => e!)
            .Where(e => (e["enabled"]?.GetValue<bool>() ?? false) && (e["multi_priority"]?.GetValue<int>() ?? 0) == 0)
            .Select(e => e["operation"]!.GetValue<string>()).ToHashSet();
        return new JsonArray(DevelopTable.StackFor(now, on)
            .Where(e => ops.Contains(e!["operation"]!.GetValue<string>())).Select(e => e!.DeepClone()).ToArray());
    }

    /// <summary>Nodes in 0..1 from a "x,y;x,y" string (Lightroom's 0-255), or null when it is not a usable curve.</summary>
    public static List<(double X, double Y)>? ParseCurve(string? raw)
    {
        if (string.IsNullOrEmpty(raw)) return null;
        var pts = new List<(double X, double Y)>();
        foreach (var pair in raw.Split(';'))
        {
            var xy = pair.Split(',');
            if (xy.Length != 2 || Number(xy[0]) is not { } x || Number(xy[1]) is not { } y) return null;
            pts.Add((Math.Clamp(x / 255, 0, 1), Math.Clamp(y / 255, 0, 1)));
        }
        if (pts.Count < 2 || pts.Count > 20) return null;
        for (var i = 1; i < pts.Count; i++) if (pts[i].X <= pts[i - 1].X) return null;
        return pts;
    }

    /// <summary>The tone curves in a Lightroom edit that do something, by channel (0 combined, 1-3 red, green, blue).</summary>
    public static Dictionary<int, List<(double X, double Y)>> ToCurves(IReadOnlyDictionary<string, string> crs)
    {
        var o = new Dictionary<int, List<(double X, double Y)>>();
        for (var i = 0; i < CurveNames.Length; i++)
            if (crs.TryGetValue(CurveNames[i], out var raw) && ParseCurve(raw) is { } nodes
                && !(nodes.Count == 2 && nodes.All(p => Math.Abs(p.X - p.Y) < 1e-6)))
                o[i] = nodes;
        return o;
    }

    /// <summary>Stack entries for the tone curves in a Lightroom edit (none for a flat curve).</summary>
    public static List<JsonNode> CurveStack(IReadOnlyDictionary<string, string> crs)
    {
        var cs = ToCurves(crs);
        var all = Enumerable.Range(0, 4).Select(i => new ToneCurve()).ToArray();
        foreach (var (i, nodes) in cs) all[i].SetNodes(nodes);
        var list = new List<JsonNode>();
        if (all[0].Entry() is { } linked) list.Add(linked);
        if (ToneCurve.ChannelsEntry(all[1..], false) is { } chans) list.Add(chans);
        return list;
    }

    /// <summary>The name and crs settings of a Lightroom preset: an .xmp preset (crs attributes, as in a sidecar)
    /// or an .lrtemplate (a Lua table with the settings under value.settings).</summary>
    public static (string Name, Dictionary<string, string> Crs) ParsePreset(string text, string filename = "")
    {
        if (filename.EndsWith(".lrtemplate", StringComparison.OrdinalIgnoreCase) || Regex.IsMatch(text, @"^\s*s\s*=\s*\{"))
        {
            var title = Regex.Match(text, "\\btitle\\s*=\\s*\"((?:[^\"\\\\]|\\\\.)*)\"");
            var name = title.Success ? title.Groups[1].Value : "";
            var at = text.IndexOf("settings", StringComparison.Ordinal);
            var open = at >= 0 ? text.IndexOf('{', at) : -1;
            if (open < 0) return (name, []);
            int depth = 0, end = text.Length;
            for (var i = open; i < text.Length; i++)
            {
                if (text[i] == '{') depth++;
                else if (text[i] == '}' && --depth == 0) { end = i + 1; break; }
            }
            return (name, ParseLua(text[open..end]));
        }
        var m = Regex.Match(text, "crs:Name=\"([^\"]*)\"");
        if (!m.Success) m = Regex.Match(text, @"<crs:Name>\s*<rdf:Alt>\s*<rdf:li[^>]*>([^<]*)</rdf:li>");
        return (m.Success ? m.Groups[1].Value : "", ParseXmp(text));
    }

    private static readonly Regex LuaToken = new(
        """\G(?:[\s,]*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*|[\s,]*([{}])|[\s,]*"((?:[^"\\]|\\.)*)"|[\s,]*([^,{}\s]+))""",
        RegexOptions.Compiled);

    /// <summary>Top-level settings from the catalog's Lua-style table. Nested tables (curves, masks) are reported as "{}".</summary>
    public static Dictionary<string, string> ParseLua(string text)
    {
        var output = new Dictionary<string, string>();
        var start = text.IndexOf('{');
        if (start < 0) return output;
        var pos = start + 1;
        var depth = 0;
        string? name = null;
        while (pos < text.Length)
        {
            var m = LuaToken.Match(text, pos);
            if (!m.Success || m.Length == 0) break;
            pos = m.Index + m.Length;
            var key = m.Groups[1].Success ? m.Groups[1].Value : null;
            var brace = m.Groups[2].Success ? m.Groups[2].Value : null;
            var str = m.Groups[3].Success ? m.Groups[3].Value : null;
            var atom = m.Groups[4].Success ? m.Groups[4].Value : null;
            if (key is not null && depth == 0) name = key;
            else if (brace == "{")
            {
                if (depth == 0 && name is not null)
                {
                    var next = pos;
                    while (next < text.Length && char.IsWhiteSpace(text[next])) next++;
                    output[name] = next < text.Length && text[next] == '}' ? "" : "{}";   // an empty table says nothing
                    name = null;
                }
                depth++;
            }
            else if (brace == "}") { depth--; if (depth < 0) break; }
            else if (depth == 0 && name is not null && (str is not null || atom is not null))
            {
                output[name] = str ?? atom!;
                name = null;
            }
        }
        // a tone curve is a flat list of numbers: x, y, x, y, ...
        foreach (Match m in Regex.Matches(text, @"\b(ToneCurvePV2012(?:Red|Green|Blue)?)\s*=\s*\{([^{}]*)\}"))
        {
            var nums = Regex.Matches(m.Groups[2].Value, @"-?\d+(?:\.\d+)?").Select(n => n.Value).ToList();
            if (nums.Count >= 4 && nums.Count % 2 == 0)
                output[m.Groups[1].Value] = string.Join(";", Enumerable.Range(0, nums.Count / 2).Select(i => nums[2 * i] + "," + nums[2 * i + 1]));
        }
        return output;
    }

    private static double? Number(string s) =>
        double.TryParse(s.Replace("+", ""), NumberStyles.Float, CultureInfo.InvariantCulture, out var n) ? n : null;

    private static readonly Dictionary<string, string> CropKeys = new()
    {
        ["CropLeft"] = "crop.cx", ["CropTop"] = "crop.cy", ["CropRight"] = "crop.cw", ["CropBottom"] = "crop.ch",
    };

    /// <summary>
    /// Slider values (only those that differ from neutral) and the settings with no slider here.
    /// Values are clamped to each slider's range.
    /// </summary>
    static readonly string[] GrayMixer = new[] { "Red", "Orange", "Yellow", "Green", "Aqua", "Blue", "Purple", "Magenta" }.Select(c => "GrayMixer" + c).ToArray();

    public static (Dictionary<string, double> Values, List<string> Unmapped) ToValues(IReadOnlyDictionary<string, string> crs, bool keepNeutral = false)
    {
        var table = DevelopTable.All.ToDictionary(p => p.Key);
        var values = new Dictionary<string, double>();
        var unmapped = new SortedSet<string>(StringComparer.Ordinal);
        if (crs.TryGetValue("HasCrop", out var has) && has.Equals("true", StringComparison.OrdinalIgnoreCase))
        {
            // Lightroom's crop edges are fractions of the frame; the crop sliders are percentages
            foreach (var (name, key) in CropKeys)
                if (crs.TryGetValue(name, out var rawEdge) && Number(rawEdge) is { } edge && table.TryGetValue(key, out var cs))
                {
                    var v = Math.Max(cs.Lo, Math.Min(cs.Hi, edge * 100));
                    if (v != cs.Neutral) values[key] = v;
                }
            if (crs.TryGetValue("CropAngle", out var angle) && Number(angle) is { } a && a != 0) unmapped.Add("CropAngle");
        }
        foreach (var (name, raw) in crs)
        {
            if (Array.IndexOf(CurveNames, name) >= 0 && ParseCurve(raw) is not null) continue;   // carried over by ToCurves
            if (Bookkeeping.Contains(name) || name.StartsWith("Camera") || name.StartsWith("Lens")
                || name.StartsWith("Crop") || name.StartsWith("Orientation")) continue;
            var n = Number(raw);
            if (name == "Temperature")
            {
                if (n is { } kelvin && kelvin >= 2000) values[DevelopTable.AbsTemperature] = Math.Max(2000, Math.Min(11000, kelvin));   // absolute Kelvin, on a raw photo
                else if (n is not null) unmapped.Add(name);                                                                           // a relative value on a non-raw photo
                continue;
            }
            if (name == "Tint" && n is { } tint && crs.TryGetValue("Temperature", out var temperature) && Number(temperature) >= 2000)
            {
                values["channelmixerrgb.rel_tint"] = Math.Max(-150, Math.Min(150, tint));   // goes with the absolute Kelvin
                continue;
            }
            if (Map.TryGetValue(name, out var target) && n is { } num)
            {
                if (!table.TryGetValue(target.Key, out var slider)) { unmapped.Add(name); continue; }
                var v = Math.Max(slider.Lo, Math.Min(slider.Hi, num * target.Scale));
                if (v != slider.Neutral || keepNeutral) values[target.Key] = v;   // a preset sets a slider back with it
            }
            else if (raw is "false" || (n is { } nn && nn == (Untouched.TryGetValue(name, out var d) ? d : 0))) { }   // an off switch or an untouched setting
            else if (raw is not ("0" or "0.0" or "+0" or "")) unmapped.Add(name);
        }
        if (crs.TryGetValue("ConvertToGrayscale", out var gray) && gray.Equals("true", StringComparison.OrdinalIgnoreCase))
        {
            // a black and white photo: no color left. The channel mixer behind Lightroom's B&W look has no counterpart
            foreach (var key in new[] { "colorbalancergb.saturation_global", "colorbalancergb.chroma_global" })
                if (table.TryGetValue(key, out var slider)) values[key] = slider.Lo;
            if (GrayMixer.Any(n => crs.TryGetValue(n, out var g) && Number(g) is { } x && x != 0)) unmapped.Add("GrayMixer");
        }
        return (values, unmapped.ToList());
    }

    /// <summary>One photo's settings. <c>Copy</c> is null for the photo itself, and a virtual copy's name for a virtual copy.</summary>
    public sealed record Entry(string Path, Dictionary<string, string> Crs, string? Copy = null);

    /// <summary>Where a catalog entry carries the raw settings text (for the masks) and the picture's aspect, beside the plain settings.</summary>
    internal const string LocalKey = "_local", AspectKey = "_aspect";

    private const string CatalogQuery = """
        SELECT rf.absolutePath, fo.pathFromRoot, f.baseName, f.extension, d.text, {0}, {1}
        FROM Adobe_imageDevelopSettings d
        JOIN Adobe_images i ON i.id_local = d.image
        JOIN AgLibraryFile f ON f.id_local = i.rootFile
        JOIN AgLibraryFolder fo ON fo.id_local = f.folder
        JOIN AgLibraryRootFolder rf ON rf.id_local = fo.rootFolder
        """;

    /// <summary>Each Lightroom sidecar in a folder, with the photo it belongs to.</summary>
    public static IEnumerable<Entry> FromFolder(string folder)
    {
        var files = Directory.GetFiles(folder).OrderBy(f => f, StringComparer.Ordinal).ToList();
        foreach (var xmp in files.Where(f => f.EndsWith(".xmp", StringComparison.OrdinalIgnoreCase)))
        {
            var stem = Path.GetFileNameWithoutExtension(xmp);
            if (Path.GetExtension(stem).Length > 0) continue;      // name.jpg.xmp is Lighthouse's own sidecar
            var crs = ParseXmp(File.ReadAllText(xmp));
            if (crs.Count == 0) continue;
            var photo = files.FirstOrDefault(f => Path.GetFileNameWithoutExtension(f) == stem
                                                  && !f.EndsWith(".xmp", StringComparison.OrdinalIgnoreCase));
            if (photo is not null) yield return new Entry(photo, crs);
        }
    }

    /// <summary>Each photo's settings from a Lightroom catalog; pathMap rewrites a moved folder prefix.</summary>
    public static IEnumerable<Entry> FromCatalog(
        string catalog, (string Old, string New)? pathMap = null)
    {
        using var db = new SqliteConnection(new SqliteConnectionStringBuilder { DataSource = catalog, Mode = SqliteOpenMode.ReadOnly }.ToString());
        db.Open();
        var cols = new HashSet<string>();
        using (var info = db.CreateCommand())
        {
            info.CommandText = "PRAGMA table_info(Adobe_images)";
            using var r = info.ExecuteReader();
            while (r.Read()) cols.Add(r.GetString(1));
        }
        var copyColumn = cols.IsSupersetOf(["masterImage", "copyName"])
            ? "CASE WHEN i.masterImage IS NOT NULL AND i.masterImage != i.id_local THEN COALESCE(i.copyName, '') END" : "NULL";
        using var cmd = db.CreateCommand();
        cmd.CommandText = string.Format(CatalogQuery, copyColumn,
            cols.IsSupersetOf(["fileWidth", "fileHeight"]) ? "i.fileWidth, i.fileHeight" : "NULL, NULL");
        using var rows = cmd.ExecuteReader();
        var all = new List<Entry>();
        while (rows.Read())
        {
            var folder = (rows.IsDBNull(0) ? "" : rows.GetString(0)) + (rows.IsDBNull(1) ? "" : rows.GetString(1));
            if (pathMap is { } map && folder.StartsWith(map.Old, StringComparison.Ordinal)) folder = map.New + folder[map.Old.Length..];
            var text = rows.IsDBNull(4) ? "" : rows.GetString(4);
            var crs = ParseLua(text);
            if (text.Contains("MaskGroupBasedCorrections", StringComparison.Ordinal))
            {
                double w = rows.IsDBNull(6) ? 0 : rows.GetDouble(6), h = rows.IsDBNull(7) ? 0 : rows.GetDouble(7);
                crs[LocalKey] = text;
                crs[AspectKey] = (w > 0 && h > 0 ? w / h : 1.5).ToString(System.Globalization.CultureInfo.InvariantCulture);
            }
            all.Add(new Entry(Path.Combine(folder, $"{rows.GetString(2)}.{rows.GetString(3)}"), crs, rows.IsDBNull(5) ? null : rows.GetString(5)));
        }
        return all;
    }

    /// <summary>Apply each (path, settings) to its library photo. Returns a count by outcome.</summary>
    /// What the engine puts in a history by itself the first time it opens a picture (a thumbnail is enough).
    private static readonly HashSet<string> AutoApplied = new()
    {
        "colorin", "colorout", "gamma", "flip", "rawprepare", "demosaic", "highlights",
        "temperature", "channelmixerrgb", "filmicrgb", "sigmoid",
    };

    /// True when the history holds a step beyond the modules the engine applies on its own.
    public static bool IsEdited(JsonNode? history) =>
        history is JsonArray a && a.Any(h => !AutoApplied.Contains(h?["operation"]?.GetValue<string>() ?? ""));

    public static async Task<Dictionary<string, int>> ApplyAsync(
        EngineClient engine, IEnumerable<Entry> source,
        bool dryRun = false, bool force = false, Action<string>? log = null)
    {
        var listed = (await engine.CallAsync("list_images")).Json as JsonArray ?? [];
        var ids = new Dictionary<string, int>();
        var hasCopies = new HashSet<string>();
        foreach (var i in listed)
        {
            var key = Path.GetFullPath(i!["path"]!.GetValue<string>());
            if ((i["version"]?.GetValue<int>() ?? 0) > 0) hasCopies.Add(key); else ids[key] = i["imgid"]!.GetValue<int>();
        }
        var done = new Dictionary<string, int> { ["applied"] = 0, ["skipped"] = 0, ["not in library"] = 0, ["nothing to apply"] = 0, ["virtual copies"] = 0 };
        foreach (var (path, crs, copy) in source)
        {
            if (!ids.TryGetValue(Path.GetFullPath(path), out var imgid))
            {
                done["not in library"]++; log?.Invoke("not in library: " + path); continue;
            }
            var plain = new Dictionary<string, string>(crs);
            plain.Remove("MaskGroupBasedCorrections");
            var locals = new List<LocalAdjustment>();
            var unread = new List<string>();
            if (plain.Remove(LocalKey, out var lua))
            {
                var aspect = plain.Remove(AspectKey, out var a) && double.TryParse(a, System.Globalization.NumberStyles.Float,
                    System.Globalization.CultureInfo.InvariantCulture, out var ar) ? ar : 1.5;
                (locals, unread) = LightroomLocal.Adjustments(lua, aspect);
            }
            var (values, unmapped) = ToValues(plain);
            unmapped.AddRange(unread.Select(u => "local mask " + u));
            var file = Path.GetFileName(path);
            if (unmapped.Count > 0) log?.Invoke($"{file}: no equivalent for {string.Join(", ", unmapped)}");
            var curves = CurveStack(plain);
            if (values.Count == 0 && curves.Count == 0 && locals.Count == 0) { done["nothing to apply"]++; continue; }
            if (copy is not null)
            {
                if (hasCopies.Contains(Path.GetFullPath(path))) { done["skipped"]++; log?.Invoke("already has virtual copies, left alone: " + file); continue; }
                if (dryRun) { done["virtual copies"]++; continue; }
                var made = await engine.CallAsync("duplicate_image", new() { ["imgid"] = imgid });
                if (made.IsError || made.Json?["imgid"] is not { } newId) { log?.Invoke($"could not make a virtual copy of {file}"); continue; }
                imgid = newId.GetValue<int>();
                done["virtual copies"]++;
            }
            if (!force && copy is null && IsEdited((await engine.CallAsync("get_history", new() { ["imgid"] = imgid })).Json))
            {
                done["skipped"]++; log?.Invoke("already edited, left alone: " + file); continue;
            }
            if (!dryRun)
            {
                var all = DevelopTable.NeutralValues();
                foreach (var (k, v) in values) all[k] = v;
                var res = await engine.CallAsync("render", new()
                {
                    ["input"] = new JsonObject { ["imgid"] = imgid }, ["width"] = 64, ["height"] = 64,
                    ["stack"] = WithLocals(WithCurves(curves, DevelopTable.StackFor(all)), locals),
                });
                if (res.IsError) { log?.Invoke($"could not apply to {file}: {res.Text}"); continue; }
            }
            done["applied"]++;
        }
        return done;
    }

    private static JsonArray WithLocals(JsonArray stack, List<LocalAdjustment> locals)
    {
        foreach (var e in LocalAdjustment.Stack(locals)) stack.Add(e);
        return stack;
    }

    private static JsonArray WithCurves(List<JsonNode> curves, JsonArray stack)
    {
        var all = new JsonArray();
        foreach (var c in curves) all.Add(c.DeepClone());
        foreach (var e in stack) all.Add(e!.DeepClone());
        return all;
    }

    public const string CollectionTag = "Lightroom|Collections|";

    /// <summary>The catalog's collections as collection path to photo paths, and the names of its smart collections
    /// (saved searches Lightroom evaluates itself, so they cannot be copied). A collection in a set is "Set|Collection".</summary>
    public static (Dictionary<string, List<string>> Collections, List<string> Smart) Collections(
        string catalog, (string Old, string New)? pathMap = null)
    {
        using var db = new SqliteConnection(new SqliteConnectionStringBuilder { DataSource = catalog, Mode = SqliteOpenMode.ReadOnly }.ToString());
        db.Open();
        var info = new Dictionary<long, (string Name, string Kind, long? Parent)>();
        try
        {
            using var cmd = db.CreateCommand();
            cmd.CommandText = "SELECT id_local, name, creationId, parent FROM AgLibraryCollection";
            using var r = cmd.ExecuteReader();
            while (r.Read())
                info[r.GetInt64(0)] = (r.IsDBNull(1) ? "" : r.GetString(1), r.IsDBNull(2) ? "" : r.GetString(2), r.IsDBNull(3) ? null : r.GetInt64(3));
        }
        catch (SqliteException) { return ([], []); }      // a catalog without collections
        string PathOf(long id)
        {
            var names = new List<string>();
            var seen = new HashSet<long>();
            for (long? cur = id; cur is { } c && info.TryGetValue(c, out var rec) && seen.Add(c); cur = rec.Parent)
                names.Add(rec.Name.Replace("|", "/"));
            names.Reverse();
            return string.Join("|", names);
        }
        var result = new Dictionary<string, List<string>>();
        using (var cmd = db.CreateCommand())
        {
            cmd.CommandText = """
                SELECT ci.collection, rf.absolutePath, fo.pathFromRoot, f.baseName, f.extension FROM AgLibraryCollectionImage ci
                JOIN Adobe_images i ON i.id_local = ci.image JOIN AgLibraryFile f ON f.id_local = i.rootFile
                JOIN AgLibraryFolder fo ON fo.id_local = f.folder JOIN AgLibraryRootFolder rf ON rf.id_local = fo.rootFolder
                """;
            using var r = cmd.ExecuteReader();
            while (r.Read())
            {
                var id = r.GetInt64(0);
                if (!info.TryGetValue(id, out var rec) || rec.Kind != "com.adobe.ag.library.collection") continue;
                var folder = (r.IsDBNull(1) ? "" : r.GetString(1)) + (r.IsDBNull(2) ? "" : r.GetString(2));
                if (pathMap is { } m && folder.StartsWith(m.Old, StringComparison.Ordinal)) folder = m.New + folder[m.Old.Length..];
                var key = PathOf(id);
                if (!result.TryGetValue(key, out var list)) result[key] = list = [];
                list.Add(folder + r.GetString(3) + "." + r.GetString(4));
            }
        }
        // smart collections whose rules are understood are evaluated now and kept as ordinary collections
        var contents = new Dictionary<long, string>();
        var images = new List<SmartRules.Image>();
        try
        {
            using (var cmd = db.CreateCommand())
            {
                cmd.CommandText = "SELECT collection, content FROM AgLibraryCollectionContent";
                using var r = cmd.ExecuteReader();
                while (r.Read()) contents[r.GetInt64(0)] = r.IsDBNull(1) ? "" : r.GetString(1);
            }
            using (var cmd = db.CreateCommand())
            {
                cmd.CommandText = """
                    SELECT i.id_local, i.rating, i.colorLabels, i.pick, i.captureTime, i.touchTime, i.fileFormat,
                           (SELECT COUNT(*) FROM AgLibraryKeywordImage k WHERE k.image = i.id_local),
                           rf.absolutePath, fo.pathFromRoot, f.baseName, f.extension
                    FROM Adobe_images i JOIN AgLibraryFile f ON f.id_local = i.rootFile
                    JOIN AgLibraryFolder fo ON fo.id_local = f.folder JOIN AgLibraryRootFolder rf ON rf.id_local = fo.rootFolder
                    """;
                using var r = cmd.ExecuteReader();
                string S(int i) => r.IsDBNull(i) ? "" : r.GetString(i);
                while (r.Read())
                {
                    var folder = S(8) + S(9);
                    if (pathMap is { } m && folder.StartsWith(m.Old, StringComparison.Ordinal)) folder = m.New + folder[m.Old.Length..];
                    images.Add(new SmartRules.Image(r.GetInt64(0), r.IsDBNull(1) ? 0 : r.GetDouble(1), S(2),
                        r.IsDBNull(3) ? 0 : r.GetDouble(3), SmartRules.Seconds(S(4)),
                        r.IsDBNull(5) ? null : r.GetDouble(5) + SmartRules.LightroomEpoch, S(6), r.GetInt32(7),
                        folder + S(10) + "." + S(11)));
                }
            }
        }
        catch (SqliteException) { images.Clear(); }
        var smart = new List<string>();
        var now = DateTimeOffset.UtcNow.ToUnixTimeSeconds();
        foreach (var (id, rec) in info.Where(kv => kv.Value.Kind.Contains("smart_collection")).OrderBy(kv => kv.Value.Name, StringComparer.Ordinal))
        {
            var ids = SmartRules.Members(contents.GetValueOrDefault(id, ""), images, now);
            if (ids is null) { smart.Add(rec.Name); continue; }
            var byId = images.GroupBy(i => i.Id).ToDictionary(g => g.Key, g => g.First().Path);
            result[PathOf(id)] = ids.Select(i => byId[i]).ToList();
        }
        smart.Sort(StringComparer.Ordinal);
        return (result, smart);
    }

    /// <summary>Tag each collection's photos "Lightroom|Collections|path". Returns collections and photos tagged.</summary>
    public static async Task<(int Collections, int Photos)> ApplyCollectionsAsync(
        EngineClient engine, Dictionary<string, List<string>> collections, Action<string>? log = null)
    {
        var listed = (await engine.CallAsync("list_images")).Json as JsonArray ?? [];
        var ids = new Dictionary<string, int>();
        foreach (var i in listed)
            if ((i!["version"]?.GetValue<int>() ?? 0) == 0) ids[Path.GetFullPath(i["path"]!.GetValue<string>())] = i["imgid"]!.GetValue<int>();
        int done = 0, tagged = 0;
        foreach (var (name, paths) in collections.OrderBy(kv => kv.Key, StringComparer.Ordinal))
        {
            var found = paths.Select(p => ids.TryGetValue(Path.GetFullPath(p), out var id) ? id : -1).Where(id => id > 0).Distinct().Order().ToList();
            if (found.Count == 0) { log?.Invoke($"collection {name}: none of its photos are in the library"); continue; }
            var res = await engine.CallAsync("tag_images", new JsonObject
            {
                ["imgids"] = new JsonArray(found.Select(x => (JsonNode)JsonValue.Create(x)!).ToArray()),
                ["tags"] = new JsonArray(JsonValue.Create(CollectionTag + name)),
            });
            if (res.IsError) { log?.Invoke($"could not tag {name}"); continue; }
            done++; tagged += found.Count;
        }
        return (done, tagged);
    }
}

/// <summary>Lightroom's smart collections are saved searches. The ones with simple rules are evaluated when a catalog
/// is imported; anything else is left out and named in the import summary.</summary>
public static class SmartRules
{
    public record Image(long Id, double Rating, string Label, double Pick, double? Capture, double? Touch,
                        string Format, int Keywords, string Path);

    public const double LightroomEpoch = 978307200.0;     // 2001-01-01 in Unix time; touchTime counts seconds from it
    static readonly string[] Labels = ["", "Red", "Yellow", "Green", "Blue", "Purple"];
    static readonly HashSet<string> Video = ["MOV", "MP4", "M4V", "AVI", "MTS", "MPG", "MPEG", "3GP", "VIDEO"];
    static readonly Dictionary<string, double> UnitDays = new() { ["days"] = 1, ["weeks"] = 7, ["months"] = 30.44, ["years"] = 365.25 };

    /// <summary>A catalog's local ISO capture time as Unix seconds.</summary>
    public static double? Seconds(string text) =>
        DateTime.TryParse(text, CultureInfo.InvariantCulture, DateTimeStyles.AssumeLocal, out var d)
            ? new DateTimeOffset(d).ToUnixTimeSeconds() : null;

    /// <summary>The rules and how they combine from a smart collection's Lua table, or null when it holds anything but a flat list.</summary>
    public static (List<Dictionary<string, string>> Rules, string Combine)? Parse(string text)
    {
        var eq = text.IndexOf('=');
        var body = eq >= 0 ? text[(eq + 1)..] : text;
        var rules = new List<Dictionary<string, string>>();
        foreach (Match block in Regex.Matches(body, @"\{([^{}]*)\}"))
        {
            var rule = new Dictionary<string, string>();
            foreach (Match f in Regex.Matches(block.Groups[1].Value, "(\\w+)\\s*=\\s*(\"[^\"]*\"|[-\\d.]+)"))
            {
                var v = f.Groups[2].Value;
                rule[f.Groups[1].Value] = v.StartsWith('"') ? v[1..^1] : v;
            }
            if (rule.ContainsKey("criteria")) rules.Add(rule);
        }
        if (body.Count(c => c == '{') > 1 + rules.Count) return null;      // a group inside a group
        var m = Regex.Match(body, "combine\\s*=\\s*\"(\\w+)\"");
        return (rules, m.Success ? m.Groups[1].Value : "intersect");
    }

    static bool? Compare(double have, string op, double want) => op switch
    {
        "==" => have == want, "!=" => have != want, ">" => have > want, ">=" => have >= want,
        "<" => have < want, "<=" => have <= want, _ => null,
    };

    /// <summary>True or false for one rule on one photo, or null when the rule is not understood.</summary>
    static bool? Matches(Dictionary<string, string> rule, Image img, double now)
    {
        var op = rule.GetValueOrDefault("operation", "");
        double? value = double.TryParse(rule.GetValueOrDefault("value"), NumberStyles.Float, CultureInfo.InvariantCulture, out var n) ? n : null;
        switch (rule.GetValueOrDefault("criteria", ""))
        {
            case "rating": return value is { } r ? Compare(img.Rating, op, r) : null;
            case "pick": return value is { } p ? Compare(img.Pick, op, p) : null;
            case "labelColor":
                if (value is not { } l || (op != "==" && op != "!=")) return null;
                var name = l >= 1 && l < Labels.Length ? Labels[(int)l] : "";
                return op == "==" ? img.Label == name : img.Label != name;
            case "keywords":
                return op switch { "empty" => img.Keywords == 0, "notEmpty" => img.Keywords > 0, _ => null };
            case "fileFormat":
                if (!rule.TryGetValue("value", out var v) || (op != "==" && op != "!=")) return null;
                var fmt = img.Format.ToUpperInvariant();
                var same = v.Equals("VIDEO", StringComparison.OrdinalIgnoreCase) ? Video.Contains(fmt) : fmt == v.ToUpperInvariant();
                return op == "==" ? same : !same;
            case "captureTime":
            case "touchTime":
                if (op != "inLast" || value is not { } amount || !UnitDays.TryGetValue(rule.GetValueOrDefault("value_units", ""), out var days)) return null;
                var at = rule["criteria"] == "captureTime" ? img.Capture : img.Touch;
                return at is { } w && now - days * 86400 * amount <= w && w <= now;
            default: return null;
        }
    }

    /// <summary>The ids of the photos a smart collection holds, or null when its rules are beyond this evaluator.</summary>
    public static List<long>? Members(string text, IEnumerable<Image> images, double now)
    {
        if (Parse(text) is not { } parsed || parsed.Rules.Count == 0) return null;
        var found = new List<long>();
        foreach (var img in images)
        {
            var verdicts = new List<bool>();
            foreach (var rule in parsed.Rules)
            {
                if (Matches(rule, img, now) is not { } verdict) return null;
                verdicts.Add(verdict);
            }
            if (parsed.Combine == "union" ? verdicts.Contains(true) : !verdicts.Contains(false)) found.Add(img.Id);
        }
        return found;
    }
}
