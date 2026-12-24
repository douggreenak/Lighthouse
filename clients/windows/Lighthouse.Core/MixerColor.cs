namespace Lighthouse.Core;

/// <summary>Which of the color mixer's eight colors a spot on the photo belongs to.</summary>
public static class MixerColor
{
    private static readonly (string Name, double Hue)[] Hues =
        [("Red", 0), ("Orange", 30), ("Yellow", 55), ("Green", 115), ("Aqua", 180), ("Blue", 222), ("Purple", 270), ("Magenta", 315)];

    /// <summary>The mixer's name for a color, or null for a gray.</summary>
    public static string? Of(byte r, byte g, byte b)
    {
        double max = Math.Max(r, Math.Max(g, b)), span = max - Math.Min(r, Math.Min(g, b));
        if (max == 0 || span / max < 0.08) return null;
        var sector = max == r ? (g - b) / span : max == g ? 2 + (b - r) / span : 4 + (r - g) / span;
        var hue = (sector * 60 + 360) % 360;
        return Hues.MinBy(c => Math.Min(Math.Abs(c.Hue - hue), 360 - Math.Abs(c.Hue - hue))).Name;
    }
}
