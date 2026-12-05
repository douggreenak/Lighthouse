using System.Text.Json.Nodes;

namespace Lighthouse.Core;

/// <summary>Copy the edits of one photo and paste them onto others (Lightroom's copy/paste settings).</summary>
public static class Settings
{
    /// <summary>The engine adds these on its own, or they belong to one photo, so they are never copied.</summary>
    public static readonly HashSet<string> NotCopied =
    [
        "colorin", "colorout", "gamma", "flip", "rawprepare", "demosaic", "highlights",
        "finalscale", "dither", "temperature", "lens", "mask_manager",
    ];

    /// <summary>The latest settings of each module in a get_history result, as a stack. Only plain
    /// number and text settings travel; a preset carries anything else.</summary>
    public static JsonArray StackFromHistory(JsonNode? history)
    {
        var last = new SortedDictionary<string, JsonNode>(StringComparer.Ordinal);
        foreach (var item in history as JsonArray ?? [])
        {
            var op = item?["operation"]?.GetValue<string>();
            if (string.IsNullOrEmpty(op) || NotCopied.Contains(op)) continue;
            if ((item!["multi_priority"]?.GetValue<int>() ?? 0) != 0) continue;
            if ((item["multi_name"]?.GetValue<string>() ?? "").StartsWith("_builtin", StringComparison.Ordinal)) continue;
            last[op] = item;
        }
        var stack = new JsonArray();
        foreach (var (op, item) in last)
        {
            if (item["fields"] is not JsonObject fields) continue;
            if (!fields.All(kv => kv.Value is JsonValue)) continue;
            stack.Add(new JsonObject
            {
                ["operation"] = op,
                ["params"] = fields.DeepClone(),
                ["enabled"] = item["enabled"]?.GetValue<bool>() ?? true,
            });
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
