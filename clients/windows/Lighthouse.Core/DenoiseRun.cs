namespace Lighthouse.Core;

/// <summary>An AI Denoise of one or more photos on its way: how far it is and what to say at the end.</summary>
public sealed class DenoiseRun(int total)
{
    public const string Model = "rawdenoise-nind";

    private static readonly HashSet<string> RawExtensions = new(StringComparer.OrdinalIgnoreCase)
    {
        ".cr2", ".cr3", ".crw", ".nef", ".nrw", ".arw", ".srf", ".sr2", ".dng", ".raf", ".orf", ".rw2", ".pef",
        ".srw", ".x3f", ".3fr", ".erf", ".kdc", ".mrw", ".raw", ".iiq", ".rwl",
    };

    public static bool IsRaw(string? path) => RawExtensions.Contains(Path.GetExtension(path ?? ""));

    public int Total => total;
    /// <summary>The new photos.</summary>
    public List<int> Made { get; } = [];
    public int Failed { get; private set; }
    public string Reason { get; private set; } = "";
    /// <summary>Of the photo being worked on.</summary>
    public double Fraction { get; set; }
    public bool Cancelled { get; set; }

    public int Tried => Made.Count + Failed;
    public bool Over => Cancelled || Tried >= total;

    public void Finished(int id) { Made.Add(id); Fraction = 0; }

    public void WentWrong(string why)
    {
        Failed++;
        Fraction = 0;
        if (Reason.Length == 0) Reason = why;
    }

    /// <summary>For the bar.</summary>
    public (string Text, double Fraction) Progress()
    {
        var part = total > 0 ? Math.Min(Tried + Fraction, total) / total : 0;
        return (total == 1 ? $"Denoising, {(int)(part * 100)}%" : $"Denoising {Math.Min(Tried + 1, total)} of {total}", part);
    }

    public string Summary()
    {
        var n = Made.Count;
        if (n == 0 && Failed > 0) return "Could not denoise: " + Reason;
        if (Cancelled && Tried < total) return total == 1 ? "Denoise stopped" : $"Denoise stopped after {n} of {total} photos";
        if (Failed > 0) return $"Denoised {n} of {total} photos. The first problem: {Reason}";
        return n == 1 ? "The denoised photo is ready" : $"{n} denoised photos are ready";
    }
}
