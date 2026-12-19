namespace Lighthouse.Core;

/// <summary>Noticing a camera card: which folder to import from and how many pictures it holds. The same rules as the
/// Linux client's cards.py and the Mac client's Cards.swift.</summary>
public static class Cards
{
    public static readonly HashSet<string> PictureExtensions = new(StringComparer.OrdinalIgnoreCase)
    {
        ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".heic", ".heif", ".avif", ".jxl", ".webp",
        ".cr2", ".cr3", ".crw", ".nef", ".nrw", ".arw", ".srf", ".sr2", ".dng", ".raf", ".orf", ".rw2", ".pef",
        ".srw", ".x3f", ".3fr", ".erf", ".kdc", ".mrw", ".raw", ".iiq", ".rwl",
    };

    /// <summary>A card holds a few thousand pictures; counting stops well past that.</summary>
    public const int MaxScan = 20000;

    public static bool IsPicture(string name) => !name.StartsWith('.') && PictureExtensions.Contains(Path.GetExtension(name));

    /// <summary>Pictures under the folder (a card has them one or two levels down, in DCIM\100CANON), up to the limit.</summary>
    public static int CountPictures(string folder, int limit = MaxScan)
    {
        var n = 0;
        try
        {
            foreach (var f in Directory.EnumerateFiles(folder, "*", SearchOption.AllDirectories))
                if (IsPicture(Path.GetFileName(f)) && ++n >= limit) return limit;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
        return n;
    }

    /// <summary>The folder to import from when something is mounted at <paramref name="root"/>, and its picture count; null
    /// when it is not a camera card. A card has a DCIM folder (any case); an external drive full of pictures is a
    /// library, not a card.</summary>
    public static (string Folder, int Count)? Source(string? root)
    {
        if (string.IsNullOrEmpty(root) || !Directory.Exists(root)) return null;
        try
        {
            foreach (var dir in Directory.EnumerateDirectories(root))
            {
                if (!string.Equals(Path.GetFileName(dir), "DCIM", StringComparison.OrdinalIgnoreCase)) continue;
                var n = CountPictures(dir);
                return n > 0 ? (dir, n) : null;
            }
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
        return null;
    }

    public static string Message(string? label, int count) =>
        $"{(string.IsNullOrEmpty(label) ? "A camera card" : label)} inserted: " + (count >= MaxScan ? "many photos" : $"{count} photo{(count == 1 ? "" : "s")}");
}
