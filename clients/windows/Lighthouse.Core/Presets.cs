using System.Text.Json.Nodes;

namespace Lighthouse.Core;

/// <summary>A saved style, shown as a preset. The engine names them as paths.</summary>
public sealed record Preset(string Name, string Title, string Group, bool BuiltIn)
{
    private const string Mark = "_l10n_";          // darktable marks translatable parts of built-in names
    public const int BuiltInShown = 40;            // camera styles run to hundreds; show a few until searched

    public static Preset Parse(string name)
    {
        var parts = name.Split('|');
        var builtIn = parts[0].StartsWith(Mark, StringComparison.Ordinal);
        parts = parts.Select(p => p.StartsWith(Mark, StringComparison.Ordinal) ? p[Mark.Length..] : p).ToArray();
        if (builtIn && parts.Length > 1 && parts[0].Equals("darktable", StringComparison.OrdinalIgnoreCase))
            parts = parts[1..];       // the engine's own top-level group; to the user it is just "built in"
        var title = parts[^1].Length > 0 ? parts[^1] : name;
        if (builtIn) title = char.ToUpperInvariant(title[0]) + title[1..];
        return new Preset(name, title, string.Join(" / ", parts[..^1]), builtIn);
    }

    /// <summary>Presets from list_styles' "styles" array.</summary>
    public static List<Preset> ParseList(JsonNode? styles) =>
        (styles as JsonArray ?? []).Select(s => s?["name"]?.GetValue<string>()).Where(n => !string.IsNullOrEmpty(n))
            .Select(n => Parse(n!)).ToList();

    public static List<Preset> Matching(IEnumerable<Preset> presets, string query = "")
    {
        var q = query.Trim().ToLowerInvariant();
        return presets.Where(p => q.Length == 0 || p.Title.ToLowerInvariant().Contains(q)
                                  || p.Group.ToLowerInvariant().Contains(q)).ToList();
    }

    /// <summary>The styles that copy a camera maker's look: hundreds, so a list folds them away.</summary>
    public static bool IsCamera(string heading) => heading.StartsWith("camera styles", StringComparison.OrdinalIgnoreCase);

    /// <summary>A built-in group's name as shown: "examples / spot color" is "Spot color".</summary>
    private static string HeadingFor(string group)
    {
        var name = group.StartsWith("examples / ", StringComparison.Ordinal) ? group["examples / ".Length..] : group;
        return name.Length > 0 ? char.ToUpperInvariant(name[0]) + name[1..] : "Built in";
    }

    /// <summary>The user's own first, then built-ins by group, the camera styles last.</summary>
    public static List<(string Heading, List<Preset> Items)> Sections(IEnumerable<Preset> presets, string query = "")
    {
        var shown = Matching(presets, query);
        var output = new List<(string, List<Preset>)>();
        var mine = shown.Where(p => !p.BuiltIn).ToList();
        if (mine.Count > 0) output.Add(("My presets", mine));
        var limit = query.Trim().Length == 0 ? BuiltInShown : 400;
        foreach (var g in shown.Where(p => p.BuiltIn).GroupBy(p => p.Group).OrderBy(g => IsCamera(g.Key)).ThenBy(g => g.Key != "looks").ThenBy(g => g.Key, StringComparer.Ordinal))
            output.Add((HeadingFor(g.Key), g.Take(limit).ToList()));
        return output;
    }

    /// <summary>
    /// The engine call that drops what a preset added. History before the preset had
    /// <paramref name="nBefore"/> entries. Render with history_end and a stack cuts the history back to
    /// that length; with an empty stack it changes nothing, so an image that had no edits is reset
    /// instead, and one with edits but nothing for the stack to say gets a neutral exposure entry.
    /// </summary>
    public static EngineCall RevertCall(int nBefore, JsonArray? stack)
    {
        if (nBefore <= 0) return new("reset_history", new());
        if (stack is null || stack.Count == 0)
            stack = [new JsonObject { ["operation"] = "exposure", ["enabled"] = true,
                                      ["fields"] = new JsonObject { ["exposure"] = 0.0 } }];
        return new("render", new() { ["width"] = 64, ["height"] = 64, ["history_end"] = nBefore, ["stack"] = stack });
    }
}
