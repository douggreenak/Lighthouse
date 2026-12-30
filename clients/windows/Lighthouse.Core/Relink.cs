using System.Text.Json;
using System.Text.Json.Nodes;

namespace Lighthouse.Core;

/// <summary>A film roll (an imported folder) as list_film_rolls reports it.</summary>
public sealed record RollInfo(int Id, string Name, string Folder, int Images, bool InProject, int Depth = 0)
{
    public static List<RollInfo> Parse(string text)
    {
        try
        {
            return (JsonNode.Parse(text) as JsonArray ?? []).OfType<JsonObject>()
                .Select(o => new RollInfo(o["film_roll"]?.GetValue<int>() ?? 0, o["name"]?.GetValue<string>() ?? "", o["folder"]?.GetValue<string>() ?? "",
                    o["images"]?.GetValue<int>() ?? 0, o["in_project"]?.GetValue<bool>() ?? false, o["depth"]?.GetValue<int>() ?? 0)).ToList();
        }
        catch (Exception ex) when (ex is JsonException or InvalidOperationException or FormatException) { return []; }
    }

    /// <summary>The name of the last folder in a path from any system (a Mac path read on Windows has slashes).</summary>
    public static string LastPart(string folder) =>
        folder.Split(['/', '\\'], StringSplitOptions.RemoveEmptyEntries).LastOrDefault() ?? "";

    public string Title => Name.Length > 0 ? Name : LastPart(Folder);

    /// <summary>Where a missing folder may be inside `parent`: a folder of its own name there, or `parent` itself.</summary>
    public static List<string> Candidates(RollInfo roll, string parent)
    {
        var name = LastPart(roll.Folder);
        return name.Length == 0 ? [parent] : [Path.Combine(parent, name), parent];
    }
}

/// <summary>How one folder of photos is, as the engine's folder_status says: "ok", "missing" (moved or deleted) or
/// "offline" (its share or drive is away).</summary>
public sealed record FolderStatus(int Id, string Folder, string State)
{
    public static List<FolderStatus>? Parse(string text)
    {
        try
        {
            return (JsonNode.Parse(text) as JsonArray)?.OfType<JsonObject>()
                .Select(o => new FolderStatus(o["film_roll"]?.GetValue<int>() ?? 0, o["folder"]?.GetValue<string>() ?? "",
                    o["state"]?.GetValue<string>() ?? "ok")).ToList();
        }
        catch (Exception ex) when (ex is JsonException or InvalidOperationException or FormatException) { return null; }
    }

    /// <summary>The banner's sentence, or "" when every folder is there.</summary>
    public static string Summary(IReadOnlyList<FolderStatus> rows)
    {
        static string Name(FolderStatus r) => RollInfo.LastPart(r.Folder) is { Length: > 0 } n ? n : r.Folder;
        var away = rows.Where(r => r.State == "offline").Select(Name).ToList();
        var gone = rows.Where(r => r.State == "missing").ToList();
        if (away.Count > 0)
        {
            var names = string.Join(", ", away.Take(3)) + (away.Count > 3 ? $" and {away.Count - 3} more" : "");
            return $"Network share or drive disconnected ({names}). Ratings and flags still work, and edits are saved and applied when it is back.";
        }
        if (gone.Count == 1) return $"The photos in {Name(gone[0])} were moved or deleted.";
        return gone.Count == 0 ? "" : $"{gone.Count} folders of photos were moved or deleted.";
    }
}
