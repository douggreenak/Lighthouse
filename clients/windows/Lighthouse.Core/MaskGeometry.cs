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
        if (a.Brush) return o;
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
    public const int BrushMax = 1000;        // what the engine accepts in one stroke

    /// <summary>Add the point under (px, py) to a brush's stroke unless it is too close to the last one. True when added.</summary>
    public static bool Paint(LocalAdjustment a, double px, double py, Rect r)
    {
        if (!a.Brush || r.W <= 0 || r.H <= 0 || a.Points.Count >= BrushMax) return false;
        double fx = Math.Clamp((px - r.X) / r.W, 0, 1), fy = Math.Clamp((py - r.Y) / r.H, 0, 1);
        if (a.Points.Count > 0)
        {
            var (lx, ly) = a.Points[^1];
            if (Math.Sqrt(Math.Pow((fx - lx) * r.W, 2) + Math.Pow((fy - ly) * r.H, 2)) < BrushStep * Unit(r)) return false;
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
}
