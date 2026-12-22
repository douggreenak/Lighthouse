using System.Text.Json;
using System.Text.Json.Nodes;

namespace Lighthouse.Core;

/// <summary>One setting of an HDR merge or a panorama, as the engine's merge_images takes it (the Linux window's table).</summary>
public sealed record MergeField(string Key, string Label, string Help, double Low, double High, double Step, double Initial, bool IsSwitch);

public static class MergeSettings
{
    private static readonly MergeField Quality = new("quality", "JPEG quality", "Higher is a bigger file", 50, 100, 1, 95, false);

    public static IReadOnlyList<MergeField> Fields(string mode) => mode == "hdr"
        ? [
            new("align", "Line the photos up", "Corrects the small shifts of shots taken without a tripod", 0, 1, 1, 1, true),
            new("contrast", "Detail", "How much sharp, detailed areas count when choosing between the exposures", 0, 2, 0.1, 1, false),
            new("saturation", "Color", "How much rich colors count", 0, 2, 0.1, 1, false),
            new("exposure", "Well exposed", "How much areas that are neither too dark nor too bright count", 0, 2, 0.1, 0, false),
            Quality,
        ]
        : [
            new("confidence", "Join eagerness", "Lower joins photos even when they have little in common; higher is stricter", 0.1, 1, 0.05, 0.6, false),
            new("crop", "Crop the ragged edge", "Cuts away the empty corners the stitching leaves", 0, 1, 1, 1, true),
            new("scans", "Flat subject", "For a map, a document or a wall photographed in pieces, rather than a view seen by turning around", 0, 1, 1, 0, true),
            Quality,
        ];

    public static Dictionary<string, double> Defaults(string mode) => Fields(mode).ToDictionary(f => f.Key, f => f.Initial);

    /// <summary>The settings to send: the defaults with `stored` over them, kept inside each field's range.</summary>
    public static Dictionary<string, double> Merged(string mode, IReadOnlyDictionary<string, double>? stored)
    {
        var o = Defaults(mode);
        foreach (var f in Fields(mode))
            if (stored is not null && stored.TryGetValue(f.Key, out var v)) o[f.Key] = Math.Min(f.High, Math.Max(f.Low, v));
        return o;
    }

    public static JsonObject ToJson(IReadOnlyDictionary<string, double> settings)
    {
        var o = new JsonObject();
        foreach (var (k, v) in settings) o[k] = v;
        return o;
    }
}

/// <summary>The engine's get_merge: how a merged photo was made.</summary>
public sealed record MergeRecord(string Mode, IReadOnlyDictionary<string, double> Settings, bool HideSources, int Sources, int Present)
{
    public bool CanRedo => Sources > 0 && Present == Sources;

    public static MergeRecord? Parse(string text)
    {
        try
        {
            if (JsonNode.Parse(text) is not JsonObject o || o["mode"]?.GetValue<string>() is not { } mode) return null;
            var settings = new Dictionary<string, double>();
            if (o["settings"] is JsonObject s)
                foreach (var (k, v) in s)
                    if (v is JsonValue jv && jv.TryGetValue<double>(out var d)) settings[k] = d;
            var src = (o["sources"] as JsonArray)?.OfType<JsonObject>().ToList() ?? [];
            return new MergeRecord(mode, settings, o["hide_sources"]?.GetValue<bool>() ?? false, src.Count,
                src.Count(x => x["present"]?.GetValue<bool>() ?? false));
        }
        catch (Exception ex) when (ex is JsonException or InvalidOperationException or FormatException) { return null; }
    }
}
