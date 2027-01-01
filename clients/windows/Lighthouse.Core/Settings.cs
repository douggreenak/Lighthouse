using System.Text.Json.Nodes;

namespace Lighthouse.Core;

/// <summary>Copy the edits of one photo and paste them onto others (Lightroom's copy/paste settings).</summary>
public static class Settings
{
    /// <summary>The engine adds these on its own, or they belong to one photo, so they are never copied.</summary>
    public static readonly HashSet<string> NotCopied =
    [
        "colorin", "colorout", "gamma", "flip", "rawprepare", "demosaic", "highlights",
        "finalscale", "dither", "temperature", "lens", "mask_manager", "lighthousefill",
    ];

    /// <summary>The red, green and blue tone curves live in an instance of their own.</summary>
    private const int ChannelCurves = 7;

    /// <summary>The latest settings of each module in a get_history result, as a stack. Plain number and text
    /// settings travel, and the tone curves. A module that also holds a list of points or shapes the engine does
    /// not report ("partial": spot removal, the darktable curves) is left out.</summary>
    public static JsonArray StackFromHistory(JsonNode? history)
    {
        var last = new SortedDictionary<(string Op, int Instance), JsonNode>(Comparer<(string Op, int Instance)>.Create(
            (a, b) => string.CompareOrdinal(a.Op, b.Op) is var c && c != 0 ? c : a.Instance.CompareTo(b.Instance)));
        foreach (var item in history as JsonArray ?? [])
        {
            var op = item?["operation"]?.GetValue<string>();
            if (string.IsNullOrEmpty(op) || NotCopied.Contains(op)) continue;
            var instance = item!["multi_priority"]?.GetValue<int>() ?? 0;
            if (instance != 0 && !(op == "rgbcurve" && instance == ChannelCurves)) continue;
            if ((item["multi_name"]?.GetValue<string>() ?? "").StartsWith("_builtin", StringComparison.Ordinal)) continue;
            last[(op, instance)] = item;
        }
        var stack = new JsonArray();
        foreach (var ((op, instance), item) in last)
        {
            var entry = new JsonObject { ["operation"] = op, ["enabled"] = item["enabled"]?.GetValue<bool>() ?? true };
            if (item["partial"]?.GetValue<bool>() == true)
            {
                if (item["curves"] is not JsonArray { Count: > 0 } curves) continue;
                entry["params"] = new JsonObject();
                entry["curve"] = curves.DeepClone();
            }
            else
            {
                if (item["fields"] is not JsonObject fields || !fields.All(kv => kv.Value is JsonValue)) continue;
                entry["params"] = fields.DeepClone();
            }
            if (instance != 0)
            {
                entry["multi_priority"] = instance;
                entry["create"] = true;
            }
            stack.Add(entry);
        }
        return stack;
    }

    /// <summary>The engine modules whose sliders sit in a develop panel section. Pasting a section applies whole
    /// modules, so a module that feeds sliders in two sections (color balance rgb) comes along with either.</summary>
    public static HashSet<string> SectionOps(DevSection section) => section.Params.Select(p => p.Op).ToHashSet();

    public static JsonArray Only(JsonArray stack, ISet<string> ops)
    {
        var kept = new JsonArray();
        foreach (var e in stack) if (ops.Contains(e!["operation"]!.GetValue<string>())) kept.Add(e.DeepClone());
        return kept;
    }

    public static string Describe(int n, string name) =>
        n == 0 ? $"{name} has no edits to copy" : $"Copied {n} edit{(n == 1 ? "" : "s")} from {name}";
}
