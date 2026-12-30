namespace Lighthouse.Core;

/// <summary>A crop frame as fractions of the picture: left, top, right and bottom edges, each 0 to 1.</summary>
public readonly record struct CropFrame(double L, double T, double R, double B)
{
    public static readonly CropFrame Whole = new(0, 0, 1, 1);
    public double Width => R - L;
    public double Height => B - T;
    public double MidX => (L + R) / 2;
    public double MidY => (T + B) / 2;
}

public enum CropHandle { TopLeft, Top, TopRight, Right, BottomRight, Bottom, BottomLeft, Left, Move }

/// <summary>What dragging a crop frame does, the way Lightroom does it: a corner or an edge pulls the frame's own edges, the
/// inside carries the whole frame, and with an aspect ratio set the frame keeps its shape. Everything is in fractions of the
/// picture; `aspect` is the frame's width over height in those fractions (a 3:2 crop of a 3:2 photo is 1). The same rules as
/// clients/macos/Sources/LighthouseCore/CropMath.swift.</summary>
public static class CropFrames
{
    public const double MinSide = 0.03;

    private static double Clamp(double v, double lo, double hi) => Math.Min(Math.Max(v, lo), hi);

    /// <summary>The frame after the pointer, which went down at `from` while the frame was `start`, is at `to`.</summary>
    public static CropFrame Drag(CropFrame start, CropHandle handle, (double X, double Y) from, (double X, double Y) to, double? aspect)
    {
        if (handle == CropHandle.Move)
        {
            var dx = Clamp(to.X - from.X, -start.L, 1 - start.R);
            var dy = Clamp(to.Y - from.Y, -start.T, 1 - start.B);
            return new CropFrame(start.L + dx, start.T + dy, start.R + dx, start.B + dy);
        }
        var x = Clamp(to.X, 0, 1);
        var y = Clamp(to.Y, 0, 1);
        var f = start;
        if (handle is CropHandle.Left or CropHandle.TopLeft or CropHandle.BottomLeft) f = f with { L = Math.Min(x, start.R - MinSide) };
        if (handle is CropHandle.Right or CropHandle.TopRight or CropHandle.BottomRight) f = f with { R = Math.Max(x, start.L + MinSide) };
        if (handle is CropHandle.Top or CropHandle.TopLeft or CropHandle.TopRight) f = f with { T = Math.Min(y, start.B - MinSide) };
        if (handle is CropHandle.Bottom or CropHandle.BottomLeft or CropHandle.BottomRight) f = f with { B = Math.Max(y, start.T + MinSide) };
        return aspect is > 0 ? KeepShape(f, start, handle, aspect.Value) : f;
    }

    private static CropFrame KeepShape(CropFrame f, CropFrame start, CropHandle handle, double a)
    {
        switch (handle)
        {
            case CropHandle.TopLeft or CropHandle.TopRight or CropHandle.BottomLeft or CropHandle.BottomRight:
            {
                // the corner opposite the one held stays; the frame grows from it to the pointer, as large as the shape allows
                var leftSide = handle is CropHandle.TopLeft or CropHandle.BottomLeft;
                var topSide = handle is CropHandle.TopLeft or CropHandle.TopRight;
                var ax = leftSide ? start.R : start.L;
                var ay = topSide ? start.B : start.T;
                double dirX = leftSide ? -1 : 1, dirY = topSide ? -1 : 1;
                var px = dirX > 0 ? f.R : f.L;
                var py = dirY > 0 ? f.B : f.T;
                double w = Math.Abs(px - ax), h = Math.Abs(py - ay);
                if (w / Math.Max(h, 1e-9) > a) h = w / a; else w = h * a;
                var roomX = dirX > 0 ? 1 - ax : ax;
                var roomY = dirY > 0 ? 1 - ay : ay;
                var s = Math.Min(1, Math.Min(roomX / Math.Max(w, 1e-9), roomY / Math.Max(h, 1e-9)));
                w *= s; h *= s;
                if (w < MinSide) { w = MinSide; h = w / a; }
                if (h < MinSide) { h = MinSide; w = h * a; }
                double x2 = ax + dirX * w, y2 = ay + dirY * h;
                return new CropFrame(Math.Min(ax, x2), Math.Min(ay, y2), Math.Max(ax, x2), Math.Max(ay, y2));
            }
            case CropHandle.Left or CropHandle.Right:
            {
                // the dragged edge sets the width; the height follows about the frame's middle
                var w = f.Width;
                var h = w / a;
                var maxH = 2 * Math.Min(start.MidY, 1 - start.MidY);
                if (h > maxH) { h = maxH; w = h * a; }
                var l = handle == CropHandle.Left ? start.R - w : start.L;
                var r = handle == CropHandle.Left ? start.R : start.L + w;
                return new CropFrame(l, start.MidY - h / 2, r, start.MidY + h / 2);
            }
            case CropHandle.Top or CropHandle.Bottom:
            {
                var h = f.Height;
                var w = h * a;
                var maxW = 2 * Math.Min(start.MidX, 1 - start.MidX);
                if (w > maxW) { w = maxW; h = w / a; }
                var t = handle == CropHandle.Top ? start.B - h : start.T;
                var b = handle == CropHandle.Top ? start.B : start.T + h;
                return new CropFrame(start.MidX - w / 2, t, start.MidX + w / 2, b);
            }
            default:
                return f;
        }
    }

    /// <summary>The largest frame of this shape that fits the picture, centered where the old frame was, as far as it can be.</summary>
    /// <summary>The frame after an arrow key: moved, or with `resize` grown (right, up) or shrunk about its center, shape
    /// kept.</summary>
    public static CropFrame Nudge(CropFrame c, int dx, int dy, bool resize, bool fine)
    {
        var step = fine ? 0.002 : 0.01;
        double w = c.Width, h = c.Height, l = c.L + dx * step, t = c.T + dy * step;
        if (resize)
        {
            var k = Math.Max(Math.Min(1 + 2 * step * (dx - dy), Math.Min(1 / w, 1 / h)), MinSide / Math.Min(w, h));
            w *= k;
            h *= k;
            l = (c.L + c.R) / 2 - w / 2;
            t = (c.T + c.B) / 2 - h / 2;
        }
        l = Clamp(l, 0, 1 - w);
        t = Clamp(t, 0, 1 - h);
        return new CropFrame(l, t, l + w, t + h);
    }

    public static CropFrame Fit(double aspect, CropFrame old)
    {
        if (aspect <= 0) return old;
        double w = 1, h = 1 / aspect;
        if (h > 1) { h = 1; w = aspect; }
        var scale = Math.Min(1, Math.Max(old.Width / w, old.Height / h));
        w *= scale; h *= scale;
        var cx = Clamp(old.MidX, w / 2, 1 - w / 2);
        var cy = Clamp(old.MidY, h / 2, 1 - h / 2);
        return new CropFrame(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2);
    }

    /// <summary>Which part of the frame is under a point, within `slop` (a fraction of the picture), if any.</summary>
    public static CropHandle? Hit(CropFrame f, (double X, double Y) p, double slop)
    {
        bool nearL = Math.Abs(p.X - f.L) <= slop, nearR = Math.Abs(p.X - f.R) <= slop;
        bool nearT = Math.Abs(p.Y - f.T) <= slop, nearB = Math.Abs(p.Y - f.B) <= slop;
        bool inX = p.X >= f.L - slop && p.X <= f.R + slop, inY = p.Y >= f.T - slop && p.Y <= f.B + slop;
        if (nearL && nearT) return CropHandle.TopLeft;
        if (nearR && nearT) return CropHandle.TopRight;
        if (nearL && nearB) return CropHandle.BottomLeft;
        if (nearR && nearB) return CropHandle.BottomRight;
        if (nearT && inX) return CropHandle.Top;
        if (nearB && inX) return CropHandle.Bottom;
        if (nearL && inY) return CropHandle.Left;
        if (nearR && inY) return CropHandle.Right;
        if (p.X > f.L && p.X < f.R && p.Y > f.T && p.Y < f.B) return CropHandle.Move;
        return null;
    }
}
