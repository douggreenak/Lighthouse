using System.Text.Json.Nodes;

namespace Lighthouse.Core;

/// <summary>Stacks: photos shown as one in the grid until the stack is opened.</summary>
public static class Stacks
{
    /// <summary>`images` (list_images answers) with closed stacks cut down to one photo each, and how many each such photo
    /// stands for. The top photo stands for its stack, or the first one listed when the view leaves the top out.</summary>
    public static (List<JsonNode> Shown, Dictionary<int, int> Counts) Collapse(IReadOnlyList<JsonNode> images, IReadOnlySet<int> opened)
    {
        static int Id(JsonNode n) => n["imgid"]!.GetValue<int>();
        static int Top(JsonNode n) => n["stack"]?.GetValue<int>() ?? 0;
        var faces = new Dictionary<int, int>();
        var counts = new Dictionary<int, int>();
        foreach (var g in images.Where(i => Top(i) > 0).GroupBy(Top))
        {
            var ids = g.Select(Id).ToList();
            if (ids.Count < 2) continue;
            faces[g.Key] = ids.Contains(g.Key) ? g.Key : ids[0];
            counts[faces[g.Key]] = ids.Count;
        }
        var shown = images.Where(i => !faces.TryGetValue(Top(i), out var face) || opened.Contains(Top(i)) || face == Id(i)).ToList();
        return (shown, counts);
    }

    /// <summary>The photos as they came in, a stack where its first photo did: a copy made later is beside its original.</summary>
    public static List<JsonNode> ImportOrder(IReadOnlyList<JsonNode> images)
    {
        static int Id(JsonNode n) => n["imgid"]!.GetValue<int>();
        static int Top(JsonNode n) => n["stack"]?.GetValue<int>() ?? 0;
        var first = images.Where(i => Top(i) > 0).GroupBy(Top).ToDictionary(g => g.Key, g => g.Min(Id));
        return images.OrderBy(i => first.GetValueOrDefault(Top(i), Id(i))).ThenBy(i => Top(i) != Id(i)).ThenBy(Id).ToList();
    }
}
