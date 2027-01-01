using System.Text.Json.Nodes;

namespace Lighthouse.Core;

public static class ExportOptions
{
    public static readonly (string Title, string Id, bool Lossy)[] Formats =
        [("JPEG", "jpeg", true), ("PNG", "png", false), ("TIFF", "tiff", false), ("WebP", "webp", true), ("JPEG XL", "jxl", true), ("AVIF", "avif", true)];
    /// <summary>The formats that can be written in HDR.</summary>
    public static bool CanBeHdr(string format) => format is "jxl" or "avif";
    public static readonly (string Title, int LongEdge)[] Sizes =
        [("Original size", 0), ("3840 px", 3840), ("2560 px", 2560), ("1920 px", 1920), ("1080 px", 1080)];

    public static readonly (string Title, string Value)[] ColorSpaces =
        [("sRGB", ""), ("Adobe RGB", "adobe_rgb"), ("Display P3", "p3"), ("ProPhoto RGB", "prophoto")];
    public static readonly (string Title, string Value)[] SharpenFor =
        [("Off", ""), ("Screen", "screen"), ("Matte paper", "matte"), ("Glossy paper", "glossy")];
    public static readonly (string Title, string Value)[] Positions =
        [("Bottom right", "8"), ("Bottom left", "6"), ("Center", "4"), ("Top right", "2"), ("Top left", "0")];

    /// <summary>The choices under "More options", holding only what was chosen.</summary>
    public static JsonObject More(string names, string space, string sharpen, string watermark, string position, int maxKb, bool hdr = false)
    {
        var more = new JsonObject();
        if (names.Length > 0) more["name_template"] = names;
        if (space.Length > 0) more["color_space"] = space;
        if (sharpen.Length > 0) more["sharpen_for"] = sharpen;
        if (watermark.Length > 0) { more["watermark"] = watermark; more["watermark_position"] = int.Parse(position); }
        if (maxKb > 0) more["max_kb"] = maxKb;
        if (hdr) more["hdr"] = true;
        return more;
    }

    /// <summary>Put the choices under "More options" into a request.</summary>
    public static void Add(JsonObject args, JsonObject? more)
    {
        foreach (var (key, value) in more ?? new JsonObject()) args[key] = value?.DeepClone();
    }

    /// <summary>The export_images arguments for the chosen options.</summary>
    public static JsonObject Arguments(IEnumerable<int> imgids, string folder, string format, int? quality, int longEdge)
    {
        var args = new JsonObject
        {
            ["imgids"] = new JsonArray(imgids.Select(i => (JsonNode)JsonValue.Create(i)!).ToArray()),
            ["out_dir"] = folder, ["format"] = format,
        };
        if (quality is { } q) args["quality"] = q;
        if (longEdge > 0) { args["width"] = longEdge; args["height"] = longEdge; }   // a bounding box, so the long edge
        return args;
    }
}
