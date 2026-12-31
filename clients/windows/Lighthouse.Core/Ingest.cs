using System.Text.Json.Nodes;

namespace Lighthouse.Core;

/// <summary>Import with options: copy from a card or folder, rename, keep a second copy, apply a preset and
/// keywords. The engine's ingest_images does the work; the other clients build the same arguments.</summary>
public static class Ingest
{
    public const string DefaultRename = "{date}/{date}_{seq}_{name}.{ext}";

    /// <summary>The ingest_images arguments; keywords are comma separated.</summary>
    public static JsonObject Arguments(string source, string destination, string rename, string backup, string style, string keywords,
                                       IReadOnlyList<string>? paths = null, bool move = false)
    {
        // the photos picked by hand, else everything in the folder
        var args = paths is null
            ? new JsonObject { ["folder"] = source, ["recursive"] = true, ["destination"] = destination }
            : new JsonObject { ["paths"] = new JsonArray(paths.Select(p => (JsonNode)JsonValue.Create(p)!).ToArray()), ["destination"] = destination };
        if (rename.Trim().Length > 0) args["rename"] = rename.Trim();
        if (backup.Length > 0) args["backup"] = backup;
        if (style.Length > 0) args["style"] = style;
        if (move) args["move"] = true;
        var words = keywords.Split(',').Select(w => w.Trim()).Where(w => w.Length > 0).ToList();
        if (words.Count > 0) args["keywords"] = new JsonArray(words.Select(w => (JsonNode)JsonValue.Create(w)!).ToArray());
        return args;
    }

    /// <summary>One line for the message after an ingest.</summary>
    public static string Summary(JsonNode? result)
    {
        var imported = result?["import"]?["imported"]?.GetValue<int>() ?? 0;
        var text = $"Imported {imported} new photo{(imported == 1 ? "" : "s")}";
        if ((result?["import"]?["failed"]?.GetValue<int>() ?? 0) is > 0 and var bad) text += $", {bad} could not be imported";
        if ((result?["already_in_library"]?.GetValue<int>() ?? 0) is > 0 and var known) text += $", {known} skipped as already in the library";
        if ((result?["already_in_destination"]?.GetValue<int>() ?? 0) is > 0 and var have) text += $", {have} already there";
        if ((result?["backed_up"]?.GetValue<int>() ?? 0) is > 0 and var bak) text += $", {bak} backed up";
        if (result?["moved"]?.GetValue<int>() is { } moved) text += $", {moved} original{(moved == 1 ? "" : "s")} removed";
        return text;
    }

    /// <summary>What a plain import did, in a sentence.</summary>
    public static string ImportWords(JsonNode? result)
    {
        int Of(string key) => result?[key]?.GetValue<int>() ?? 0;
        int fresh = Of("imported"), have = Of("already"), bad = Of("failed");
        var parts = new List<string>();
        if (fresh > 0) parts.Add($"{fresh} photo{(fresh == 1 ? "" : "s")} imported");
        if (have > 0) parts.Add(fresh > 0 || bad > 0 ? $"{have} already here" : have > 1 ? "These photos are already here" : "This photo is already here");
        if (bad > 0) parts.Add($"{bad} could not be read");
        return parts.Count == 0 ? "No photos found there" : string.Join(", ", parts);
    }
}
