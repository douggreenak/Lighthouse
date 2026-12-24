using System.Text.Json;
using System.Text.Json.Nodes;

namespace Lighthouse.Core;

/// <summary>A name for a position, to give other photos the same one without finding it on the map again.</summary>
public sealed record Place(string Name, double Latitude, double Longitude);

/// <summary>Saved places in a JSON file (the same layout as the Linux client), sorted by name.</summary>
public sealed class Places(string store)
{
    public List<Place> Items()
    {
        var list = new List<Place>();
        try
        {
            foreach (var n in JsonNode.Parse(File.ReadAllText(store)) as JsonArray ?? [])
                if (n?["name"]?.GetValue<string>() is { Length: > 0 } name && n["latitude"] is { } la && n["longitude"] is { } lo)
                    list.Add(new Place(name, la.GetValue<double>(), lo.GetValue<double>()));
        }
        catch (Exception e) when (e is IOException or JsonException or UnauthorizedAccessException or InvalidOperationException or FormatException) { }
        return list.OrderBy(p => p.Name, StringComparer.OrdinalIgnoreCase).ToList();
    }

    /// <summary>Add a place, or move the one with this name.</summary>
    public void Save(Place place)
    {
        var name = place.Name.Trim();
        if (name.Length == 0) return;
        var all = Items();
        all.RemoveAll(p => p.Name == name);
        all.Add(place with { Name = name });
        Write(all);
    }

    public void Remove(string name) => Write(Items().Where(p => p.Name != name).ToList());

    private void Write(List<Place> places)
    {
        var arr = new JsonArray();
        foreach (var p in places) arr.Add(new JsonObject { ["name"] = p.Name, ["latitude"] = p.Latitude, ["longitude"] = p.Longitude });
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(store)!);
            File.WriteAllText(store, arr.ToJsonString(new JsonSerializerOptions { WriteIndented = true }));
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }     // only costs the shortcut
    }
}
