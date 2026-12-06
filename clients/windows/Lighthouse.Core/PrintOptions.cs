using System.Text.Json.Nodes;

namespace Lighthouse.Core;

public static class PrintOptions
{
    /// <summary>The long edge of the print file, in pixels: sharp at 300 dpi on a 12 x 18 inch sheet.</summary>
    public const int LongEdge = 5400;

    /// <summary>The export_images arguments that develop one photo into a JPEG to print.</summary>
    public static JsonObject Arguments(int imgid, string outPath) => new()
    {
        ["input"] = new JsonObject { ["imgid"] = imgid },
        ["out_path"] = outPath, ["format"] = "jpeg", ["quality"] = 95,
        ["width"] = LongEdge, ["height"] = LongEdge, ["high_quality"] = true,
    };

    /// <summary>A name for the temporary print file that is safe on disk.</summary>
    public static string FileName(int imgid) => $"lighthouse-print-{imgid}.jpg";
}
