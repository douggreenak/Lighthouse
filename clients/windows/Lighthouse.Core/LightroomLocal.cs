using System.Globalization;
using System.Text;

namespace Lighthouse.Core;

/// <summary>
/// Lightroom's local adjustments (the masks under MaskGroupBasedCorrections in a catalog) as local adjustments.
/// Brushes and radial gradients are read; other mask kinds are reported by name. Same mapping as
/// clients/linux/lighthouse_gtk/lr_local.py, checked against a real Lightroom Classic 15 catalog. The brush radius
/// and the radial feather are Lightroom-internal scales and are mapped approximately.
/// </summary>
public static class LightroomLocal
{
    /// <summary>A Lua-style table: named fields and positional items; a leaf has Text.</summary>
    public sealed class Node
    {
        public string? Text;
        public readonly Dictionary<string, Node> Named = new();
        public readonly List<Node> Items = new();

        public double? Number(string key) =>
            Named.TryGetValue(key, out var n) && n.Text is { } t
            && double.TryParse(t.Replace("+", ""), NumberStyles.Float, CultureInfo.InvariantCulture, out var v) ? v : null;

        public bool Flag(string key, bool fallback = false) =>
            Named.TryGetValue(key, out var n) && n.Text is { } t ? t.Equals("true", StringComparison.OrdinalIgnoreCase) : fallback;

        public string What => Named.TryGetValue("What", out var n) ? n.Text ?? "" : "";
    }

    public static Node Parse(string text, int start)
    {
        var i = start;
        void Skip() { while (i < text.Length && (char.IsWhiteSpace(text[i]) || text[i] == ',')) i++; }
        static bool IsName(char c) => char.IsLetterOrDigit(c) || c == '_';

        Node Value()
        {
            Skip();
            if (i >= text.Length) return new Node { Text = "" };
            if (text[i] == '{') return Table();
            var sb = new StringBuilder();
            if (text[i] == '"')
            {
                i++;
                while (i < text.Length && text[i] != '"') { if (text[i] == '\\' && i + 1 < text.Length) i++; sb.Append(text[i]); i++; }
                i++;
            }
            else
                while (i < text.Length && !(char.IsWhiteSpace(text[i]) || text[i] is ',' or '{' or '}')) { sb.Append(text[i]); i++; }
            return new Node { Text = sb.ToString() };
        }

        Node Table()
        {
            i++;
            var t = new Node();
            while (true)
            {
                Skip();
                if (i >= text.Length) break;
                if (text[i] == '}') { i++; break; }
                var j = i;
                while (j < text.Length && IsName(text[j])) j++;
                var k = j;
                while (k < text.Length && text[k] == ' ') k++;
                if (j > i && k < text.Length && text[k] == '=' && !char.IsDigit(text[i]))
                {
                    var name = text[i..j];
                    i = k + 1;
                    t.Named[name] = Value();
                }
                else t.Items.Add(Value());
            }
            return t;
        }

        return Table();
    }

    private static List<Node> Corrections(string lua)
    {
        var at = lua.IndexOf("MaskGroupBasedCorrections", StringComparison.Ordinal);
        if (at < 0) return [];
        var open = lua.IndexOf('{', at);
        return open < 0 ? [] : Parse(lua, open).Items;
    }

    private static readonly Dictionary<string, (string Key, double Scale)> Local =
        Lightroom.Map.ToDictionary(kv => "Local" + kv.Key, kv => kv.Value);

    // a mask's settings are stored as fractions: -1..1 for -100..100, and exposure in quarters of its -4..4 stops
    private static double LocalScale(string name) => name.StartsWith("LocalExposure", StringComparison.Ordinal) ? 4 : 100;

    /// <summary>Adjustments from a settings text: one per mask shape, from instance 1, and the mask kinds that were
    /// not read. aspect is the picture's width over its height.</summary>
    public static (List<LocalAdjustment> Found, List<string> Unread) Adjustments(string lua, double aspect)
    {
        var found = new List<LocalAdjustment>();
        var unread = new SortedSet<string>(StringComparer.Ordinal);
        foreach (var c in Corrections(lua))
        {
            if (!c.Flag("CorrectionActive", true)) continue;
            var values = new Dictionary<string, double>();
            foreach (var key in c.Named.Keys)
            {
                if (!Local.TryGetValue(key, out var target) || c.Number(key) is not { } n || n == 0) continue;
                var slider = DevelopTable.All.FirstOrDefault(p => p.Key == target.Key);
                if (slider is null) continue;
                values[target.Key] = Math.Max(slider.Lo, Math.Min(slider.Hi, n * target.Scale * LocalScale(key) * (c.Number("CorrectionAmount") ?? 1)));
            }
            var shapes = new List<LocalAdjustment>();
            var invert = false;
            if (c.Named.TryGetValue("CorrectionMasks", out var groups))
                foreach (var group in groups.Items)
                {
                    if (group.Flag("MaskInverted")) invert = true;
                    switch (group.What)
                    {
                        case "Mask/Aggregate":
                            if (!group.Named.TryGetValue("Masks", out var subs)) break;
                            foreach (var sub in subs.Items)
                            {
                                if (sub.What != "Mask/Paint") { unread.Add(sub.What.Length == 0 ? "mask" : sub.What); continue; }
                                var a = new LocalAdjustment(0, false, brush: true);
                                if (sub.Named.TryGetValue("Dabs", out var dabs))
                                    foreach (var d in dabs.Items)
                                    {
                                        var p = (d.Text ?? "").Split(' ', StringSplitOptions.RemoveEmptyEntries);
                                        if (p.Length == 3 && p[0] == "d"
                                            && double.TryParse(p[1], NumberStyles.Float, CultureInfo.InvariantCulture, out var x)
                                            && double.TryParse(p[2], NumberStyles.Float, CultureInfo.InvariantCulture, out var y))
                                            a.Points.Add((Math.Clamp(x, 0, 1), Math.Clamp(y, 0, 1)));
                                    }
                                a.BrushSize = Math.Clamp(sub.Number("Radius") ?? 0.05, 0.002, 0.5);
                                a.Flow = Math.Clamp(sub.Number("Flow") ?? 1, 0, 1);
                                if (a.Points.Count > 0) shapes.Add(a);
                            }
                            break;
                        case "Mask/CircularGradient":
                            if (group.Number("Left") is not { } l || group.Number("Right") is not { } r
                                || group.Number("Top") is not { } t || group.Number("Bottom") is not { } b) break;
                            var (w, h) = aspect >= 1 ? (aspect, 1.0) : (1.0, 1 / aspect);   // picture size in units of its shorter side
                            shapes.Add(new LocalAdjustment(0, true)
                            {
                                X = (l + r) / 2, Y = (t + b) / 2,
                                RadiusX = Math.Max(0.005, Math.Abs(r - l) / 2 * w), RadiusY = Math.Max(0.005, Math.Abs(b - t) / 2 * h),
                                Rotation = group.Number("Angle") ?? 0,
                                Softness = Math.Max(0.005, (group.Number("Feather") ?? 0) / 100 * 0.25),
                            });
                            if (!group.Flag("Flipped")) invert = !invert;     // Lightroom's "flipped" is the usual inside-the-oval case
                            break;
                        default:
                            unread.Add(group.What.Length == 0 ? "mask" : group.What);
                            break;
                    }
                }
            if (shapes.Count == 0 || values.Count == 0) continue;
            foreach (var a in shapes)
            {
                if (found.Count >= LocalAdjustment.MaxCount) break;
                var made = new LocalAdjustment(found.Count + 1, a.Ellipse, a.Brush) { Invert = invert };
                made.Points.AddRange(a.Points);
                made.BrushSize = a.BrushSize; made.Flow = a.Flow;
                if (a.Ellipse) { made.X = a.X; made.Y = a.Y; made.RadiusX = a.RadiusX; made.RadiusY = a.RadiusY; made.Rotation = a.Rotation; made.Softness = a.Softness; }
                foreach (var kv in values) made.Values[kv.Key] = kv.Value;
                found.Add(made);
            }
        }
        return (found, unread.ToList());
    }
}
