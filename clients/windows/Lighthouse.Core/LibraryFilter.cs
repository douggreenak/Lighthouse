using System.Text.Json.Nodes;

namespace Lighthouse.Core;

/// <summary>The library filter and sort: what to ask the engine for, and how to order the answer.</summary>
public sealed record LibraryFilter(int Rating = 0, string? Color = null, bool Rejected = false, string Sort = "import", bool Unrated = false,
    string Text = "", bool Ascending = true, bool Flagged = false,
    bool Edited = false, string? Camera = null, string? Lens = null, string? Month = null)
{
    /// <summary>What the library can be narrowed by besides ratings and labels: the fields of a list_images answer.</summary>
    public static readonly (string Field, string Title)[] Facets = [("camera", "Camera"), ("lens", "Lens"), ("month", "Month taken")];

    /// <summary>What a saved filter keeps: only what differs from no filter at all. The same names as on Linux.</summary>
    public JsonObject Snapshot()
    {
        var o = new JsonObject();
        if (Rating > 0) o["rating"] = Rating;
        if (Color is not null) o["color"] = Color;
        if (Rejected) o["rejected"] = true;
        if (Text.Length > 0) o["text"] = Text;
        if (Camera is not null) o["camera"] = Camera;
        if (Lens is not null) o["lens"] = Lens;
        if (Month is not null) o["month"] = Month;
        if (Sort != "import") o["sort"] = Sort;
        return o;
    }

    /// <summary>The values of one of the Facets among the images, with how many have each; months newest first.</summary>
    public static List<(string Value, int Count)> Choices(IEnumerable<JsonNode> images, string field)
    {
        var found = images.Select(im => im[field]?.GetValue<string>()).Where(v => !string.IsNullOrEmpty(v))
                          .GroupBy(v => v!).Select(g => (Value: g.Key, Count: g.Count()));
        return (field == "month" ? found.OrderByDescending(c => c.Value, StringComparer.Ordinal)
                                 : found.OrderBy(c => c.Value, StringComparer.OrdinalIgnoreCase)).ToList();
    }

    public static readonly string[] Colors = ["red", "yellow", "green", "blue", "purple"];
    public static readonly (string Id, string Title)[] Sorts =
        [("import", "Import order"), ("taken", "Date taken"), ("edited", "Last edited"), ("name", "File name"), ("type", "File type"), ("rating", "Rating, best first"), ("label", "Color label"), ("sharp", "Sharpest first")];

    /// <summary>True when some photos may be hidden; sorting alone hides nothing.</summary>
    public bool Active => Rating > 0 || Color is not null || Rejected || Flagged || Edited || Unrated || Text.Trim().Length > 0
                          || Camera is not null || Lens is not null || Month is not null;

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

    /// <summary>The filmstrip's order: by the date taken, undated photos last; a burst within one tick by file name.</summary>
    public static IOrderedEnumerable<T> Filmstrip<T>(IEnumerable<T> photos, Func<T, long> taken, Func<T, string> name, Func<T, int> id) =>
        photos.OrderBy(p => taken(p) > 0 ? taken(p) : long.MaxValue)
              .ThenBy(p => name(p).ToLowerInvariant(), StringComparer.Ordinal).ThenBy(id);

    /// <summary>The images as list_images returned them, in the chosen order.</summary>
    public List<JsonNode> Order(IEnumerable<JsonNode> images)
    {
        var list = images.ToList();
        // cull mode: only photos with no decision yet (no stars, not rejected)
        if (Unrated) list = list.Where(im => (im["rating"]?.GetValue<int>() ?? 0) == 0 && !(im["rejected"]?.GetValue<bool>() ?? false)).ToList();
        // the sidebar's Edited quick filter
        if (Edited) list = list.Where(im => im["edited"]?.GetValue<bool>() ?? false).ToList();
        // part of the file name, any case
        if (Text.Trim() is { Length: > 0 } needle)
            list = list.Where(im => Path.GetFileName(im["path"]?.GetValue<string>() ?? "").Contains(needle, StringComparison.OrdinalIgnoreCase)).ToList();
        foreach (var (field, want) in new[] { ("camera", Camera), ("lens", Lens), ("month", Month) })
            if (want is not null) list = list.Where(im => im[field]?.GetValue<string>() == want).ToList();
        var sorted = Sorted(list);
        if (!Ascending) sorted.Reverse();
        return sorted;
    }

    /// <summary>File names as people count them: IMG_2 before IMG_10. Numbers are padded so that the rest of the
    /// comparison stays ordinary text order, as in filters.py on Linux.</summary>
    public static string NaturalKey(string name) =>
        System.Text.RegularExpressions.Regex.Replace(name.ToLowerInvariant(), @"\d+", m => m.Value.PadLeft(12, '0'));

    private List<JsonNode> Sorted(List<JsonNode> list)
    {
        switch (Sort)
        {
            case "label":
                // red before blue, unlabeled last
                return list.OrderBy(im => (im["color_labels"] as JsonArray ?? []).Select(l => Array.IndexOf(Colors, l?.GetValue<string>()?.ToLowerInvariant())).Where(i => i >= 0).DefaultIfEmpty(99).Min())
                           .ThenBy(Id).ToList();
            case "taken":     // oldest first, undated last
                return list.OrderBy(im => im["taken"]?.GetValue<long>() is { } t and > 0 ? t : long.MaxValue).ThenBy(Id).ToList();
            case "edited":    // the latest edit first, unedited photos last
                return list.OrderByDescending(im => im["changed"]?.GetValue<long>() ?? 0).ThenBy(Id).ToList();
            case "type":
                return list.OrderBy(im => Path.GetExtension(im["path"]?.GetValue<string>() ?? "").ToLowerInvariant(), StringComparer.Ordinal)
                           .ThenBy(im => NaturalKey(Path.GetFileName(im["path"]?.GetValue<string>() ?? "")), StringComparer.Ordinal).ThenBy(Id).ToList();
            case "name":
                return list.OrderBy(im => NaturalKey(Path.GetFileName(im["path"]?.GetValue<string>() ?? "")),
                                    StringComparer.Ordinal).ThenBy(Id).ToList();
            case "rating":
                // a rejected photo goes last whatever stars it kept
                return list.OrderBy(im => im["rejected"]?.GetValue<bool>() ?? false)
                           .ThenByDescending(im => im["rating"]?.GetValue<int>() ?? 0).ThenBy(Id).ToList();
            case "sharp":     // measured by the engine and put in each answer before this; unmeasured and rejected last
                return list.OrderBy(im => im["rejected"]?.GetValue<bool>() ?? false)
                           .ThenByDescending(im => im["sharpness"]?.GetValue<double>() ?? -1).ThenBy(Id).ToList();
            default:
                return Stacks.ImportOrder(list);
        }
    }
}
