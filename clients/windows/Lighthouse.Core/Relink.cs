using System.Text.Json;
using System.Text.Json.Nodes;

namespace Lighthouse.Core;

/// <summary>A film roll (an imported folder) as list_film_rolls reports it.</summary>
public sealed record RollInfo(int Id, string Name, string Folder, int Images, bool InProject)
{
    public static List<RollInfo> Parse(string text)
    {
        try
        {
            return (JsonNode.Parse(text) as JsonArray ?? []).OfType<JsonObject>()
                .Select(o => new RollInfo(o["film_roll"]?.GetValue<int>() ?? 0, o["name"]?.GetValue<string>() ?? "", o["folder"]?.GetValue<string>() ?? "",
                    o["images"]?.GetValue<int>() ?? 0, o["in_project"]?.GetValue<bool>() ?? false)).ToList();
        }
        catch (Exception ex) when (ex is JsonException or InvalidOperationException or FormatException) { return []; }
    }

    /// <summary>The name of the last folder in a path from any system (a Mac path read on Windows has slashes).</summary>
    public static string LastPart(string folder) =>
        folder.Split(['/', '\\'], StringSplitOptions.RemoveEmptyEntries).LastOrDefault() ?? "";

    public string Title => Name.Length > 0 ? Name : LastPart(Folder);

    /// <summary>The rolls with photos whose folder cannot be found. Looks at the disk: run it off the UI thread, a folder on a
    /// share that is away can take a while to answer.</summary>
    public static List<RollInfo> Missing(IEnumerable<RollInfo> rolls, Func<string, bool>? isFolder = null)
    {
        isFolder ??= Directory.Exists;
        return rolls.Where(r => r.Images > 0 && !r.InProject && !isFolder(r.Folder)).ToList();
    }

    /// <summary>Where a missing folder may be inside `parent`: a folder of its own name there, or `parent` itself.</summary>
    public static List<string> Candidates(RollInfo roll, string parent)
    {
        var name = LastPart(roll.Folder);
        return name.Length == 0 ? [parent] : [Path.Combine(parent, name), parent];
    }
}
