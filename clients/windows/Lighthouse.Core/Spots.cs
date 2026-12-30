using System.Text.Json.Nodes;

namespace Lighthouse.Core;

/// <summary>One spot: a circle the engine's retouch module fills from another part of the picture. Fractions of the image;
/// the radius is a fraction of the shorter side.</summary>
public sealed class Spot
{
    public double TX { get; set; }
    public double TY { get; set; }
    public double SX { get; set; }
    public double SY { get; set; }
    public double Radius { get; set; } = SpotSet.DefaultRadius;
    public string Algo { get; set; } = "heal";

    public Spot Clone() => (Spot)MemberwiseClone();

    public JsonObject ToJson() => new()
    {
        ["target"] = new JsonArray(TX, TY), ["source"] = new JsonArray(SX, SY), ["radius"] = Radius, ["feather"] = Math.Min(0.02, 0.4 * Radius),
        ["algo"] = Algo,
    };
}

/// <summary>Spot removal: heal or clone circles. The same model as clients/linux/lighthouse_gtk/spots.py.</summary>
public sealed class SpotSet
{
    public const int MaxSpots = 100;
    public const double DefaultRadius = 0.03;

    /// <summary>Add what find_dust returned, leaving out those already under a spot. Returns how many were added.</summary>
    public int AddFound(JsonArray found)
    {
        var added = 0;
        foreach (var f in found.OfType<JsonObject>())
        {
            if (f["target"] is not JsonArray t || f["source"] is not JsonArray s || f["radius"] is not { } radius) continue;
            double x = t[0]!.GetValue<double>(), y = t[1]!.GetValue<double>();
            if (Spots.Count >= MaxSpots || Spots.Any(p => Math.Sqrt((p.TX - x) * (p.TX - x) + (p.TY - y) * (p.TY - y)) < p.Radius)) continue;
            Spots.Add(new Spot { TX = x, TY = y, SX = s[0]!.GetValue<double>(), SY = s[1]!.GetValue<double>(), Radius = radius.GetValue<double>() });
            added++;
        }
        if (added > 0) Selected = -1;
        return added;
    }
    public List<Spot> Spots { get; set; } = [];
    public string Algo { get; set; } = "heal";          // what a new spot does
    public double Radius { get; set; } = DefaultRadius; // how big a new spot is
    public bool Active { get; set; }                    // retouch is switched on in the image's history
    public int Selected { get; set; } = -1;             // the one that size, kind and Delete act on

    /// <summary>The selected spot, or null.</summary>
    public Spot? Current => Selected >= 0 && Selected < Spots.Count ? Spots[Selected] : null;

    /// <summary>Move the selected spot by an arrow key, or with `resize` make it larger (right, up) or smaller.</summary>
    public bool Nudge(int dx, int dy, bool resize, bool fine)
    {
        if (Current is not { } s) return false;
        if (resize) s.Radius = Radius = Math.Clamp(s.Radius * (1 + (fine ? 0.03 : 0.1) * (dx - dy)), 0.005, 0.2);
        else
        {
            var step = fine ? 0.002 : 0.01;
            s.TX = Math.Clamp(s.TX + dx * step, 0, 1);
            s.TY = Math.Clamp(s.TY + dy * step, 0, 1);
        }
        return true;
    }

    /// <summary>Where to copy from when a spot is placed: beside it, on the side with more room.</summary>
    public static (double X, double Y) AutoSource(double tx, double ty, double radius, MaskGeometry.Rect r)
    {
        double w = Math.Max(r.W, 1), h = Math.Max(r.H, 1);
        var dx = 2.5 * radius * Math.Min(w, h) / w;
        var sx = tx + dx <= 1 ? tx + dx : tx - dx;
        return (Math.Clamp(sx, 0, 1), ty);
    }

    /// <summary>Place a spot under (px, py), a point in the view. Null when it would fall outside the picture.</summary>
    public Spot? Add(double px, double py, MaskGeometry.Rect r)
    {
        if (r.W <= 0 || r.H <= 0 || Spots.Count >= MaxSpots) return null;
        double fx = (px - r.X) / r.W, fy = (py - r.Y) / r.H;
        if (fx < 0 || fx > 1 || fy < 0 || fy > 1) return null;
        var (sx, sy) = AutoSource(fx, fy, Radius, r);
        var s = new Spot { TX = fx, TY = fy, SX = sx, SY = sy, Radius = Radius, Algo = Algo };
        Spots.Add(s);
        Selected = Spots.Count - 1;
        return s;
    }

    /// <summary>The circle to take hold of at (px, py), its target or its source, or null. The nearest center wins: circles overlap.</summary>
    public (int Index, bool Source)? Hit(double px, double py, MaskGeometry.Rect r)
    {
        (int, bool)? found = null;
        var best = double.MaxValue;
        for (var i = Spots.Count - 1; i >= 0; i--)
        {
            var s = Spots[i];
            foreach (var (source, cx, cy, reach) in new[] { (true, s.SX, s.SY, MaskGeometry.Hit),
                                                            (false, s.TX, s.TY, Math.Max(s.Radius * Math.Min(r.W, r.H), MaskGeometry.Hit)) })
            {
                double dx = r.X + cx * r.W - px, dy = r.Y + cy * r.H - py;
                var d = Math.Sqrt(dx * dx + dy * dy);
                if (d <= reach && d < best) (best, found) = (d, (i, source));
            }
        }
        return found;
    }

    /// <summary>Move spot <paramref name="i"/> by (dx, dy) pixels from <paramref name="start"/>, its copy at the press:
    /// where it copies from, or the whole of it.</summary>
    public void Drag(int i, bool source, Spot start, double dx, double dy, MaskGeometry.Rect r)
    {
        if (r.W <= 0 || r.H <= 0 || i >= Spots.Count) return;
        (dx, dy) = (dx / r.W, dy / r.H);
        (Spots[i].SX, Spots[i].SY) = (Math.Clamp(start.SX + dx, 0, 1), Math.Clamp(start.SY + dy, 0, 1));
        if (!source) (Spots[i].TX, Spots[i].TY) = (Math.Clamp(start.TX + dx, 0, 1), Math.Clamp(start.TY + dy, 0, 1));
    }

    /// <summary>Set the size or kind for new spots and for the selected one. True when a spot changed.</summary>
    public bool Change(double? radius = null, string? algo = null)
    {
        Radius = radius ?? Radius;
        Algo = algo ?? Algo;
        if (Current is not { } s || (s.Radius == (radius ?? s.Radius) && s.Algo == (algo ?? s.Algo))) return false;
        s.Radius = radius ?? s.Radius;
        s.Algo = algo ?? s.Algo;
        return true;
    }

    public bool RemoveSelected()
    {
        if (Current is null) return false;
        Spots.RemoveAt(Selected);
        Selected = -1;
        return true;
    }

    /// <summary>The stack entry for the engine: the spots, or retouch switched off once they are all gone.</summary>
    public List<JsonObject> Entries()
    {
        if (Spots.Count > 0)
        {
            var arr = new JsonArray();
            foreach (var s in Spots) arr.Add(s.ToJson());
            return [new JsonObject { ["operation"] = "retouch", ["spots"] = arr }];
        }
        return Active ? [new JsonObject { ["operation"] = "retouch", ["enabled"] = false }] : [];
    }

    public void Commit(IEnumerable<JsonObject> sent)
    {
        if (sent.Any(e => e["operation"]?.GetValue<string>() == "retouch")) Active = Spots.Count > 0;
    }

    /// <summary>The spots saved in a get_history result: the last retouch step that carries spots.</summary>
    public static SpotSet FromHistory(JsonNode? history)
    {
        var o = new SpotSet();
        foreach (var item in history as JsonArray ?? [])
        {
            if (item?["operation"]?.GetValue<string>() != "retouch" || (item["multi_priority"]?.GetValue<int>() ?? 0) != 0) continue;
            o.Active = item["enabled"]?.GetValue<bool>() ?? false;
            o.Spots = [];
            if (!o.Active) continue;
            foreach (var sp in item["spots"] as JsonArray ?? [])
            {
                var algo = sp?["algo"]?.GetValue<string>();
                if (algo is not ("heal" or "clone") || sp!["source"] is not JsonArray { Count: 2 } src
                    || sp["target"] is not JsonArray { Count: 2 } tgt) continue;
                o.Spots.Add(new Spot
                {
                    TX = tgt[0]!.GetValue<double>(), TY = tgt[1]!.GetValue<double>(), SX = src[0]!.GetValue<double>(),
                    SY = src[1]!.GetValue<double>(), Radius = sp["radius"]?.GetValue<double>() ?? DefaultRadius, Algo = algo,
                });
            }
        }
        return o;
    }
}
