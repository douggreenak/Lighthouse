using System.Text.Json.Nodes;

namespace Lighthouse.Core;

/// <summary>The library filter and sort: what to ask the engine for, and how to order the answer.</summary>
public sealed record LibraryFilter(int Rating = 0, string? Color = null, bool Rejected = false, string Sort = "import", bool Unrated = false,
    string Text = "", bool Ascending = true, bool Flagged = false)
{
    public static readonly string[] Colors = ["red", "yellow", "green", "blue", "purple"];
    public static readonly (string Id, string Title)[] Sorts =
        [("import", "Import order"), ("name", "File name"), ("rating", "Rating, best first"), ("label", "Color label")];

    /// <summary>True when some photos may be hidden; sorting alone hides nothing.</summary>
    public bool Active => Rating > 0 || Color is not null || Rejected || Flagged || Unrated || Text.Trim().Length > 0;

    /// <summary>Arguments for the engine's list_images.</summary>
    public JsonObject Query(int? filmRoll = null, string? tag = null)
    {
        var q = new JsonObject();
        if (filmRoll is { } roll) q["film_roll"] = roll;
        if (!string.IsNullOrEmpty(tag)) q["tag"] = tag;
        if (Rating > 0) q["rating"] = Rating;
        if (Color is not null) q["color"] = Color;
        if (Rejected) q["rejected"] = true;
        if (Flagged) q["tag"] = Culling.FlagTag;
        return q;
    }

    private static int Id(JsonNode im) => im["imgid"]!.GetValue<int>();

    /// <summary>The images as list_images returned them, in the chosen order.</summary>
    public List<JsonNode> Order(IEnumerable<JsonNode> images)
    {
        var list = images.ToList();
        // cull mode: only photos with no decision yet (no stars, not rejected)
        if (Unrated) list = list.Where(im => (im["rating"]?.GetValue<int>() ?? 0) == 0 && !(im["rejected"]?.GetValue<bool>() ?? false)).ToList();
        // part of the file name, any case
        if (Text.Trim() is { Length: > 0 } needle)
            list = list.Where(im => Path.GetFileName(im["path"]?.GetValue<string>() ?? "").Contains(needle, StringComparison.OrdinalIgnoreCase)).ToList();
        var sorted = Sorted(list);
        if (!Ascending) sorted.Reverse();
        return sorted;
    }

    private List<JsonNode> Sorted(List<JsonNode> list)
    {
        switch (Sort)
        {
            case "label":
                // red before blue, unlabeled last
                return list.OrderBy(im => (im["color_labels"] as JsonArray ?? []).Select(l => Array.IndexOf(Colors, l?.GetValue<string>()?.ToLowerInvariant())).Where(i => i >= 0).DefaultIfEmpty(99).Min())
                           .ThenBy(Id).ToList();
            case "name":
                return list.OrderBy(im => Path.GetFileName(im["path"]?.GetValue<string>() ?? "").ToLowerInvariant(),
                                    StringComparer.Ordinal).ThenBy(Id).ToList();
            case "rating":
                // a rejected photo goes last whatever stars it kept
                return list.OrderBy(im => im["rejected"]?.GetValue<bool>() ?? false)
                           .ThenByDescending(im => im["rating"]?.GetValue<int>() ?? 0).ThenBy(Id).ToList();
            default:
                return list.OrderBy(Id).ToList();
        }
    }
}
