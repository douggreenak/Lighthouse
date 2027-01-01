using System.Text.Json.Nodes;

namespace Lighthouse.Core;

/// <summary>The screen's own color profile, so that a wide-gamut or calibrated screen shows photos as they are. The app
/// finds it; every `preview` call is given it.</summary>
public static class ScreenColor
{
    /// <summary>The ICC file to convert previews to; empty leaves them sRGB.</summary>
    public static string Profile { get; set; } = "";

    public static JsonObject For(JsonObject args)
    {
        if (Profile.Length > 0) args["screen"] = Profile;
        return args;
    }

    /// <summary>Windows' own default says nothing about the screen, and converting to it would change nothing.</summary>
    public static string FromPath(string path) =>
        path.EndsWith("sRGB Color Space Profile.icm", StringComparison.OrdinalIgnoreCase) ? "" : path;
}
