using System.Text.Json;
using System.Text.Json.Nodes;

namespace Lighthouse.Core;

/// <summary>Small choices the app remembers between runs, one JSON file in the user's app data folder. A damaged or
/// unreadable file is ignored.</summary>
public static class Prefs
{
    public static string File { get; set; } = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "Lighthouse", "prefs.json");

    private static JsonObject Read()
    {
        try { if (JsonNode.Parse(System.IO.File.ReadAllText(File)) is JsonObject o) return o; }
        catch (Exception ex) when (ex is IOException or JsonException or UnauthorizedAccessException or InvalidOperationException) { /* none yet */ }
        return [];
    }

    public static bool GetBool(string key, bool fallback = false)
    {
        try { return Read()[key]?.GetValue<bool>() ?? fallback; }
        catch (Exception ex) when (ex is InvalidOperationException or FormatException) { return fallback; }
    }

    public static string GetString(string key, string fallback = "")
    {
        try { return Read()[key]?.GetValue<string>() ?? fallback; }
        catch (Exception ex) when (ex is InvalidOperationException or FormatException) { return fallback; }
    }

    public static void Set(string key, bool value) => Put(key, JsonValue.Create(value));

    public static void Set(string key, string value) => Put(key, JsonValue.Create(value));

    private static void Put(string key, JsonNode value)
    {
        try
        {
            var o = Read();
            o[key] = value;
            Directory.CreateDirectory(Path.GetDirectoryName(File)!);
            System.IO.File.WriteAllText(File, o.ToJsonString());
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { /* a folder that cannot be written is not worth an error */ }
    }
}
