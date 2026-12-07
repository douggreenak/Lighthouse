using System.Text.Json.Nodes;

namespace Lighthouse.Core;

public static class ExportOptions
{
    public static readonly (string Title, string Id, bool Lossy)[] Formats =
        [("JPEG", "jpeg", true), ("PNG", "png", false), ("TIFF", "tiff", false), ("WebP", "webp", true), ("JPEG XL", "jxl", true)];
    public static readonly (string Title, int LongEdge)[] Sizes =
        [("Original size", 0), ("3840 px", 3840), ("2560 px", 2560), ("1920 px", 1920), ("1080 px", 1080)];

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
