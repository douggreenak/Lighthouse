namespace Lighthouse.Core;

/// <summary>RGB histogram of a rendered preview, and how much of it is clipped.</summary>
public sealed class Histogram
{
    public int[] Red { get; } = new int[256];
    public int[] Green { get; } = new int[256];
    public int[] Blue { get; } = new int[256];
    public int Pixels { get; private set; }
    public int ClippedShadows { get; private set; }       // every channel at 0
    public int ClippedHighlights { get; private set; }    // any channel at 255

    public int MaxCount => Math.Max(1, Math.Max(Red.Max(), Math.Max(Green.Max(), Blue.Max())));
    public double ShadowFraction => Pixels > 0 ? (double)ClippedShadows / Pixels : 0;
    public double HighlightFraction => Pixels > 0 ? (double)ClippedHighlights / Pixels : 0;

    /// <summary>
    /// Histogram of 8-bit pixel data: rows of <paramref name="stride"/> bytes, <paramref name="channels"/> bytes per
    /// pixel. <paramref name="redAt"/> is where red sits in a pixel (0 for RGBA, 2 for the BGRA that Windows decodes).
    /// </summary>
    public static Histogram Compute(byte[] data, int width, int height, int stride, int channels, int redAt = 0)
    {
        var h = new Histogram { Pixels = width * height };
        int gi = 1, bi = 2 - redAt;
        for (var y = 0; y < height; y++)
        {
            var row = y * stride;
            for (var x = 0; x < width; x++)
            {
                var o = row + x * channels;
                int r = data[o + redAt], g = data[o + gi], b = data[o + bi];
                h.Red[r]++; h.Green[g]++; h.Blue[b]++;
                if (r == 255 || g == 255 || b == 255) h.ClippedHighlights++;
                if (r == 0 && g == 0 && b == 0) h.ClippedShadows++;
            }
        }
        return h;
    }
}
