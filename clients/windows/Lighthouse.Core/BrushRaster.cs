namespace Lighthouse.Core;

/// <summary>The painted brush mask as a small picture for the overlay: strokes that add make it red, strokes that take away cut
/// out of what is under them, and with "strengthen" overlapping strokes get darker. Coordinates are fractions of the image; a
/// stroke's size is a fraction of the shorter side.</summary>
public static class BrushRaster
{
    /// <summary>Coverage 0..1 for each of <paramref name="w"/> x <paramref name="h"/> cells, row after row.</summary>
    public static float[] Coverage(LocalAdjustment a, int w, int h)
    {
        var cover = new float[w * h];
        var all = a.Strokes();
        for (var i = 0; i < all.Count; i++)
        {
            var b = a.StrokeBrush(i);
            var stroke = new bool[w * h];
            var r = Math.Max(b.Size * Math.Min(w, h), 1.0);
            double? lx = null, ly = null;
            foreach (var (fx, fy) in all[i])
            {
                double x = fx * w, y = fy * h;
                if (lx is { } px && ly is { } py)
                {
                    var d = Math.Sqrt((x - px) * (x - px) + (y - py) * (y - py));
                    var n = (int)Math.Ceiling(d / Math.Max(r / 2, 0.5));
                    for (var k = 1; k < n; k++) Stamp(stroke, w, h, px + (x - px) * k / n, py + (y - py) * k / n, r);
                }
                Stamp(stroke, w, h, x, y, r);
                (lx, ly) = (x, y);
            }
            for (var k = 0; k < cover.Length; k++)
            {
                if (!stroke[k]) continue;
                if (b.Subtract) cover[k] = 0;
                else cover[k] = a.Strengthen ? Math.Min(1f, cover[k] + 0.5f) : 1f;
            }
        }
        return cover;
    }

    private static void Stamp(bool[] m, int w, int h, double cx, double cy, double r)
    {
        int x0 = Math.Max((int)Math.Floor(cx - r), 0), x1 = Math.Min((int)Math.Ceiling(cx + r), w - 1);
        int y0 = Math.Max((int)Math.Floor(cy - r), 0), y1 = Math.Min((int)Math.Ceiling(cy + r), h - 1);
        for (var y = y0; y <= y1; y++)
            for (var x = x0; x <= x1; x++)
                if ((x + 0.5 - cx) * (x + 0.5 - cx) + (y + 0.5 - cy) * (y + 0.5 - cy) <= r * r) m[y * w + x] = true;
    }

    /// <summary>The overlay as BGRA bytes (premultiplied red, up to the given opacity), ready for a bitmap.</summary>
    public static byte[] Bgra(LocalAdjustment a, int w, int h, double opacity = 0.4)
    {
        var cover = Coverage(a, w, h);
        var px = new byte[w * h * 4];
        for (var i = 0; i < cover.Length; i++)
        {
            var alpha = cover[i] * opacity;
            px[4 * i] = (byte)(64 * alpha);         // B
            px[4 * i + 1] = (byte)(64 * alpha);     // G
            px[4 * i + 2] = (byte)(255 * alpha);    // R
            px[4 * i + 3] = (byte)(255 * alpha);    // A
        }
        return px;
    }
}
