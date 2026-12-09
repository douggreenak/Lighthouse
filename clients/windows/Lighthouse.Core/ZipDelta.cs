using System.IO.Compression;
using System.Text;

namespace Lighthouse.Core;

/// <summary>One entry of a zip's central directory.</summary>
public sealed record ZipEntryInfo(string Name, int Method, uint Crc, long CompressedSize, long Size, long HeaderOffset, uint ExternalAttributes)
{
    public bool IsDirectory => Name.EndsWith('/');
    public bool IsSymlink => ((ExternalAttributes >> 16) & 0xF000) == 0xA000;
    public int UnixMode => (int)((ExternalAttributes >> 16) & 0xFFF);
}

/// <summary>Reads bytes [offset, offset + length) of a remote file.</summary>
public delegate Task<byte[]> RangeFetch(long offset, long length, CancellationToken ct);

/// <summary>An update that downloads only what changed. The release's package is a zip; its central directory
/// (a few hundred KB at its end) lists every file with a CRC-32, so the files already installed can be compared
/// with it, and only the ones that differ are fetched, each by an HTTP range request for its own bytes.
/// Nothing needs to be published beside the zip.</summary>
public static class ZipDelta
{
    private static readonly uint[] CrcTable = BuildTable();

    private static uint[] BuildTable()
    {
        var t = new uint[256];
        for (uint n = 0; n < 256; n++)
        {
            var c = n;
            for (var k = 0; k < 8; k++) c = (c & 1) != 0 ? 0xEDB88320u ^ (c >> 1) : c >> 1;
            t[n] = c;
        }
        return t;
    }

    public static uint Crc32(uint crc, ReadOnlySpan<byte> data)
    {
        crc = ~crc;
        foreach (var b in data) crc = CrcTable[(crc ^ b) & 0xFF] ^ (crc >> 8);
        return ~crc;
    }

    public static uint Crc32OfFile(string path)
    {
        using var fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read, 1 << 16);
        var buf = new byte[1 << 16];
        uint crc = 0;
        int n;
        while ((n = fs.Read(buf, 0, buf.Length)) > 0) crc = Crc32(crc, buf.AsSpan(0, n));
        return crc;
    }

    /// <summary>The zip's file list, from the end of the file only.</summary>
    public static async Task<List<ZipEntryInfo>> ReadDirectoryAsync(long zipSize, RangeFetch fetch, CancellationToken ct = default)
    {
        var tailLen = Math.Min(zipSize, 1 << 17);
        var tail = await fetch(zipSize - tailLen, tailLen, ct);
        var eocd = -1;
        for (var i = tail.Length - 22; i >= 0; i--)
            if (tail[i] == 0x50 && tail[i + 1] == 0x4b && tail[i + 2] == 5 && tail[i + 3] == 6) { eocd = i; break; }
        if (eocd < 0) throw new InvalidDataException("This is not a zip file.");
        long count = BitConverter.ToUInt16(tail, eocd + 10);
        long cdSize = BitConverter.ToUInt32(tail, eocd + 12);
        long cdOffset = BitConverter.ToUInt32(tail, eocd + 16);
        if (count == 0xFFFF || cdSize == 0xFFFFFFFF || cdOffset == 0xFFFFFFFF)
        {
            // zip64: the locator just before the end record points at the real one
            var loc = eocd - 20;
            if (loc < 0 || BitConverter.ToUInt32(tail, loc) != 0x07064b50) throw new InvalidDataException("The zip's directory is unreadable.");
            var rec = BitConverter.ToInt64(tail, loc + 8);
            var b = await fetch(rec, 56, ct);
            if (BitConverter.ToUInt32(b, 0) != 0x06064b50) throw new InvalidDataException("The zip's directory is unreadable.");
            count = BitConverter.ToInt64(b, 32);
            cdSize = BitConverter.ToInt64(b, 40);
            cdOffset = BitConverter.ToInt64(b, 48);
        }
        var tailStart = zipSize - tailLen;
        byte[] cd;
        if (cdOffset >= tailStart) cd = tail.AsSpan((int)(cdOffset - tailStart), (int)cdSize).ToArray();
        else cd = await fetch(cdOffset, cdSize, ct);
        return ParseDirectory(cd, count);
    }

    public static List<ZipEntryInfo> ParseDirectory(byte[] cd, long count)
    {
        var list = new List<ZipEntryInfo>();
        var p = 0;
        for (long i = 0; i < count; i++)
        {
            if (p + 46 > cd.Length || BitConverter.ToUInt32(cd, p) != 0x02014b50) throw new InvalidDataException("The zip's directory is damaged.");
            int method = BitConverter.ToUInt16(cd, p + 10);
            var crc = BitConverter.ToUInt32(cd, p + 16);
            long csize = BitConverter.ToUInt32(cd, p + 20);
            long size = BitConverter.ToUInt32(cd, p + 24);
            int nlen = BitConverter.ToUInt16(cd, p + 28), elen = BitConverter.ToUInt16(cd, p + 30), clen = BitConverter.ToUInt16(cd, p + 32);
            var attrs = BitConverter.ToUInt32(cd, p + 38);
            long off = BitConverter.ToUInt32(cd, p + 42);
            var name = Encoding.UTF8.GetString(cd, p + 46, nlen);
            var x = p + 46 + nlen;
            for (var end = x + elen; x + 4 <= end;)
            {
                int id = BitConverter.ToUInt16(cd, x), len = BitConverter.ToUInt16(cd, x + 2);
                if (id == 1)
                {
                    var q = x + 4;
                    if (size == 0xFFFFFFFF) { size = BitConverter.ToInt64(cd, q); q += 8; }
                    if (csize == 0xFFFFFFFF) { csize = BitConverter.ToInt64(cd, q); q += 8; }
                    if (off == 0xFFFFFFFF) off = BitConverter.ToInt64(cd, q);
                }
                x += 4 + len;
            }
            list.Add(new ZipEntryInfo(name, method, crc, csize, size, off, attrs));
            p += 46 + nlen + elen + clen;
        }
        return list;
    }

    private static string SafeName(string name)
    {
        var n = name.Replace('\\', '/');
        if (n.StartsWith('/') || n.Contains(':') || n.Split('/').Contains("..")) throw new InvalidDataException($"The package has an unsafe path: {name}");
        return n;
    }

    /// <summary>The files that are not already installed as they are in the zip (missing, another size or another CRC).</summary>
    public static List<ZipEntryInfo> Changed(IEnumerable<ZipEntryInfo> entries, string root)
    {
        var need = new List<ZipEntryInfo>();
        foreach (var e in entries)
        {
            if (e.IsDirectory) continue;
            var path = Path.Combine(root, SafeName(e.Name).Replace('/', Path.DirectorySeparatorChar));
            try
            {
                var fi = new FileInfo(path);
                if (fi.Exists && fi.Length == e.Size && Crc32OfFile(path) == e.Crc) continue;
            }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
            need.Add(e);
        }
        return need;
    }

    /// <summary>Fetch and unpack just <paramref name="entries"/> into <paramref name="stagedRoot"/>, each checked against its CRC-32.</summary>
    public static async Task DownloadAsync(IReadOnlyList<ZipEntryInfo> entries, RangeFetch fetch, string stagedRoot,
        IProgress<double>? progress = null, CancellationToken ct = default, int parallel = 6)
    {
        const int Slack = 256;          // room for a local header's extra field, which can differ from the directory's
        const long MaxGap = 256 * 1024; // neighbours closer than this are fetched in one request
        const long MaxRun = 24L * 1024 * 1024;

        // runs of entries that lie close together in the zip
        var sorted = entries.OrderBy(e => e.HeaderOffset).ToList();
        var runs = new List<List<ZipEntryInfo>>();
        List<ZipEntryInfo>? cur = null;
        long curEnd = 0, curStart = 0;
        foreach (var e in sorted)
        {
            var end = e.HeaderOffset + 30 + Encoding.UTF8.GetByteCount(e.Name) + Slack + e.CompressedSize;
            if (cur is not null && e.HeaderOffset - curEnd <= MaxGap && end - curStart <= MaxRun) { cur.Add(e); curEnd = end; }
            else { cur = new List<ZipEntryInfo> { e }; runs.Add(cur); curStart = e.HeaderOffset; curEnd = end; }
        }

        var total = Math.Max(1, sorted.Sum(e => e.CompressedSize));
        long done = 0;
        using var gate = new SemaphoreSlim(parallel);
        await Task.WhenAll(runs.Select(async run =>
        {
            await gate.WaitAsync(ct);
            try
            {
                var start = run[0].HeaderOffset;
                var last = run[^1];
                var stop = last.HeaderOffset + 30 + Encoding.UTF8.GetByteCount(last.Name) + Slack + last.CompressedSize;
                var block = await fetch(start, stop - start, ct);
                foreach (var e in run)
                {
                    var at = (int)(e.HeaderOffset - start);
                    if (at + 30 > block.Length || BitConverter.ToUInt32(block, at) != 0x04034b50) throw new InvalidDataException($"The package's data for {e.Name} is not where its directory says.");
                    int nlen = BitConverter.ToUInt16(block, at + 26), elen = BitConverter.ToUInt16(block, at + 28);
                    var data = at + 30 + nlen + elen;
                    byte[] bytes;
                    if (data + e.CompressedSize <= block.Length) bytes = block.AsSpan(data, (int)e.CompressedSize).ToArray();
                    else bytes = await fetch(e.HeaderOffset + 30 + nlen + elen, e.CompressedSize, ct);
                    var raw = Unpack(e, bytes);
                    var dest = Path.Combine(stagedRoot, SafeName(e.Name).Replace('/', Path.DirectorySeparatorChar));
                    Directory.CreateDirectory(Path.GetDirectoryName(dest)!);
                    await File.WriteAllBytesAsync(dest, raw, ct);
                    progress?.Report(Math.Min(1.0, (double)Interlocked.Add(ref done, e.CompressedSize) / total));
                }
            }
            finally { gate.Release(); }
        }));
    }

    private static byte[] Unpack(ZipEntryInfo e, byte[] bytes)
    {
        byte[] raw;
        if (e.Method == 0) raw = bytes;
        else if (e.Method == 8)
        {
            using var src = new MemoryStream(bytes);
            using var inflate = new DeflateStream(src, CompressionMode.Decompress);
            using var ms = new MemoryStream((int)Math.Min(e.Size, int.MaxValue));
            inflate.CopyTo(ms);
            raw = ms.ToArray();
        }
        else throw new InvalidDataException($"{e.Name} uses a compression method this updater does not know.");
        if (raw.Length != e.Size || Crc32(0, raw) != e.Crc) throw new InvalidDataException($"{e.Name} did not arrive intact.");
        return raw;
    }
}
