using System.Text.Json.Nodes;

namespace Lighthouse.Core;

/// <summary>
/// A local adjustment: a few sliders applied through a gradient or an ellipse, over part of the picture. Each is its
/// own instance (multi_priority 1, 2, ...) of the modules its sliders belong to, all sharing one mask. The same model
/// as clients/linux/lighthouse_gtk/local.py; coordinates are fractions of the image.
/// </summary>
public sealed class LocalAdjustment
{
    /// <summary>A range of brightness or color: a mask by itself, or a limit on a drawn one (Subtract keeps it out instead).</summary>
    public sealed record RangeSpec(string Type, double Low = 0.5, double High = 1, double Hue = 215, double Width = 60,
                                   double Feather = 0.1, bool Subtract = false)
    {
        public static RangeSpec New(string type) => type == "color" ? new("color", Feather: 0.05) : new("luminance");
        public JsonObject Json()
        {
            var o = new JsonObject { ["type"] = Type, ["feather"] = Feather };
            if (Type == "color") { o["hue"] = Hue; o["width"] = Width; }
            else o["range"] = new JsonArray(Low, High);
            return o;
        }
        /// <summary>The range around one color picked on the photo: its brightness, or its hue.</summary>
        public RangeSpec Around(byte r, byte g, byte b)
        {
            if (Type != "color")
            {
                var y = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;
                return this with { Low = Math.Round(Math.Max(y - 0.15, 0), 2), High = Math.Round(Math.Min(y + 0.15, 1), 2) };
            }
            double max = Math.Max(r, Math.Max(g, b)), span = max - Math.Min(r, Math.Min(g, b));
            if (span == 0) return this;      // gray has no hue to pick
            var sector = max == r ? (g - b) / span : max == g ? 2 + (b - r) / span : 4 + (r - g) / span;
            return this with { Hue = Math.Round((sector * 60 + 360) % 360) };
        }
        public static RangeSpec? From(JsonNode? s)
        {
            var type = s?["type"]?.GetValue<string>();
            if (type is not ("luminance" or "color")) return null;
            var r = New(type) with { Feather = s!["feather"]?.GetValue<double>() ?? 0.1, Subtract = s["op"]?.GetValue<string>() == "subtract" };
            if (type == "color") return r with { Hue = s["hue"]?.GetValue<double>() ?? r.Hue, Width = s["width"]?.GetValue<double>() ?? r.Width };
            return s["range"] is JsonArray { Count: 2 } a ? r with { Low = a[0]!.GetValue<double>(), High = a[1]!.GetValue<double>() } : r;
        }
    }
    /// <summary>Set when the whole mask is a range; null for a drawn or selected one.</summary>
    public RangeSpec? Range { get; set; }
    /// <summary>A range that limits a drawn or selected mask.</summary>
    public RangeSpec? Limit { get; set; }

    public const int MaxCount = 6;

    /// <summary>Red or pet eye: a round mask over the pupil clicked at (x, y), limited to the color there so the skin or fur
    /// around it is left alone, darkening and graying it. A white glow has no color to limit it to. Null when all are used.</summary>
    public static LocalAdjustment? Eye(List<LocalAdjustment> existing, double x, double y, double radius, byte r, byte g, byte b)
    {
        if (New(true, existing) is not { } a) return null;
        a.X = x; a.Y = y; a.RadiusX = a.RadiusY = radius; a.Rotation = 90; a.Softness = radius * 0.3;
        if (Math.Max(r, Math.Max(g, b)) - Math.Min(r, Math.Min(g, b)) > 38)
            a.Limit = (RangeSpec.New("color") with { Width = 32, Feather = 0.01 }).Around(r, g, b);
        a.Values["colorbalancergb.saturation_global"] = -100;
        a.Values["exposure.exposure"] = -1.5;
        return a;
    }
    public static readonly string[] Keys =
    {
        "channelmixerrgb.rel_temperature", "channelmixerrgb.rel_tint", "exposure.exposure", "colorbalancergb.contrast", "shadhi.highlights", "shadhi.shadows",
        "colorbalancergb.saturation_global", "contrastntexture.gain_coarse", "contrastntexture.gain_fine",
        "hazeremoval.strength", "soften.amount", "sharpen.amount", "nlmeans.luma", "nlmeans.chroma",
        "toneequal.whites", "exposure.black", "colorbalancergb.vibrance",
    };
    /// <summary>The masking panel has one row for saturation and vibrance as well as the two of the main panel.</summary>
    public static readonly Dictionary<string, (string Partner, double Share)> CombinedRows =
        new(DevelopTable.Combined) { ["colorbalancergb.saturation_global"] = ("colorbalancergb.vibrance", 0.5) };
    public static HashSet<string> Partners => CombinedRows.Values.Select(c => c.Partner).ToHashSet();

    /// <summary>A slider of the masking panel moved: its partner goes with it.</summary>
    public void Set(string key, double value)
    {
        var old = Value(key);
        if (old == value) return;
        if (DevelopTable.Follow(key, old, value, Values, CombinedRows) is { } found) Values[found.Key] = found.Value;
        Values[key] = value;
    }
    public static readonly Dictionary<string, string> Labels = new()
    {
        ["exposure.exposure"] = "Exposure", ["colorbalancergb.contrast"] = "Contrast", ["shadhi.highlights"] = "Highlights / Whites",
        ["shadhi.shadows"] = "Shadows / Blacks", ["colorbalancergb.saturation_global"] = "Saturation / Vibrance",
        ["contrastntexture.gain_coarse"] = "Clarity", ["contrastntexture.gain_fine"] = "Texture",
        ["channelmixerrgb.rel_temperature"] = "Temp", ["channelmixerrgb.rel_tint"] = "Tint", ["hazeremoval.strength"] = "Dehaze", ["soften.amount"] = "Glow",
        ["sharpen.amount"] = "Sharpness", ["nlmeans.luma"] = "Noise reduction", ["nlmeans.chroma"] = "Color noise reduction",
    };

    public static DevParam[] Sliders => Keys.Select(k => DevelopTable.All.First(p => p.Key == k)).ToArray();
    private static string[] Ops => Sliders.Select(p => p.Op).Distinct().ToArray();

    public int K { get; }
    public bool Ellipse { get; set; }
    /// <summary>A brush: the stroke the user painted, as fractions of the image, with the brush radius as a fraction of the width.</summary>
    public bool Brush { get; set; }
    public List<(double X, double Y)> Points { get; } = [];
    /// <summary>A subject outlined by the AI: closed Bezier nodes [x, y, c1x, c1y, c2x, c2y], fractions of the image.</summary>
    public bool Path { get; set; }
    public List<double[]> Nodes { get; } = [];
    public double PathBorder { get; set; } = 0.003;
    /// <summary>A precise selection: the matte the engine keeps, by name.</summary>
    public bool Raster { get; set; }
    public string Matte { get; set; } = "";
    public double BrushSize { get; set; } = 0.05;
    public double Hardness { get; set; } = 0.5;
    public double Flow { get; set; } = 1.0;
    /// <summary>The brush each stroke was painted with: a stroke keeps its size and hardness when the brush is resized afterwards,
    /// and may take away from the mask instead of adding to it.</summary>
    public sealed record BrushStroke(double Size, double Hardness, bool Subtract);
    /// <summary>`Breaks` holds the index in `Points` where each stroke after the first starts, so two spots painted apart are not
    /// joined by a line.</summary>
    public List<int> Breaks { get; } = [];
    public List<BrushStroke> Cfg { get; } = [];
    /// <summary>Brush: strokes that overlap add up; off, the strongest one counts.</summary>
    public bool Strengthen { get; set; }
    /// <summary>Softens the edge of the whole mask, whatever its kind (0 to 1).</summary>
    public double Feather { get; set; }

    /// <summary>The brush's points as separate strokes.</summary>
    public List<List<(double X, double Y)>> Strokes()
    {
        var cuts = Breaks.Where(b => b > 0 && b < Points.Count).Distinct().Order().ToList();
        var outList = new List<List<(double, double)>>();
        var last = 0;
        foreach (var c in cuts.Append(Points.Count))
        {
            if (c > last) outList.Add(Points.GetRange(last, c - last));
            last = c;
        }
        return outList;
    }

    public BrushStroke StrokeBrush(int i) => i < Cfg.Count ? Cfg[i] : new BrushStroke(BrushSize, Hardness, false);

    /// <summary>The next painted point starts a new stroke, painted with the brush as it is now (`subtract` takes away from the mask).</summary>
    public void BeginStroke(bool subtract = false)
    {
        var n = Points.Count;
        if (n > 0 && !Breaks.Contains(n)) Breaks.Add(n);
        var done = n > 0 ? Strokes().Count : 0;
        while (Cfg.Count < done) Cfg.Add(new BrushStroke(BrushSize, Hardness, false));
        Cfg.RemoveRange(done, Cfg.Count - done);
        Cfg.Add(new BrushStroke(BrushSize, Hardness, subtract));
    }

    /// <summary>The pointer left the photo while painting: the next point on it starts a new stroke.</summary>
    public bool Gap { get; set; }

    /// <summary>Take everything painted away.</summary>
    public void ClearStrokes() { Points.Clear(); Breaks.Clear(); Cfg.Clear(); }

    /// <summary>A brush with nothing painted (or only erased) has no mask to send.</summary>
    public bool Empty => Brush && !Strokes().Select((_, i) => StrokeBrush(i)).Any(b => !b.Subtract);
    public double X { get; set; } = 0.5;
    public double Y { get; set; } = 0.5;
    public double Rotation { get; set; }
    public double Softness { get; set; }
    public double RadiusX { get; set; } = 0.25;
    public double RadiusY { get; set; } = 0.2;
    public double Curvature { get; set; }
    public double Opacity { get; set; } = 100;
    public bool Invert { get; set; }
    public bool Removed { get; set; }
    public Dictionary<string, double> Values { get; } = new();
    public HashSet<string> ActiveOps { get; private set; } = [];

    public LocalAdjustment(int k, bool ellipse, bool brush = false)
    {
        K = k;
        Ellipse = ellipse;
        Brush = brush;
        Rotation = ellipse ? 90 : 0;
        Softness = ellipse ? 0.1 : 0.3;
    }

    /// <summary>A copy that shares nothing with this one.</summary>
    public LocalAdjustment Clone()
    {
        var c = new LocalAdjustment(K, Ellipse, Brush)
        {
            Path = Path, PathBorder = PathBorder, Raster = Raster, Matte = Matte, BrushSize = BrushSize, Hardness = Hardness,
            Flow = Flow, Strengthen = Strengthen, Feather = Feather, Gap = Gap, X = X, Y = Y, Rotation = Rotation,
            Softness = Softness, RadiusX = RadiusX, RadiusY = RadiusY, Curvature = Curvature, Opacity = Opacity,
            Invert = Invert, Removed = Removed,
        };
        c.Range = Range;
        c.Limit = Limit;
        c.Erase = Erase?.Clone();
        c.Points.AddRange(Points);
        c.Nodes.AddRange(Nodes.Select(n => (double[])n.Clone()));
        c.Breaks.AddRange(Breaks);
        c.Cfg.AddRange(Cfg);
        foreach (var kv in Values) c.Values[kv.Key] = kv.Value;
        c.ActiveOps.UnionWith(ActiveOps);
        return c;
    }

    /// <summary>A brush whose strokes are taken away from a gradient, radial or outlined mask.</summary>
    public LocalAdjustment? Erase { get; set; }
    /// <summary>A painted mask erases with its own strokes, and a selection (a raster mask) cannot be combined with drawn shapes.</summary>
    public bool Erasable => !Brush && !Raster && Range is null;
    public LocalAdjustment Eraser() => Erase ??= new LocalAdjustment(K, false, true);

    public double Value(string key) => Values.TryGetValue(key, out var v) ? v : DevelopTable.All.First(p => p.Key == key).Neutral;

    public JsonObject Mask()
    {
        var mask = Drawn();
        if (Erasable && Erase is not null)
        {
            var strokes = Erase.Strokes();
            for (var i = 0; i < strokes.Count; i++)
            {
                var pts = new JsonArray();
                foreach (var (x, y) in strokes[i]) pts.Add(new JsonArray(x, y));
                var b = Erase.StrokeBrush(i);
                ((JsonArray)mask["shapes"]!).Add(new JsonObject
                    { ["type"] = "brush", ["points"] = pts, ["size"] = b.Size, ["hardness"] = b.Hardness, ["density"] = Erase.Flow, ["op"] = "subtract" });
            }
        }
        if (Limit is not null)
        {
            var limit = Limit.Json();
            limit["op"] = Limit.Subtract ? "subtract" : "intersect";
            ((JsonArray)mask["shapes"]!).Add(limit);
        }
        return mask;
    }

    private JsonObject Drawn()
    {
        if (Range is not null)
            return new JsonObject { ["shapes"] = new JsonArray(Range.Json()), ["opacity"] = Opacity, ["invert"] = Invert }.WithFeather(Feather);
        if (Raster)
            return new JsonObject
            {
                ["shapes"] = new JsonArray(new JsonObject { ["type"] = "raster", ["matte"] = Matte }),
                ["opacity"] = Opacity, ["invert"] = Invert,
            }.WithFeather(Feather);
        if (Path)
        {
            var nodes = new JsonArray();
            foreach (var n in Nodes) nodes.Add(new JsonArray(n.Select(v => (JsonNode)v).ToArray()));
            return new JsonObject
            {
                ["shapes"] = new JsonArray(new JsonObject { ["type"] = "path", ["nodes"] = nodes, ["border"] = PathBorder }),
                ["opacity"] = Opacity, ["invert"] = Invert,
            }.WithFeather(Feather);
        }
        if (Brush)
        {
            var shapes = new JsonArray();
            var all = Strokes();
            for (var i = 0; i < all.Count; i++)
            {
                var pts = new JsonArray();
                foreach (var (x, y) in all[i]) pts.Add(new JsonArray(x, y));
                var b = StrokeBrush(i);
                var one = new JsonObject { ["type"] = "brush", ["points"] = pts, ["size"] = b.Size, ["hardness"] = b.Hardness, ["density"] = Flow };
                if (b.Subtract) one["op"] = "subtract";
                shapes.Add(one);
            }
            var mask = new JsonObject { ["shapes"] = shapes, ["opacity"] = Opacity, ["invert"] = Invert }.WithFeather(Feather);
            if (Strengthen) mask["strengthen"] = true;
            return mask;
        }
        var shape = Ellipse
            ? new JsonObject
            {
                ["type"] = "ellipse", ["center"] = new JsonArray(X, Y), ["radius"] = new JsonArray(RadiusX, RadiusY),
                ["rotation"] = Rotation, ["border"] = Softness,
            }
            : new JsonObject
            {
                ["type"] = "gradient", ["anchor"] = new JsonArray(X, Y), ["rotation"] = Rotation,
                ["compression"] = Softness, ["curvature"] = Curvature,
            };
        return new JsonObject { ["shapes"] = new JsonArray(shape), ["opacity"] = Opacity, ["invert"] = Invert }.WithFeather(Feather);
    }

    /// <summary>The stack entries that make the image match this adjustment.</summary>
    public List<JsonObject> Entries()
    {
        var list = new List<JsonObject>();
        foreach (var op in Ops)
        {
            var mine = Sliders.Where(p => p.Op == op).ToArray();
            var on = !Removed && !Empty && mine.Any(p => !p.IsNeutral(Value(p.Key)));
            if (on)
            {
                var ps = new JsonObject();
                if (DevelopTable.Fixed.TryGetValue(op, out var fixedFields))
                    foreach (var kv in fixedFields) ps[kv.Key] = kv.Value;
                if (DevelopTable.Extra.TryGetValue(op, out var extraFields))
                    foreach (var kv in extraFields) ps[kv.Key] = kv.Value;
                foreach (var p in mine) ps[p.Field] = Value(p.Key) * p.Factor + p.Offset;
                list.Add(new JsonObject
                {
                    ["operation"] = op, ["multi_priority"] = K, ["create"] = true, ["params"] = ps, ["mask"] = Mask(),
                });
            }
            else if (ActiveOps.Contains(op))
                list.Add(new JsonObject { ["operation"] = op, ["multi_priority"] = K, ["enabled"] = false });
        }
        return list;
    }

    /// <summary>Remember which modules this adjustment has switched on, after its entries were sent.</summary>
    public void Commit(IEnumerable<JsonObject> sent)
    {
        foreach (var e in sent)
        {
            if (e["multi_priority"]?.GetValue<int>() != K) continue;
            var op = e["operation"]!.GetValue<string>();
            if (e["enabled"]?.GetValue<bool>() ?? true) ActiveOps.Add(op); else ActiveOps.Remove(op);
        }
    }

    public static List<JsonObject> Stack(IEnumerable<LocalAdjustment> all) => all.SelectMany(a => a.Entries()).ToList();

    /// <summary>A fresh adjustment in the lowest free instance, or null when all are used.</summary>
    public static LocalAdjustment? New(bool ellipse, IEnumerable<LocalAdjustment> existing, bool brush = false)
    {
        var used = existing.Where(a => !a.Removed).Select(a => a.K).ToHashSet();
        for (var k = 1; k <= MaxCount; k++)
            if (!used.Contains(k)) return new LocalAdjustment(k, ellipse, brush);
        return null;
    }

    /// <summary>A subject: the matte or outline a segment answer carries, as a new adjustment. Null when all are used or it is neither.</summary>
    public static LocalAdjustment? Subject(JsonNode? shape, IEnumerable<LocalAdjustment> existing)
    {
        if (shape?["type"]?.GetValue<string>() == "raster")
        {
            if (shape["matte"]?.GetValue<string>() is not { Length: > 0 } matte || New(false, existing) is not { } r) return null;
            r.Raster = true;
            r.Matte = matte;
            return r;
        }
        if (shape?["type"]?.GetValue<string>() != "path" || shape["nodes"] is not JsonArray raw || raw.Count < 3) return null;
        var nodes = new List<double[]>();
        foreach (var n in raw)
        {
            if (n is not JsonArray { Count: 6 } a) return null;
            nodes.Add(a.Select(v => v!.GetValue<double>()).ToArray());
        }
        if (New(false, existing) is not { } adj) return null;
        adj.Path = true;
        adj.Nodes.AddRange(nodes);
        adj.PathBorder = shape["border"]?.GetValue<double>() ?? adj.PathBorder;
        return adj;
    }

    /// <summary>The model to use for subject selection from a list_ai_models answer: the default mask model, else the first.</summary>
    public static (string Id, bool Downloaded)? MaskModel(JsonNode? list)
    {
        var ours = (list as JsonArray ?? []).Where(m => m?["task"]?.GetValue<string>() == "mask").ToList();
        var m = ours.FirstOrDefault(x => x?["default"]?.GetValue<bool>() == true) ?? ours.FirstOrDefault();
        if (m?["id"]?.GetValue<string>() is not { } id) return null;
        return (id, m["status"]?.GetValue<string>() == "downloaded");
    }

    /// <summary>The adjustments saved in a get_history result: enabled instances above 0 that carry a mask.</summary>
    public static List<LocalAdjustment> FromHistory(JsonNode? history)
    {
        var latest = new SortedDictionary<(int, string), JsonNode>();
        foreach (var item in history as JsonArray ?? [])
        {
            var k = item?["multi_priority"]?.GetValue<int>() ?? 0;
            var op = item?["operation"]?.GetValue<string>();
            if (k > 0 && op is not null && Ops.Contains(op)) latest[(k, op)] = item!;
        }
        var found = new SortedDictionary<int, LocalAdjustment>();
        foreach (var ((k, op), item) in latest)
        {
            if (!found.TryGetValue(k, out var a)) found[k] = a = new LocalAdjustment(k, false);
            if (!(item["enabled"]?.GetValue<bool>() ?? false)) continue;
            if (item["mask"]?["shapes"] is JsonArray { Count: > 0 } shapes && shapes[0] is JsonObject s)
            {
                // a range after the first shape limits the mask; it is not another stroke
                a.Limit = shapes.Count > 1 ? RangeSpec.From(shapes[^1]) : null;
                a.Range = RangeSpec.From(s);
                a.Ellipse = s["type"]?.GetValue<string>() == "ellipse";
                a.Brush = s["type"]?.GetValue<string>() == "brush";
                a.Feather = item["mask"]!["feather"]?.GetValue<double>() ?? 0;
                a.Strengthen = item["mask"]!["strengthen"]?.GetValue<bool>() ?? false;
                a.Path = s["type"]?.GetValue<string>() == "path";
                a.Raster = s["type"]?.GetValue<string>() == "raster";
                if (a.Raster) a.Matte = s["matte"]?.GetValue<string>() ?? "";
                if (a.Path)
                {
                    a.Nodes.Clear();
                    foreach (var n in s["nodes"] as JsonArray ?? [])
                        if (n is JsonArray { Count: 6 } v) a.Nodes.Add(v.Select(x => x!.GetValue<double>()).ToArray());
                    a.PathBorder = s["border"]?.GetValue<double>() ?? a.PathBorder;
                }
                if (a.Brush)
                {
                    // one brush shape per stroke in the engine; one list of points with breaks here
                    a.ClearStrokes();
                    foreach (var sh in item["mask"]!["shapes"] as JsonArray ?? [])
                    {
                        if (sh?["type"]?.GetValue<string>() != "brush") continue;
                        if (a.Points.Count > 0) a.Breaks.Add(a.Points.Count);
                        foreach (var pt in sh["points"] as JsonArray ?? [])
                            if (pt is JsonArray { Count: 2 } xy) a.Points.Add((xy[0]!.GetValue<double>(), xy[1]!.GetValue<double>()));
                        a.Cfg.Add(new BrushStroke(sh["size"]?.GetValue<double>() ?? 0.05, sh["hardness"]?.GetValue<double>() ?? 0.5, sh["op"]?.GetValue<string>() == "subtract"));
                    }
                    if (a.Cfg.Count > 0) { a.BrushSize = a.Cfg[^1].Size; a.Hardness = a.Cfg[^1].Hardness; }
                    a.Flow = s["density"]?.GetValue<double>() ?? a.Flow;
                }
                a.Opacity = item["mask"]!["opacity"]?.GetValue<double>() ?? 100;
                a.Invert = item["mask"]!["invert"]?.GetValue<bool>() ?? false;
                var c = s[a.Ellipse ? "center" : "anchor"] as JsonArray;
                if (c is { Count: 2 }) { a.X = c[0]!.GetValue<double>(); a.Y = c[1]!.GetValue<double>(); }
                if (s["radius"] is JsonArray { Count: 2 } r) { a.RadiusX = r[0]!.GetValue<double>(); a.RadiusY = r[1]!.GetValue<double>(); }
                a.Rotation = s["rotation"]?.GetValue<double>() ?? a.Rotation;
                a.Softness = s[a.Ellipse ? "border" : "compression"]?.GetValue<double>() ?? a.Softness;
                a.Curvature = s["curvature"]?.GetValue<double>() ?? 0;
            }
            a.Erase = null;
            if (a.Erasable)
                foreach (var sh in (item["mask"]?["shapes"] as JsonArray ?? []).Skip(1))
                {
                    if (sh?["type"]?.GetValue<string>() != "brush" || sh["op"]?.GetValue<string>() != "subtract") continue;
                    var e = a.Eraser();
                    e.BeginStroke();
                    foreach (var pt in sh["points"] as JsonArray ?? [])
                        if (pt is JsonArray { Count: 2 } xy) e.Points.Add((xy[0]!.GetValue<double>(), xy[1]!.GetValue<double>()));
                    e.BrushSize = sh["size"]?.GetValue<double>() ?? e.BrushSize;
                    e.Hardness = sh["hardness"]?.GetValue<double>() ?? e.Hardness;
                    e.Cfg[^1] = new BrushStroke(e.BrushSize, e.Hardness, false);
                }
            a.ActiveOps.Add(op);
            var fields = item["fields"] as JsonObject;
            foreach (var p in Sliders.Where(p => p.Op == op))
                if (fields?[p.Field] is JsonValue v && v.TryGetValue<double>(out var d))
                    a.Values[p.Key] = (d - p.Offset) / p.Factor;
        }
        return found.Values.Where(a => a.ActiveOps.Count > 0).ToList();
    }
}

internal static class MaskJson
{
    /// <summary>The mask with the edge feather set when there is one.</summary>
    public static JsonObject WithFeather(this JsonObject mask, double feather)
    {
        if (feather > 0) mask["feather"] = feather;
        return mask;
    }
}
