namespace Lighthouse.Core;

/// <summary>The part of a zoomed photo that is in view: only that is drawn at full sharpness, which takes a tenth of the time
/// the whole photo does.</summary>
public static class ZoomPart
{
    /// <summary>[x, y, width, height] of the photo that shows in a view when the photo lies at `r` in it, as fractions of the
    /// photo and with a margin around it, so that a small pan shows no soft edge. Null when none does.</summary>
    public static double[]? InView(MaskGeometry.Rect r, double viewW, double viewH, double margin = 0.08)
    {
        if (r.W <= 0 || r.H <= 0 || viewW <= 0 || viewH <= 0) return null;
        double x0 = Math.Max(0, -r.X / r.W), x1 = Math.Min(1, (viewW - r.X) / r.W);
        double y0 = Math.Max(0, -r.Y / r.H), y1 = Math.Min(1, (viewH - r.Y) / r.H);
        if (x1 <= x0 || y1 <= y0) return null;
        double mx = (x1 - x0) * margin, my = (y1 - y0) * margin;
        x0 = Math.Max(0, x0 - mx); x1 = Math.Min(1, x1 + mx); y0 = Math.Max(0, y0 - my); y1 = Math.Min(1, y1 + my);
        return [x0, y0, x1 - x0, y1 - y0];
    }

    /// <summary>Whether the pixels drawn at `place` (x, y, width, height, whole width, whole height) hold all of `part`.</summary>
    public static bool Covers(int[]? place, double[] part)
    {
        const double slack = 2;
        return place is { Length: 6 } p && p[0] <= part[0] * p[4] + slack && p[1] <= part[1] * p[5] + slack
            && p[0] + p[2] >= (part[0] + part[2]) * p[4] - slack && p[1] + p[3] >= (part[1] + part[3]) * p[5] - slack;
    }
}
