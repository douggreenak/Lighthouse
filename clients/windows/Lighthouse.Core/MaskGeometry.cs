namespace Lighthouse.Core;

/// <summary>
/// Dragging a local adjustment's mask on the picture. The picture is drawn fitted into its view, so a point is a fraction
/// of the image and <c>Rect</c> is where the image sits in the view, in pixels. Same geometry as
/// clients/linux/lighthouse_gtk/local_overlay.py, calibrated against the engine's masks: a gradient with rotation r is full
/// toward (-sin r, -cos r) (y down), an ellipse's first radius runs along (cos r, sin r), its second across that, and both
/// radii are fractions of the image's shorter side.
/// </summary>
public static class MaskGeometry
{
    public const double RotateReach = 70;   // pixels from a gradient's anchor to its rotate handle
    public const double Hit = 12;           // pixels within which a press grabs a handle

    public readonly record struct Rect(double X, double Y, double W, double H);

    public static Rect Fit(double viewW, double viewH, double imageW, double imageH)
    {
        if (Math.Min(Math.Min(viewW, viewH), Math.Min(imageW, imageH)) <= 0) return new Rect(0, 0, 0, 0);
        var s = Math.Min(viewW / imageW, viewH / imageH);
        double w = imageW * s, h = imageH * s;
        return new Rect((viewW - w) / 2, (viewH - h) / 2, w, h);
    }

    private static double Unit(Rect r) => Math.Min(r.W, r.H);
    private static (double X, double Y) Px(Rect r, double fx, double fy) => (r.X + fx * r.W, r.Y + fy * r.H);

    public static (double X, double Y) GradientDir(double rotation)
    {
        var r = rotation * Math.PI / 180;
        return (-Math.Sin(r), -Math.Cos(r));
    }

    public static ((double X, double Y) U, (double X, double Y) V) EllipseAxes(double rotation)
    {
        var r = rotation * Math.PI / 180;
        return ((Math.Cos(r), Math.Sin(r)), (-Math.Sin(r), Math.Cos(r)));
    }

    /// <summary>The points a user can grab, by name.</summary>
    public static Dictionary<string, (double X, double Y)> Handles(LocalAdjustment a, Rect r)
    {
        var o = new Dictionary<string, (double, double)>();
        if (a.Brush || a.Path || a.Raster) return o;
        var c = Px(r, a.X, a.Y);
        if (!a.Ellipse)
        {
            var d = GradientDir(a.Rotation);
            o["anchor"] = c;
            o["rotate"] = (c.X + d.X * RotateReach, c.Y + d.Y * RotateReach);
        }
        else
        {
            var (u, v) = EllipseAxes(a.Rotation);
            double rx = a.RadiusX * Unit(r), ry = a.RadiusY * Unit(r);
            o["center"] = c;
            o["rx"] = (c.X + u.X * rx, c.Y + u.Y * rx);
            o["ry"] = (c.X + v.X * ry, c.Y + v.Y * ry);
        }
        return o;
    }

    public const double BrushStep = 0.006;   // a painted point is kept when it is this far (fraction of the shorter side) from the last
    public const int BrushMax = 900;         // points in one stroke before the next carries on (the engine accepts 1000)

    /// <summary>Add the point under (px, py) to a brush's stroke unless it is too close to the last one. True when added.</summary>
    /// <summary>Is (px, py) further outside the photo than the brush reaches?</summary>
    public static bool OffPhoto(LocalAdjustment a, double px, double py, Rect r)
    {
        var dx = Math.Max(Math.Max(r.X - px, 0), px - r.X - r.W);
        var dy = Math.Max(Math.Max(r.Y - py, 0), py - r.Y - r.H);
        return Math.Sqrt(dx * dx + dy * dy) > a.BrushSize * Unit(r);
    }

    public static bool Paint(LocalAdjustment a, double px, double py, Rect r)
    {
        if (!a.Brush || r.W <= 0 || r.H <= 0) return false;
        // well off the photo nothing is painted: clamping such points to the edge would draw a line along it
        if (OffPhoto(a, px, py, r)) { a.Gap = a.Points.Count > 0; return false; }
        if (a.Gap)
        {
            a.Gap = false;
            a.BeginStroke(a.StrokeBrush(a.Strokes().Count - 1).Subtract);
        }
        double fx = Math.Clamp((px - r.X) / r.W, 0, 1), fy = Math.Clamp((py - r.Y) / r.H, 0, 1);
        if (a.Points.Count > 0 && !a.Breaks.Contains(a.Points.Count))
        {
            var (lx, ly) = a.Points[^1];
            if (Math.Sqrt(Math.Pow((fx - lx) * r.W, 2) + Math.Pow((fy - ly) * r.H, 2)) < BrushStep * Unit(r)) return false;
        }
        if (a.Points.Count > 0 && a.Points.Count - (a.Breaks.Count > 0 ? a.Breaks[^1] : 0) >= BrushMax)
        {
            var last = a.Points[^1];
            a.BeginStroke(a.StrokeBrush(a.Strokes().Count - 1).Subtract);
            a.Points.Add(last);       // starting where the last one ended: no gap at the join
        }
        a.Points.Add((fx, fy));
        return true;
    }

    /// <summary>The handle nearest to (px, py) within <paramref name="reach"/> pixels, or null.</summary>
    public static string? HitTest(LocalAdjustment a, Rect r, double px, double py, double reach = Hit)
    {
        string? best = null;
        var bestD = reach * reach;
        foreach (var (name, (hx, hy)) in Handles(a, r))
        {
            var d = (hx - px) * (hx - px) + (hy - py) * (hy - py);
            if (d <= bestD) { best = name; bestD = d; }
        }
        return best;
    }

    /// <summary>Move <paramref name="handle"/> of the adjustment's mask to (px, py).</summary>
    public static void Drag(LocalAdjustment a, string handle, double px, double py, Rect r)
    {
        if (r.W <= 0 || r.H <= 0) return;
        double fx = Math.Clamp((px - r.X) / r.W, 0, 1), fy = Math.Clamp((py - r.Y) / r.H, 0, 1);
        var c = Px(r, a.X, a.Y);
        switch (handle)
        {
            case "anchor":
            case "center":
                a.X = fx; a.Y = fy;
                break;
            case "rotate":
                if (Math.Sqrt((px - c.X) * (px - c.X) + (py - c.Y) * (py - c.Y)) > 1)
                    a.Rotation = Math.Atan2(-(px - c.X), -(py - c.Y)) * 180 / Math.PI;
                break;
            case "rx":
            case "ry":
                double vx = px - c.X, vy = py - c.Y, dist = Math.Sqrt(vx * vx + vy * vy);
                var radius = Math.Clamp(dist / Unit(r), 0.01, 1.0);
                if (handle == "rx") a.RadiusX = radius; else a.RadiusY = radius;
                if (dist > 1)
                {
                    var angle = Math.Atan2(vy, vx) * 180 / Math.PI;
                    var rot = (handle == "rx" ? angle : angle - 90) % 180;
                    a.Rotation = rot < 0 ? rot + 180 : rot;
                }
                break;
        }
    }

    /// <summary>Pixels a press has to move before it draws a mask.</summary>
    public const double DrawFrom = 6;

    /// <summary>A gradient or radial still where it was put when it was added: a drag across the photo draws it.</summary>
    public static bool Unplaced(LocalAdjustment a)
    {
        if (a.Brush || a.Path || a.Raster || a.Range is not null) return false;
        var fresh = new LocalAdjustment(a.K, a.Ellipse);
        return a.X == fresh.X && a.Y == fresh.Y && a.Rotation == fresh.Rotation && a.RadiusX == fresh.RadiusX && a.RadiusY == fresh.RadiusY;
    }

    /// <summary>Draw the mask by a drag: a gradient is full where the drag begins and fades out by its end, a radial grows
    /// from its center.</summary>
    public static void DrawOut(LocalAdjustment a, double x0, double y0, double x1, double y1, Rect r)
    {
        double dx = x1 - x0, dy = y1 - y0, length = Math.Sqrt(dx * dx + dy * dy);
        if (r.W <= 0 || r.H <= 0 || length < DrawFrom) return;
        double Fx(double x) => Math.Clamp((x - r.X) / r.W, 0, 1);
        double Fy(double y) => Math.Clamp((y - r.Y) / r.H, 0, 1);
        if (!a.Ellipse)
        {
            (a.X, a.Y) = (Fx((x0 + x1) / 2), Fy((y0 + y1) / 2));
            a.Rotation = Math.Atan2(dx, dy) * 180 / Math.PI;
            a.Softness = Math.Clamp(length / Math.Sqrt(r.W * r.W + r.H * r.H) / 2, 0.01, 1);
        }
        else
        {
            (a.X, a.Y) = (Fx(x0), Fy(y0));
            a.Rotation = 90;              // the first radius runs up and down
            (a.RadiusX, a.RadiusY) = (Math.Clamp(Math.Abs(dy) / Unit(r), 0.01, 1), Math.Clamp(Math.Abs(dx) / Unit(r), 0.01, 1));
        }
    }

    /// <summary>A keyboard step moves a mask this far (a fraction of the image); a fine step a fifth of it.</summary>
    public const double NudgeStep = 0.01;
    /// <summary>Degrees a keyboard step turns a mask.</summary>
    public const double TurnStep = 5.0;

    /// <summary>Move the mask one keyboard step: dx, dy are -1, 0 or 1. With <paramref name="resize"/>, left and right turn
    /// the mask and up and down grow or shrink a radial one (a gradient has no size). A brush stroke does not move.
    /// Returns false when nothing could change.</summary>
    public static bool Nudge(LocalAdjustment a, int dx, int dy, bool resize = false, bool fine = false)
    {
        if (a.Brush || a.Path || a.Raster) return false;
        var k = fine ? 0.2 : 1.0;
        if (resize)
        {
            var wrap = a.Ellipse ? 180.0 : 360.0;
            var rot = (a.Rotation + dx * TurnStep * k) % wrap;
            a.Rotation = rot < 0 ? rot + wrap : rot;
            if (a.Ellipse && dy != 0)
            {
                var f = 1 - dy * 0.05 * k;       // up grows
                a.RadiusX = Math.Clamp(a.RadiusX * f, 0.01, 1);
                a.RadiusY = Math.Clamp(a.RadiusY * f, 0.01, 1);
            }
            return true;
        }
        a.X = Math.Clamp(a.X + dx * NudgeStep * k, 0, 1);
        a.Y = Math.Clamp(a.Y + dy * NudgeStep * k, 0, 1);
        return true;
    }
}
