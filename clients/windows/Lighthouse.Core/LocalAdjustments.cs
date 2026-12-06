using System.Text.Json.Nodes;

namespace Lighthouse.Core;

/// <summary>
/// A local adjustment: a few sliders applied through a gradient or an ellipse, over part of the picture. Each is its
/// own instance (multi_priority 1, 2, ...) of the modules its sliders belong to, all sharing one mask. The same model
/// as clients/linux/lighthouse_gtk/local.py; coordinates are fractions of the image.
/// </summary>
public sealed class LocalAdjustment
{
    public const int MaxCount = 6;
    public static readonly string[] Keys =
    {
        "exposure.exposure", "colorbalancergb.contrast", "shadhi.highlights", "shadhi.shadows",
        "colorbalancergb.saturation_global", "contrastntexture.gain_coarse", "contrastntexture.gain_fine",
    };
    public static readonly Dictionary<string, string> Labels = new()
    {
        ["exposure.exposure"] = "Exposure", ["colorbalancergb.contrast"] = "Contrast", ["shadhi.highlights"] = "Highlights",
        ["shadhi.shadows"] = "Shadows", ["colorbalancergb.saturation_global"] = "Saturation",
        ["contrastntexture.gain_coarse"] = "Clarity", ["contrastntexture.gain_fine"] = "Texture",
    };

    public static DevParam[] Sliders => Keys.Select(k => DevelopTable.All.First(p => p.Key == k)).ToArray();
    private static string[] Ops => Sliders.Select(p => p.Op).Distinct().ToArray();

    public int K { get; }
    public bool Ellipse { get; set; }
    /// <summary>A brush: the stroke the user painted, as fractions of the image, with the brush radius as a fraction of the width.</summary>
    public bool Brush { get; set; }
    public List<(double X, double Y)> Points { get; } = [];
    public double BrushSize { get; set; } = 0.05;
    public double Hardness { get; set; } = 0.5;
    public double Flow { get; set; } = 1.0;
    /// <summary>A brush with nothing painted has no mask to send.</summary>
    public bool Empty => Brush && Points.Count == 0;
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

    public double Value(string key) => Values.TryGetValue(key, out var v) ? v : DevelopTable.All.First(p => p.Key == key).Neutral;

    public JsonObject Mask()
    {
        if (Brush)
        {
            var pts = new JsonArray();
            foreach (var (x, y) in Points) pts.Add(new JsonArray(x, y));
            return new JsonObject
            {
                ["shapes"] = new JsonArray(new JsonObject
                {
                    ["type"] = "brush", ["points"] = pts, ["size"] = BrushSize, ["hardness"] = Hardness, ["density"] = Flow,
                }),
                ["opacity"] = Opacity, ["invert"] = Invert,
            };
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
        return new JsonObject { ["shapes"] = new JsonArray(shape), ["opacity"] = Opacity, ["invert"] = Invert };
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
                a.Ellipse = s["type"]?.GetValue<string>() == "ellipse";
                a.Brush = s["type"]?.GetValue<string>() == "brush";
                if (a.Brush)
                {
                    a.Points.Clear();
                    foreach (var pt in s["points"] as JsonArray ?? [])
                        if (pt is JsonArray { Count: 2 } xy) a.Points.Add((xy[0]!.GetValue<double>(), xy[1]!.GetValue<double>()));
                    a.BrushSize = s["size"]?.GetValue<double>() ?? a.BrushSize;
                    a.Hardness = s["hardness"]?.GetValue<double>() ?? a.Hardness;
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
            a.ActiveOps.Add(op);
            var fields = item["fields"] as JsonObject;
            foreach (var p in Sliders.Where(p => p.Op == op))
                if (fields?[p.Field] is JsonValue v && v.TryGetValue<double>(out var d))
                    a.Values[p.Key] = (d - p.Offset) / p.Factor;
        }
        return found.Values.Where(a => a.ActiveOps.Count > 0).ToList();
    }
}
