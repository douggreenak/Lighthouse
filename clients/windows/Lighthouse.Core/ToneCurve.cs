using System.Text.Json.Nodes;

namespace Lighthouse.Core;

/// <summary>
/// The tone curve: its nodes and the stack entry that applies it. A curve is a list of (x, y) points in 0..1, x
/// strictly rising, 2 to 20 of them. The same rules as clients/linux/lighthouse_gtk/curve.py.
/// </summary>
public sealed class ToneCurve
{
    public const int MinNodes = 2, MaxNodes = 20;
    public const double Gap = 0.01;       // the closest two nodes may sit, so x keeps rising
    public static readonly (string Key, string Label)[] Kinds =
    {
        ("monotone", "Smooth (monotone)"), ("cubic", "Cubic spline"), ("catmull", "Catmull-Rom"),
    };

    public List<(double X, double Y)> Nodes { get; private set; } = [(0, 0), (1, 1)];
    public string Kind { get; set; } = "monotone";
    public bool Active { get; set; }      // the module is on in the image's history

    public bool IsIdentity => Nodes.Count == 2 && Nodes.All(p => Math.Abs(p.X - p.Y) < 1e-6);

    /// <summary>Replace the nodes (for a curve read from outside; the caller has checked they rise).</summary>
    public void SetNodes(IEnumerable<(double X, double Y)> nodes) => Nodes = nodes.ToList();

    public void Reset() => Nodes = [(0, 0), (1, 1)];

    /// <summary>Add a node at (x, y); returns its index, or null when the list is full or the spot is too near another.</summary>
    public int? Add(double x, double y)
    {
        x = Math.Clamp(x, 0, 1); y = Math.Clamp(y, 0, 1);
        if (Nodes.Count >= MaxNodes || Nodes.Any(p => Math.Abs(p.X - x) < Gap)) return null;
        Nodes.Add((x, y));
        Nodes = Nodes.OrderBy(p => p.X).ToList();
        return Nodes.IndexOf((x, y));
    }

    /// <summary>Node i moved to (x, y); it stays between its neighbours, and the end nodes keep their x.</summary>
    public void Move(int i, double x, double y)
    {
        if (i < 0 || i >= Nodes.Count) return;
        y = Math.Clamp(y, 0, 1);
        if (i == 0 || i == Nodes.Count - 1) x = Nodes[i].X;
        else x = Math.Clamp(x, Nodes[i - 1].X + Gap, Nodes[i + 1].X - Gap);
        Nodes[i] = (x, y);
    }

    /// <summary>Node i removed; the two end nodes cannot be.</summary>
    public void Remove(int i)
    {
        if (i <= 0 || i >= Nodes.Count - 1 || Nodes.Count <= MinNodes) return;
        Nodes.RemoveAt(i);
    }

    public int? Nearest(double x, double y, double reach = 0.04)
    {
        int? best = null;
        var bestD = reach * reach;
        for (var i = 0; i < Nodes.Count; i++)
        {
            var d = (Nodes[i].X - x) * (Nodes[i].X - x) + (Nodes[i].Y - y) * (Nodes[i].Y - y);
            if (d <= bestD) { best = i; bestD = d; }
        }
        return best;
    }

    /// <summary>The stack entry for this curve: null when it is the identity and was never applied.</summary>
    public JsonObject? Entry()
    {
        if (IsIdentity) return Active ? new JsonObject { ["operation"] = "rgbcurve", ["enabled"] = false } : null;
        var nodes = new JsonArray(Nodes.Select(p => (JsonNode)new JsonArray(Math.Round(p.X, 5), Math.Round(p.Y, 5))).ToArray());
        return new JsonObject
        {
            ["operation"] = "rgbcurve", ["params"] = new JsonObject(),
            ["curve"] = new JsonObject { ["channel"] = 0, ["type"] = Kind, ["nodes"] = nodes },
        };
    }

    /// <summary>Instance of rgbcurve that holds the red, green and blue curves, apart from the linked one (0) and the locals (1-6).</summary>
    public const int ChannelInstance = 7;

    /// <summary>The stack entry for the red, green and blue curves (independent channels): null when all are the identity and never applied.</summary>
    public static JsonObject? ChannelsEntry(IReadOnlyList<ToneCurve> rgb, bool wasActive)
    {
        if (rgb.All(c => c.IsIdentity))
            return wasActive ? new JsonObject { ["operation"] = "rgbcurve", ["multi_priority"] = ChannelInstance, ["enabled"] = false } : null;
        var curves = new JsonArray();
        for (var i = 0; i < 3; i++)
            curves.Add(new JsonObject
            {
                ["channel"] = i, ["mode"] = "independent", ["type"] = rgb[i].Kind,
                ["nodes"] = new JsonArray(rgb[i].Nodes.Select(p => (JsonNode)new JsonArray(Math.Round(p.X, 5), Math.Round(p.Y, 5))).ToArray()),
            });
        return new JsonObject
        {
            ["operation"] = "rgbcurve", ["multi_priority"] = ChannelInstance, ["create"] = true, ["params"] = new JsonObject(), ["curve"] = curves,
        };
    }

    /// <summary>The red, green and blue curves from the per-channel instance in a get_history result; identities when there is none.</summary>
    public static ToneCurve[] ChannelsFromHistory(JsonNode? history)
    {
        var rgb = new[] { new ToneCurve(), new ToneCurve(), new ToneCurve() };
        JsonNode? item = null;
        foreach (var h in history as JsonArray ?? [])
            if (h?["operation"]?.GetValue<string>() == "rgbcurve" && (h["multi_priority"]?.GetValue<int>() ?? 0) == ChannelInstance) item = h;
        if (item?["enabled"]?.GetValue<bool>() != true || item["curves"] is not JsonArray curves) return rgb;
        foreach (var cv in curves)
        {
            var ch = cv?["channel"]?.GetValue<int>() ?? -1;
            if (ch < 0 || ch > 2 || cv!["nodes"] is not JsonArray { Count: >= MinNodes } pts) continue;
            rgb[ch].Nodes = pts.Select(p => (p![0]!.GetValue<double>(), p[1]!.GetValue<double>())).ToList();
            rgb[ch].Kind = cv["type"]?.GetValue<string>() ?? "monotone";
        }
        return rgb;
    }

    /// <summary>The last enabled rgbcurve's first channel in a get_history result, or the identity.</summary>
    public static ToneCurve FromHistory(JsonNode? history)
    {
        var c = new ToneCurve();
        JsonNode? item = null;
        foreach (var h in history as JsonArray ?? [])
            if (h?["operation"]?.GetValue<string>() == "rgbcurve" && (h["multi_priority"]?.GetValue<int>() ?? 0) == 0) item = h;
        if (item?["enabled"]?.GetValue<bool>() != true || item["curves"] is not JsonArray curves) return c;
        foreach (var cv in curves)
        {
            if (cv?["channel"]?.GetValue<int>() != 0 || cv["nodes"] is not JsonArray { Count: >= MinNodes } pts) continue;
            c.Nodes = pts.Select(p => (p![0]!.GetValue<double>(), p[1]!.GetValue<double>())).ToList();
            c.Kind = cv["type"]?.GetValue<string>() ?? "monotone";
            c.Active = !c.IsIdentity;
            break;
        }
        return c;
    }

    /// <summary>Points along a smooth monotone curve through the nodes, for drawing it (Fritsch-Carlson).</summary>
    public List<(double X, double Y)> Sample(int count = 64)
    {
        var n = Nodes.Count;
        var xs = Nodes.Select(p => p.X).ToArray();
        var ys = Nodes.Select(p => p.Y).ToArray();
        var d = new double[n - 1];
        for (var i = 0; i < n - 1; i++) d[i] = (ys[i + 1] - ys[i]) / (xs[i + 1] - xs[i]);
        var m = new double[n];
        m[0] = d[0]; m[n - 1] = d[n - 2];
        for (var i = 1; i < n - 1; i++) m[i] = d[i - 1] * d[i] <= 0 ? 0 : (d[i - 1] + d[i]) / 2;
        for (var i = 0; i < n - 1; i++)
        {
            if (d[i] == 0) { m[i] = 0; m[i + 1] = 0; continue; }
            double a = m[i] / d[i], b = m[i + 1] / d[i], s = a * a + b * b;
            if (s > 9) { var t = 3 / Math.Sqrt(s); m[i] = t * a * d[i]; m[i + 1] = t * b * d[i]; }
        }
        var outp = new List<(double, double)>();
        var seg = 0;
        for (var k = 0; k <= count; k++)
        {
            var x = (double)k / count;
            while (seg < n - 2 && x > xs[seg + 1]) seg++;
            var h = xs[seg + 1] - xs[seg];
            var t = Math.Clamp((x - xs[seg]) / h, 0, 1);
            double t2 = t * t, t3 = t2 * t;
            var y = (2 * t3 - 3 * t2 + 1) * ys[seg] + (t3 - 2 * t2 + t) * h * m[seg]
                  + (-2 * t3 + 3 * t2) * ys[seg + 1] + (t3 - t2) * h * m[seg + 1];
            outp.Add((x, Math.Clamp(y, 0, 1)));
        }
        return outp;
    }
}
