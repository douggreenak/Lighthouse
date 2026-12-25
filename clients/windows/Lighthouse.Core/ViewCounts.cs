using System.Text.Json.Nodes;

namespace Lighthouse.Core;

/// <summary>How many photos each quick filter of the sidebar would show: "edited", "label:red", "stars:4" and so on.</summary>
public sealed class ViewCounts
{
    private readonly Dictionary<string, int> _counts = [];

    public int Total { get; private init; }
    public int this[string view] => _counts.GetValueOrDefault(view);

    public static ViewCounts Of(JsonArray? images)
    {
        var c = new ViewCounts { Total = images?.Count ?? 0 };
        void Add(string view) => c._counts[view] = c[view] + 1;
        foreach (var im in images ?? [])
        {
            bool Is(string key) => im?[key]?.GetValue<bool>() ?? false;
            foreach (var key in (string[])["edited", "flagged", "rejected"])
                if (Is(key)) Add(key);
            foreach (var l in im?["color_labels"] as JsonArray ?? [])
                if (l?.GetValue<string>() is { } name) Add("label:" + name.ToLowerInvariant());
            if (Is("rejected")) continue;
            for (var n = 1; n <= Math.Min(im?["rating"]?.GetValue<int>() ?? 0, 5); n++) Add("stars:" + n);
        }
        return c;
    }

    /// <summary>Whether the filter is worth a row. "4 and up" says nothing that "5" does not when every rated photo has 5.</summary>
    public bool Listed(string view) =>
        view is "edited" or "flagged" or "rejected"
        || this[view] > (view.StartsWith("stars:", StringComparison.Ordinal) ? this["stars:" + (int.Parse(view[6..]) + 1)] : 0);
}
