using System.Text.Json.Nodes;

namespace Lighthouse.Core;

/// <summary>What a photo says about its rating, as far as culling cares.</summary>
public sealed record PhotoState(int ImgId, int Rating, bool Rejected, IReadOnlyList<string> Labels, bool Flagged = false);

/// <summary>An engine call: a tool and its arguments.</summary>
public sealed record EngineCall(string Tool, JsonObject Arguments);

public abstract record CullAction
{
    public sealed record Rating(int Stars) : CullAction;
    public sealed record Reject : CullAction;
    /// <summary>The pick flag, a tag: all flagged means take it off, otherwise flag them all.</summary>
    public sealed record Flag : CullAction;
    public sealed record Label(string Color) : CullAction;
}

/// <summary>
/// Rating, rejecting and color labels: which key does what, and what to tell the engine.
/// The engine's semantics: rejecting sets a flag and keeps the stars, doing it twice changes
/// nothing, setting stars clears the flag, and a color label toggles per photo.
/// Same rules as clients/linux/lighthouse_gtk/culling.py.
/// </summary>
public static class Culling
{
    /// <summary>The pick flag is a tag, so it travels with the XMP sidecar.</summary>
    public const string FlagTag = "Lighthouse|Flagged";

    public static readonly IReadOnlyDictionary<char, string> LabelKeys = new Dictionary<char, string>
    {
        ['6'] = "red", ['7'] = "yellow", ['8'] = "green", ['9'] = "blue",   // as in Lightroom
    };

    /// <summary>The action a typed character stands for, or null.</summary>
    public static CullAction? ActionFor(char c)
    {
        if (c is >= '0' and <= '5') return new CullAction.Rating(c - '0');
        if (c is 'x' or 'X') return new CullAction.Reject();
        if (c is 'p' or 'P') return new CullAction.Flag();
        return LabelKeys.TryGetValue(c, out var color) ? new CullAction.Label(color) : null;
    }

    private static JsonArray Ids(IEnumerable<int> ids) => new(ids.Select(i => (JsonNode)JsonValue.Create(i)!).ToArray());

    /// <summary>
    /// What to do for <paramref name="action"/> on <paramref name="photos"/>: the engine calls, and
    /// what each photo looks like once they have run, so the grid can show it at once.
    /// </summary>
    public static (List<EngineCall> Calls, Dictionary<int, PhotoState> After) Plan(
        IReadOnlyList<PhotoState> photos, CullAction action)
    {
        var calls = new List<EngineCall>();
        var after = new Dictionary<int, PhotoState>();
        switch (action)
        {
            case CullAction.Rating r:
                calls.Add(new("set_rating", new() { ["imgids"] = Ids(photos.Select(p => p.ImgId)), ["rating"] = r.Stars }));
                foreach (var p in photos) after[p.ImgId] = p with { Rating = r.Stars, Rejected = false };
                break;
            case CullAction.Reject:
                if (photos.All(p => p.Rejected))
                {
                    // un-reject: the engine only does that by setting stars, so give each photo back the stars it kept
                    foreach (var g in photos.GroupBy(p => p.Rating).OrderBy(g => g.Key))
                        calls.Add(new("set_rating", new() { ["imgids"] = Ids(g.Select(p => p.ImgId)), ["rating"] = Math.Max(g.Key, 0) }));
                    foreach (var p in photos) after[p.ImgId] = p with { Rejected = false };
                }
                else
                {
                    var todo = photos.Where(p => !p.Rejected).Select(p => p.ImgId);
                    calls.Add(new("set_rating", new() { ["imgids"] = Ids(todo), ["reject"] = true }));
                    foreach (var p in photos) after[p.ImgId] = p with { Rejected = true };
                }
                break;
            case CullAction.Flag:
            {
                var off = photos.All(p => p.Flagged);
                calls.Add(new("tag_images", new() { ["imgids"] = Ids(photos.Select(p => p.ImgId)), ["tags"] = new JsonArray(FlagTag), ["remove"] = off }));
                foreach (var p in photos) after[p.ImgId] = p with { Flagged = !off };
                break;
            }
            case CullAction.Label l:
                calls.Add(new("set_color_label", new() { ["imgids"] = Ids(photos.Select(p => p.ImgId)), ["color"] = l.Color, ["toggle"] = true }));
                foreach (var p in photos)
                {
                    var labels = p.Labels.ToList();
                    if (!labels.Remove(l.Color)) labels.Add(l.Color);
                    after[p.ImgId] = p with { Labels = labels };
                }
                break;
        }
        return (calls, after);
    }

    /// <summary>Engine calls that put photos back as they were. Each item is a photo as it was and as it is now. Stars are set
    /// first, because setting stars clears the reject flag, then the flag, then the labels.</summary>
    public static List<EngineCall> UndoCalls(IEnumerable<(PhotoState Old, PhotoState Now)> items)
    {
        var list = items.ToList();
        var calls = new List<EngineCall>();
        foreach (var g in list.Where(i => i.Old.Rating != i.Now.Rating || i.Old.Rejected != i.Now.Rejected)
                     .GroupBy(i => (Stars: Math.Max(i.Old.Rating, 0), i.Old.Rejected)).OrderBy(g => g.Key.Stars).ThenBy(g => g.Key.Rejected))
        {
            calls.Add(new("set_rating", new() { ["imgids"] = Ids(g.Select(i => i.Old.ImgId)), ["rating"] = g.Key.Stars }));
            if (g.Key.Rejected) calls.Add(new("set_rating", new() { ["imgids"] = Ids(g.Select(i => i.Old.ImgId)), ["reject"] = true }));
        }
        foreach (var want in new[] { true, false })
        {
            var ids = list.Where(i => i.Old.Flagged != i.Now.Flagged && i.Old.Flagged == want).Select(i => i.Old.ImgId).ToList();
            if (ids.Count > 0) calls.Add(new("tag_images", new() { ["imgids"] = Ids(ids), ["tags"] = new JsonArray(FlagTag), ["remove"] = !want }));
        }
        var colors = new SortedDictionary<string, List<int>>(StringComparer.Ordinal);
        foreach (var (o, n) in list)
            foreach (var c in o.Labels.Except(n.Labels).Concat(n.Labels.Except(o.Labels)))
                (colors.TryGetValue(c, out var l) ? l : colors[c] = []).Add(o.ImgId);
        foreach (var (c, ids) in colors)
            calls.Add(new("set_color_label", new() { ["imgids"] = Ids(ids), ["color"] = c, ["toggle"] = true }));
        return calls;
    }
}
