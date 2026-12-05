namespace Lighthouse.Core;

/// <summary>Where the crop edges go for a chosen shape.</summary>
public static class CropMath
{
    /// <summary>Aspect choices: a name and width over height (null: free, the whole photo).</summary>
    public static readonly (string Name, double? Ratio)[] Aspects =
    [
        ("Free", null), ("1:1", 1), ("5:4", 5.0 / 4), ("4:3", 4.0 / 3), ("3:2", 3.0 / 2), ("16:9", 16.0 / 9), ("2:1", 2),
        ("4:5", 4.0 / 5), ("3:4", 3.0 / 4), ("2:3", 2.0 / 3), ("9:16", 9.0 / 16),
    ];

    /// <summary>Left, top, right and bottom in percent for the largest centered crop of this shape; frame is width over height.</summary>
    public static (double L, double T, double R, double B) ForAspect(double? ratio, double frame)
    {
        if (ratio is not { } a || frame <= 0) return (0, 0, 100, 100);
        if (a > frame) { var h = frame / a * 100; var t = (100 - h) / 2; return (0, t, 100, t + h); }
        var w = a / frame * 100; var l = (100 - w) / 2;
        return (l, 0, l + w, 100);
    }
}
