using System.Text.Json;
using System.Text.Json.Nodes;

namespace Lighthouse.Core;

/// <summary>One saved set of import options: everything the dialog holds except the source, which is a different card each time.</summary>
public sealed record IngestPreset(string Name, string Destination = "", string Rename = "", string Backup = "", string Style = "", string Keywords = "");

/// <summary>Named ingest presets in a JSON file (the same file layout as the Linux client), and the last one used.</summary>
public sealed class IngestPresets(string store)
{
    private (List<IngestPreset> Presets, string Last) Read()
    {
        var presets = new List<IngestPreset>();
        var last = "";
        try
        {
            if (JsonNode.Parse(File.ReadAllText(store)) is JsonObject root)
            {
                foreach (var n in root["presets"] as JsonArray ?? [])
                    if (n is JsonObject o && o["name"] is JsonValue nv && nv.TryGetValue<string>(out var name) && name.Length > 0)
                    {
                        string S(string k) => o[k] is JsonValue v && v.TryGetValue<string>(out var s) ? s : "";
                        presets.Add(new IngestPreset(name, S("destination"), S("rename"), S("backup"), S("style"), S("keywords")));
                    }
                if (root["last"] is JsonValue lv && lv.TryGetValue<string>(out var l)) last = l;
            }
        }
        catch (Exception e) when (e is IOException or JsonException or UnauthorizedAccessException) { }
        return (presets, last);
    }

    private void Write(List<IngestPreset> presets, string last)
    {
        var arr = new JsonArray();
        foreach (var p in presets)
            arr.Add(new JsonObject
            {
                ["name"] = p.Name, ["destination"] = p.Destination, ["rename"] = p.Rename,
                ["backup"] = p.Backup, ["style"] = p.Style, ["keywords"] = p.Keywords,
            });
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(store)!);
            File.WriteAllText(store, new JsonObject { ["presets"] = arr, ["last"] = last }.ToJsonString(new JsonSerializerOptions { WriteIndented = true }));
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }     // only costs the shortcut
    }

    public IReadOnlyList<IngestPreset> Items() => Read().Presets;

    public IngestPreset? Get(string name) => Read().Presets.FirstOrDefault(p => p.Name == name);

    /// <summary>Add a preset, or replace the one with this name; it becomes the last used.</summary>
    public void Save(IngestPreset preset)
    {
        var name = preset.Name.Trim();
        if (name.Length == 0) return;
        var (presets, _) = Read();
        presets.RemoveAll(p => p.Name == name);
        presets.Add(preset with { Name = name });
        Write(presets, name);
    }

    public void Remove(string name)
    {
        var (presets, last) = Read();
        presets.RemoveAll(p => p.Name == name);
        Write(presets, last == name ? "" : last);
    }

    /// <summary>The preset used most recently, if it still exists.</summary>
    public string Last() { var (p, l) = Read(); return p.Any(x => x.Name == l) ? l : ""; }

    public void Remember(string name) { var (p, _) = Read(); Write(p, name); }
}
