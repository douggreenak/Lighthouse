using System.Security.Cryptography;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace Lighthouse.Core;

/// <summary>What the app remembers about the tablet companion (the engine's web server): whether it is on, its PIN and its
/// port. The PIN is kept so a tablet that has the page bookmarked needs it once; it opens only the pictures and edits of the
/// open library, on this network.</summary>
public sealed record CompanionSettings(bool On, string Pin, int Port)
{
    public const int DefaultPort = 8765;

    public static string NewPin() => RandomNumberGenerator.GetInt32(0, 1_000_000).ToString("D6");

    public static bool IsValidPin(string? pin) => pin is { Length: >= 4 and <= 12 } && pin.All(char.IsAsciiDigit);

    public static CompanionSettings Load(string file)
    {
        var s = new CompanionSettings(false, NewPin(), DefaultPort);
        try
        {
            if (JsonNode.Parse(File.ReadAllText(file)) is JsonObject o)
            {
                var pin = o["pin"]?.GetValue<string>();
                var port = o["port"]?.GetValue<int>() ?? 0;
                s = new CompanionSettings(o["on"]?.GetValue<bool>() ?? false, IsValidPin(pin) ? pin! : s.Pin, port is > 0 and < 65536 ? port : DefaultPort);
            }
        }
        catch (Exception ex) when (ex is IOException or JsonException or InvalidOperationException or FormatException or UnauthorizedAccessException)
        {
            // no file yet, or a damaged one: the defaults
        }
        return s;
    }

    public void Save(string file)
    {
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(file)!);
            File.WriteAllText(file, new JsonObject { ["on"] = On, ["pin"] = Pin, ["port"] = Port }.ToJsonString());
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            // a folder that cannot be written is not worth an error
        }
    }

    /// <summary>The arguments of the engine's remote_start.</summary>
    public JsonObject StartArguments() => new() { ["port"] = Port, ["pin"] = Pin };
}

/// <summary>The engine's answer to remote_start, remote_stop and remote_status.</summary>
public sealed record CompanionStatus(bool Running, int Port, string Pin, IReadOnlyList<string> Urls, int Clients)
{
    /// <summary>The address with the PIN, and its QR code: a string of '0' and '1' for each row of modules.</summary>
    public string Link { get; init; } = "";
    public IReadOnlyList<string> Qr { get; init; } = [];

    private static List<string> Strings(JsonNode? n) =>
        (n as JsonArray)?.Select(u => u?.GetValue<string>() ?? "").Where(u => u.Length > 0).ToList() ?? [];

    public static CompanionStatus Parse(string text)
    {
        try
        {
            if (JsonNode.Parse(text) is JsonObject o)
                return new CompanionStatus(o["running"]?.GetValue<bool>() ?? false, o["port"]?.GetValue<int>() ?? 0,
                    o["pin"]?.GetValue<string>() ?? "",
                    Strings(o["urls"]), o["clients"]?.GetValue<int>() ?? 0)
                    { Link = o["link"]?.GetValue<string>() ?? "", Qr = Strings(o["qr"]) };
        }
        catch (Exception ex) when (ex is JsonException or InvalidOperationException or FormatException) { /* not the engine's text */ }
        return new CompanionStatus(false, 0, "", [], 0);
    }
}
