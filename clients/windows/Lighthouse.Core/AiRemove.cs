namespace Lighthouse.Core;

/// <summary>Paint to remove: take out what was painted over by healing it from the best-matching nearby patches. The
/// painted area is covered with heal circles and, for each circle, this looks around it for the patch whose surroundings
/// look most like the circle's own, so the fill blends in. A patch-based heal, not a generative fill. The same method as
/// clients/linux/lighthouse_gtk/ai_remove.py. Coordinates are fractions of the image; <c>aspect</c> is width / height,
/// since a spot's radius is a fraction of the shorter side.</summary>
public static class AiRemove
{
    public const double MaxRadius = 0.09;      // the biggest circle, as a fraction of the shorter side; a larger object is tiled
    public const int MaxSpots = 40;
    public const double Grow = 1.12;           // circles reach a little past the outline so the edge is healed too
    public const double MaxArea = 0.12;        // an outline bigger than this is background, not an object

    /// <summary>A small copy of the picture: <c>Rgb</c> holds R, G, B per pixel, row after row.</summary>
    public sealed record Pixels(int Width, int Height, byte[] Rgb)
    {
        internal (int R, int G, int B) At(double fx, double fy)
        {
            var x = Math.Min(Math.Max((int)(fx * Width), 0), Width - 1);
            var y = Math.Min(Math.Max((int)(fy * Height), 0), Height - 1);
            var i = 3 * (y * Width + x);
            return (Rgb[i], Rgb[i + 1], Rgb[i + 2]);
        }
    }

    /// <summary>The outline of a path shape as fractions, flattening its Bezier curves. Nodes are [x, y, c1x, c1y, c2x, c2y].</summary>
    public static List<(double X, double Y)> Polygon(IReadOnlyList<double[]> nodes, int steps = 6)
    {
        var pts = new List<(double, double)>();
        for (var i = 0; i < nodes.Count; i++)
        {
            var nd = nodes[i];
            var nx = nodes[(i + 1) % nodes.Count];
            var (p0x, p0y, p1x, p1y, p2x, p2y, p3x, p3y) = (nd[0], nd[1], nd[4], nd[5], nx[2], nx[3], nx[0], nx[1]);
            for (var k = 0; k < steps; k++)
            {
                double t = (double)k / steps, u = 1 - t;
                pts.Add((u * u * u * p0x + 3 * u * u * t * p1x + 3 * u * t * t * p2x + t * t * t * p3x,
                         u * u * u * p0y + 3 * u * u * t * p1y + 3 * u * t * t * p2y + t * t * t * p3y));
            }
        }
        return pts;
    }

    internal static bool Inside(IReadOnlyList<(double X, double Y)> poly, double x, double y)
    {
        var c = false;
        var j = poly.Count - 1;
        for (var i = 0; i < poly.Count; i++)
        {
            var (xi, yi) = poly[i];
            var (xj, yj) = poly[j];
            if ((yi > y) != (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi == 0 ? 1e-12 : yj - yi) + xi) c = !c;
            j = i;
        }
        return c;
    }

    internal static double EdgeDist(IReadOnlyList<(double X, double Y)> poly, double x, double y)
    {
        var best = 1e9;
        for (var i = 0; i < poly.Count; i++)
        {
            var (ax, ay) = poly[i];
            var (bx, by) = poly[(i + 1) % poly.Count];
            double dx = bx - ax, dy = by - ay;
            var t = dx == 0 && dy == 0 ? 0 : Math.Max(0, Math.Min(1, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)));
            best = Math.Min(best, Math.Sqrt(Math.Pow(x - ax - t * dx, 2) + Math.Pow(y - ay - t * dy, 2)));
        }
        return best;
    }

    private static (double X, double Y) Scale(double aspect) => aspect >= 1 ? (aspect, 1) : (1, 1 / aspect);

    /// <summary>Circles (cx, cy, r) in fractions (r of the shorter side) that together cover the outline.</summary>
    public static List<(double Cx, double Cy, double R)> Cover(IReadOnlyList<(double X, double Y)> poly, double aspect)
    {
        var (sx, sy) = Scale(aspect);       // work in units of the shorter side so a circle is round
        var q = poly.Select(p => (X: p.X * sx, Y: p.Y * sy)).ToList();
        double x0 = q.Min(p => p.X), x1 = q.Max(p => p.X), y0 = q.Min(p => p.Y), y1 = q.Max(p => p.Y);
        double cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
        var need = q.Max(p => Math.Sqrt(Math.Pow(p.X - cx, 2) + Math.Pow(p.Y - cy, 2))) * Grow;
        if (need <= MaxRadius) return [(cx / sx, cy / sy, Math.Max(need, 0.006))];
        double r = MaxRadius * 0.9, step = r * 1.35;
        var outList = new List<(double, double, double)>();
        var y = y0;
        var row = 0;
        while (y <= y1 + step * 0.5 && outList.Count < MaxSpots)
        {
            var x = x0 + (row % 2 == 1 ? step / 2 : 0);
            while (x <= x1 + step * 0.5 && outList.Count < MaxSpots)
            {
                if (Inside(q, x, y) || EdgeDist(q, x, y) < r * 0.6) outList.Add((x / sx, y / sy, r));
                x += step;
            }
            y += step * 0.87;
            row++;
        }
        return outList;
    }

    private static List<(double X, double Y)> Ring(double cx, double cy, double r, double aspect, int n = 24)
    {
        var (sx, sy) = Scale(aspect);
        return Enumerable.Range(0, n).Select(k =>
        {
            var a = 2 * Math.PI * k / n;
            return (cx + 1.3 * r * Math.Cos(a) / sx, cy + 1.3 * r * Math.Sin(a) / sy);
        }).ToList();
    }

    private static bool In01((double X, double Y) p) => p.X is >= 0 and <= 1 && p.Y is >= 0 and <= 1;

    /// <summary>Where a circle at <c>target</c> (radius r) should copy from: the nearby patch, clear of the object, whose
    /// surroundings differ least from the target's.</summary>
    public static (double X, double Y)? PickSource(Pixels px, Func<double, double, bool> inside, Func<double, double, double> edge, (double X, double Y) target, double r, double aspect)
    {
        var (sx, sy) = Scale(aspect);
        var ring = Ring(target.X, target.Y, r, aspect);
        var known = ring.Select((p, k) => (k, p)).Where(t => In01(t.p) && !inside(t.p.X, t.p.Y)).ToList();
        (double, double)? best = null;
        var bestScore = 1e18;
        foreach (var dist in new[] { 2.3, 3.2, 4.6, 6.5, 9.0 })
            for (var a = 0; a < 20; a++)
            {
                var ang = 2 * Math.PI * a / 20 + dist;
                double cx = target.X + dist * r * Math.Cos(ang) / sx, cy = target.Y + dist * r * Math.Sin(ang) / sy;
                var sring = Ring(cx, cy, r, aspect);
                if (!sring.All(In01)) continue;
                // the patch must not take any of the object, and a margin around it
                if (sring.Append((X: cx, Y: cy)).Any(p => inside(p.X, p.Y) || edge(p.X, p.Y) < 0.2 * r / Math.Max(sx, sy))) continue;
                double score;
                if (known.Count > 0)
                {
                    score = 0;
                    foreach (var (k, p) in known)
                    {
                        var a1 = px.At(p.X, p.Y);
                        var b1 = px.At(sring[k].X, sring[k].Y);
                        score += Math.Abs(a1.R - b1.R) + Math.Abs(a1.G - b1.G) + Math.Abs(a1.B - b1.B);
                    }
                    score = score / known.Count + 6.0 * dist;       // a nearer patch matches the light and texture better
                }
                else score = dist;
                if (score < bestScore) { best = (cx, cy); bestScore = score; }
            }
        return best;
    }

    /// <summary>The outline's area as a fraction of the picture.</summary>
    public static double Area(IReadOnlyList<(double X, double Y)> poly)
    {
        double sum = 0;
        for (var i = 0; i < poly.Count; i++)
        {
            var n = poly[(i + 1) % poly.Count];
            sum += poly[i].X * n.Y - n.X * poly[i].Y;
        }
        return Math.Abs(sum) / 2;
    }

    /// <summary>A heal spot for each circle, with where it copies from.</summary>
    private static List<Spot> SpotsFor(IEnumerable<(double Cx, double Cy, double R)> circles, Func<double, double, bool> inside,
                                       Func<double, double, double> edge, double aspect, Pixels? pixels)
    {
        var spots = new List<Spot>();
        foreach (var (cx, cy, r) in circles)
        {
            var src = pixels is null ? null : PickSource(pixels, inside, edge, (cx, cy), r, aspect);
            double sx, sy;
            if (src is { } s) (sx, sy) = s;
            else
            {
                var dx = 2.6 * r / (aspect >= 1 ? aspect : 1);
                sx = Math.Min(Math.Max(cx + dx <= 1 ? cx + dx : cx - dx, 0), 1);
                sy = cy;
            }
            spots.Add(new Spot { TX = cx, TY = cy, SX = sx, SY = sy, Radius = Math.Min(r, 0.5), Algo = "heal" });
        }
        return spots;
    }

    /// <summary>The heal spots that remove the outlined object. Empty when the outline is too big to heal.</summary>
    public static List<Spot> Plan(IReadOnlyList<double[]> nodes, double aspect, Pixels? pixels)
    {
        var poly = Polygon(nodes);
        if (poly.Count < 3 || Area(poly) > MaxArea) return [];
        return SpotsFor(Cover(poly, aspect), (x, y) => Inside(poly, x, y), (x, y) => EdgeDist(poly, x, y), aspect, pixels);
    }

    /// <summary>How far (x, y) is from the nearest of the painted lines.</summary>
    internal static double WayDist(IReadOnlyList<List<(double X, double Y)>> lines, double x, double y)
    {
        var best = 1e9;
        foreach (var line in lines)
            for (var i = 0; i < Math.Max(line.Count - 1, 1); i++)
            {
                var (ax, ay) = line[i];
                var (bx, by) = line[Math.Min(i + 1, line.Count - 1)];
                double dx = bx - ax, dy = by - ay;
                var t = dx == 0 && dy == 0 ? 0 : Math.Clamp(((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy), 0, 1);
                best = Math.Min(best, Math.Sqrt(Math.Pow(x - ax - t * dx, 2) + Math.Pow(y - ay - t * dy, 2)));
            }
        return best;
    }

    /// <summary>Points `gap` apart along the lines, their ends included, without crowding where the paint went over itself.</summary>
    private static List<(double X, double Y)> Along(IReadOnlyList<List<(double X, double Y)>> lines, double gap)
    {
        var outList = new List<(double X, double Y)>();
        void Put(double x, double y)
        {
            if (outList.All(p => Math.Sqrt(Math.Pow(x - p.X, 2) + Math.Pow(y - p.Y, 2)) >= gap * 0.6)) outList.Add((x, y));
        }
        foreach (var line in lines)
        {
            Put(line[0].X, line[0].Y);
            var walked = 0.0;
            for (var i = 1; i < line.Count; i++)
            {
                var (ax, ay) = line[i - 1];
                var (bx, by) = line[i];
                var length = Math.Sqrt(Math.Pow(bx - ax, 2) + Math.Pow(by - ay, 2));
                while (walked + length >= gap)
                {
                    var k = (gap - walked) / length;
                    (ax, ay) = (ax + (bx - ax) * k, ay + (by - ay) * k);
                    length = Math.Sqrt(Math.Pow(bx - ax, 2) + Math.Pow(by - ay, 2));
                    walked = 0;
                    Put(ax, ay);
                }
                walked += length;
            }
            Put(line[^1].X, line[^1].Y);
        }
        return outList;
    }

    /// <summary>The heal spots that remove what was painted over: `strokes` are lists of points and `radius` is the brush's,
    /// as a fraction of the shorter side. Empty when more was painted than can be healed.</summary>
    public static List<Spot> PlanPainted(IReadOnlyList<List<(double X, double Y)>> strokes, double radius, double aspect, Pixels? pixels)
    {
        var (sx, sy) = aspect >= 1 ? (aspect, 1.0) : (1.0, 1 / aspect);
        var lines = strokes.Where(l => l.Count > 0).Select(l => l.Select(p => (X: p.X * sx, Y: p.Y * sy)).ToList()).ToList();   // in units of the shorter side
        if (lines.Count == 0) return [];
        var reach = radius * Grow;
        List<(double, double, double)> circles = [];
        if (reach <= MaxRadius)
        {
            // circles along the way painted; a long stroke of a fine brush gets wider ones rather than gaps
            for (var r = Math.Max(reach, 0.006); r <= MaxRadius; r *= 1.25)
            {
                var at = Along(lines, r * 1.2);
                if (at.Count > MaxSpots) continue;
                circles = at.Select(p => (p.X / sx, p.Y / sy, r)).ToList();
                break;
            }
        }
        else
        {
            double r = MaxRadius * 0.9, step = r * 1.35;
            var all = lines.SelectMany(l => l).ToList();
            double x0 = all.Min(p => p.X), x1 = all.Max(p => p.X), y1 = all.Max(p => p.Y);
            var row = 0;
            for (var y = all.Min(p => p.Y) - reach + r; y <= y1 + reach && circles.Count <= MaxSpots; y += step * 0.87, row++)
                for (var x = x0 - reach + r + (row % 2 == 1 ? step / 2 : 0); x <= x1 + reach; x += step)
                    if (WayDist(lines, x, y) < reach - r * 0.4) circles.Add((x / sx, y / sy, r));
            if (circles.Count > MaxSpots) circles = [];
        }
        return SpotsFor(circles, (x, y) => WayDist(lines, x * sx, y * sy) < reach,
                        (x, y) => Math.Abs(WayDist(lines, x * sx, y * sy) - reach) / Math.Max(sx, sy), aspect, pixels);
    }
}
