namespace Lighthouse.Core;

/// <summary>The guides inside the crop frame (O goes round them), and the frame turned from landscape to portrait.</summary>
public static class CropGuides
{
    /// <summary>The change of angle that levels a line drawn this many screen pixels long, to the horizontal or, when it is
    /// mostly upright, to the vertical; null for a line too short to mean anything.</summary>
    public static double? LevelTurn(double dx, double dy) =>
        Math.Sqrt(dx * dx + dy * dy) < 20 ? null : ((Math.Atan2(dy, dx) * 180 / Math.PI + 45) % 90 + 90) % 90 - 45;

    public static readonly string[] Names = ["thirds", "golden", "diagonal", "grid", "none"];

    /// <summary>The lines of a guide inside a box.</summary>
    public static List<(double X1, double Y1, double X2, double Y2)> Lines(string kind, double x, double y, double w, double h)
    {
        var lines = new List<(double, double, double, double)>();
        if (kind is "thirds" or "golden")
        {
            double[] cuts = kind == "thirds" ? [1.0 / 3, 2.0 / 3] : [0.382, 0.618];
            foreach (var c in cuts) lines.Add((x + w * c, y, x + w * c, y + h));
            foreach (var c in cuts) lines.Add((x, y + h * c, x + w, y + h * c));
        }
        else if (kind == "diagonal")
        {
            var d = Math.Min(w, h);
            lines.AddRange([(x, y, x + d, y + d), (x + w, y, x + w - d, y + d), (x, y + h, x + d, y + h - d), (x + w, y + h, x + w - d, y + h - d)]);
        }
        else if (kind == "grid")
        {
            var cell = Math.Max(w, h) / 8;
            for (var i = 1; i < 8 && i * cell < w - 0.5; i++) lines.Add((x + i * cell, y, x + i * cell, y + h));
            for (var i = 1; i < 8 && i * cell < h - 0.5; i++) lines.Add((x, y + i * cell, x + w, y + i * cell));
        }
        return lines;
    }

    /// <summary>The frame turned about its middle, as large as still fits a picture of width x height pixels.</summary>
    public static CropFrame Turned(CropFrame c, double width, double height)
    {
        double w = (c.B - c.T) * height, h = (c.R - c.L) * width;
        if (w <= 0 || h <= 0) return c;
        var scale = Math.Min(1, Math.Min(width / w, height / h));
        w = w * scale / width;
        h = h * scale / height;
        var cx = Math.Min(Math.Max(c.MidX, w / 2), 1 - w / 2);
        var cy = Math.Min(Math.Max(c.MidY, h / 2), 1 - h / 2);
        return new CropFrame(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2);
    }

    /// <summary>The size left of a picture turned by these degrees and trimmed to its own shape (what the engine does).</summary>
    public static (double Width, double Height) Trimmed(double width, double height, double degrees)
    {
        var c = Math.Abs(Math.Cos(degrees * Math.PI / 180));
        var s = Math.Abs(Math.Sin(degrees * Math.PI / 180));
        var k = Math.Min(width / (width * c + height * s), height / (width * s + height * c));
        return (width * k, height * k);
    }

    /// <summary>The name and width over height of the shape a crop is locked to when the tool opens: a crop with a shape
    /// of its own is held to that, a new one keeps the photo's (`picture`, width over height).</summary>
    public static (string Name, double Ratio) Shape(CropFrame c, double picture)
    {
        if ((c.Width > 0.999 && c.Height > 0.999) || c.Width <= 0 || c.Height <= 0) return ("Original", picture);
        var shown = c.Width * picture / c.Height;
        (string, double)[] named = [("Original", picture), ("1:1", 1), ("5:4", 5.0 / 4), ("4:3", 4.0 / 3), ("3:2", 3.0 / 2),
                                    ("16:9", 16.0 / 9), ("2:1", 2), ("4:5", 4.0 / 5), ("3:4", 3.0 / 4), ("2:3", 2.0 / 3),
                                    ("9:16", 9.0 / 16), ("Original", 1 / picture)];
        foreach (var (name, ratio) in named)
            if (Math.Abs(shown / ratio - 1) < 0.01) return (name, ratio);
        return ("Custom", shown);
    }

    /// <summary>Where the trimmed frame lies in the picture on screen, in fractions of it. While straightening, the crop
    /// tool shows the whole turned photo (`shown` is its width over height), so that what is being cut off can be seen;
    /// the frame still lives inside the trimmed part, so nothing empty is ever kept.</summary>
    public static (double X, double Y, double Width, double Height) Window(double width, double height, double degrees, double shown)
    {
        var c = Math.Abs(Math.Cos(degrees * Math.PI / 180));
        var s = Math.Abs(Math.Sin(degrees * Math.PI / 180));
        double bw = width * c + height * s, bh = width * s + height * c;
        if (degrees == 0 || Math.Abs(shown - width / height) < Math.Abs(shown - bw / bh)) return (0, 0, 1, 1);    // not drawn turned yet
        var (tw, th) = Trimmed(width, height, degrees);
        return ((1 - tw / bw) / 2, (1 - th / bh) / 2, tw / bw, th / bh);
    }
}
