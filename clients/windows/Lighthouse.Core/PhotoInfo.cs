using System.Globalization;
using System.Text.Json.Nodes;

namespace Lighthouse.Core;

/// <summary>The lines of the photo-info overlay from an engine get_metadata answer: the file, the size, the camera, the
/// exposure and when it was taken. Fields the file does not have (zeros, empty text) are left out. The same lines as
/// info_lines in clients/linux/lighthouse_gtk/app_text.py.</summary>
public static class PhotoInfo
{
    public static List<string> Lines(JsonNode? meta)
    {
        var cam = meta?["camera"] as JsonObject;
        var exif = meta?["exif"] as JsonObject;
        var dim = meta?["dimensions"] as JsonObject;
        var lines = new List<string> { Text(meta?["filename"]) };
        int w = Int(dim?["width"]), h = Int(dim?["height"]);
        if (w > 0 && h > 0) lines.Add(string.Create(CultureInfo.InvariantCulture, $"{w} × {h} px ({w * (double)h / 1e6:0.0} MP)"));
        string maker = Text(cam?["maker"]), model = Text(cam?["model"]);
        var body = string.Join(" ", new[] { maker, model }.Where(x => x.Length > 0));
        var m = maker.Split(' ', StringSplitOptions.RemoveEmptyEntries);
        var d = model.Split(' ', StringSplitOptions.RemoveEmptyEntries);
        if (m.Length > 0 && d.Length > 0 && string.Equals(m[0], d[0], StringComparison.OrdinalIgnoreCase)) body = string.Join(" ", d);   // the model already starts with the make
        if (body.Length > 0) lines.Add(body);
        if (Text(cam?["lens"]) is { Length: > 0 } lens) lines.Add(lens);
        lines.Add(Shot(meta));
        var when = Text(exif?["datetime_taken"]);
        if (when.Length >= 19 && !when.StartsWith("0000")) lines.Add(when[..4] + "-" + when[5..7] + "-" + when[8..19]);
        return lines.Where(l => l.Length > 0).ToList();
    }

    /// <summary>How the photo was taken in a few words: shutter, aperture, focal length, ISO. Empty when the file does not say.</summary>
    public static string Shot(JsonNode? meta)
    {
        var exif = meta?["exif"] as JsonObject;
        var shot = new List<string>();
        var t = Num(exif?["exposure"]);
        if (t > 0) shot.Add(t < 0.5 ? string.Create(CultureInfo.InvariantCulture, $"1/{(int)Math.Round(1 / t)} s") : string.Create(CultureInfo.InvariantCulture, $"{Math.Round(t, 1):0.#} s"));
        if (Num(exif?["aperture"]) is > 0 and var f) shot.Add(string.Create(CultureInfo.InvariantCulture, $"f/{Math.Round(f, 1):0.#}"));
        if (Num(exif?["focal_length"]) is > 0 and var mm) shot.Add(string.Create(CultureInfo.InvariantCulture, $"{Math.Round(mm):0} mm"));
        if (Num(exif?["iso"]) is > 0 and var iso) shot.Add($"ISO {(int)Math.Round(iso)}");
        return string.Join("  ·  ", shot);
    }

    private static string Text(JsonNode? n) { try { return n?.GetValue<string>() ?? ""; } catch (InvalidOperationException) { return ""; } }
    private static double Num(JsonNode? n) { try { return n?.GetValue<double>() ?? 0; } catch (Exception e) when (e is InvalidOperationException or FormatException) { return 0; } }
    private static int Int(JsonNode? n) => (int)Num(n);
}
