using System.IO.Compression;
using System.Text;
using Lighthouse.Core;
using Xunit;

namespace Lighthouse.Core.Tests;

public class ZipDeltaTests : IDisposable
{
    private readonly string _root = Path.Combine(Path.GetTempPath(), "lh-zipdelta-" + Guid.NewGuid().ToString("N"));

    public ZipDeltaTests() => Directory.CreateDirectory(_root);
    public void Dispose() { try { Directory.Delete(_root, true); } catch (IOException) { } }

    private static byte[] Zip(Dictionary<string, byte[]> files)
    {
        using var ms = new MemoryStream();
        using (var z = new ZipArchive(ms, ZipArchiveMode.Create, true))
            foreach (var (name, data) in files)
            {
                var e = z.CreateEntry(name, name.EndsWith(".bin") ? CompressionLevel.NoCompression : CompressionLevel.Optimal);
                using var s = e.Open();
                s.Write(data);
            }
        return ms.ToArray();
    }

    private static RangeFetch Serve(byte[] zip, List<(long, long)>? log = null) => (offset, length, ct) =>
    {
        length = Math.Min(length, zip.Length - offset);
        log?.Add((offset, length));
        return Task.FromResult(zip.AsSpan((int)offset, (int)length).ToArray());
    };

    private static byte[] Text(string s, int times = 200) => Encoding.UTF8.GetBytes(string.Concat(Enumerable.Repeat(s, times)));

    private Dictionary<string, byte[]> Files() => new()
    {
        ["app/a.txt"] = Text("alpha "),
        ["app/b.bin"] = Enumerable.Range(0, 5000).Select(i => (byte)(i * 7)).ToArray(),
        ["app/sub/c.txt"] = Text("gamma "),
        ["app/sub/d.txt"] = Text("delta "),
    };

    private void Install(Dictionary<string, byte[]> files)
    {
        foreach (var (name, data) in files)
        {
            var p = Path.Combine(_root, "install", name.Replace('/', Path.DirectorySeparatorChar));
            Directory.CreateDirectory(Path.GetDirectoryName(p)!);
            File.WriteAllBytes(p, data);
        }
    }

    [Fact]
    public async Task ReadsTheDirectoryFromTheEndOfTheZip()
    {
        var zip = Zip(Files());
        var log = new List<(long, long)>();
        var entries = await ZipDelta.ReadDirectoryAsync(zip.Length, Serve(zip, log));
        Assert.Equal(4, entries.Count);
        Assert.Contains(entries, e => e.Name == "app/sub/c.txt" && e.Size == Files()["app/sub/c.txt"].Length);
        Assert.Single(log);     // one request for a small zip's tail
    }

    [Fact]
    public async Task OnlyDifferingFilesAreNeededAndFetched()
    {
        var old = Files();
        Install(old);
        var now = Files();
        now["app/a.txt"] = Text("alpha changed ");          // changed
        now["app/new.txt"] = Text("fresh ");                // added
        var zip = Zip(now);

        var entries = await ZipDelta.ReadDirectoryAsync(zip.Length, Serve(zip));
        var need = ZipDelta.Changed(entries, Path.Combine(_root, "install"));
        Assert.Equal(new[] { "app/a.txt", "app/new.txt" }, need.Select(e => e.Name).OrderBy(n => n).ToArray());

        var log = new List<(long, long)>();
        var staged = Path.Combine(_root, "staged");
        await ZipDelta.DownloadAsync(need, Serve(zip, log), staged);
        Assert.Equal(now["app/a.txt"], File.ReadAllBytes(Path.Combine(staged, "app", "a.txt")));
        Assert.Equal(now["app/new.txt"], File.ReadAllBytes(Path.Combine(staged, "app", "new.txt")));
        Assert.False(File.Exists(Path.Combine(staged, "app", "sub", "c.txt")));
        Assert.True(log.Sum(r => r.Item2) < zip.Length);    // fewer bytes than the whole package
    }

    [Fact]
    public async Task NothingChangedMeansNothingToFetch()
    {
        var f = Files();
        Install(f);
        var zip = Zip(f);
        var entries = await ZipDelta.ReadDirectoryAsync(zip.Length, Serve(zip));
        Assert.Empty(ZipDelta.Changed(entries, Path.Combine(_root, "install")));
    }

    [Fact]
    public async Task ADamagedDownloadIsRefused()
    {
        var zip = Zip(Files());
        var entries = await ZipDelta.ReadDirectoryAsync(zip.Length, Serve(zip));
        var bad = zip.ToArray();
        var target = entries.First(e => e.Name == "app/b.bin");
        bad[target.HeaderOffset + 30 + target.Name.Length + 10] ^= 0xFF;   // a byte inside the stored file
        await Assert.ThrowsAsync<InvalidDataException>(() =>
            ZipDelta.DownloadAsync(new[] { target }, Serve(bad), Path.Combine(_root, "staged")));
    }

    [Fact]
    public async Task APathThatEscapesTheFolderIsRefused()
    {
        var zip = Zip(new Dictionary<string, byte[]> { ["../evil.txt"] = Text("x") });
        var entries = await ZipDelta.ReadDirectoryAsync(zip.Length, Serve(zip));
        Assert.Throws<InvalidDataException>(() => ZipDelta.Changed(entries, Path.Combine(_root, "install")));
    }

    [Fact]
    public async Task TheUpdaterStagesAFolderOfChangesOnly()
    {
        var old = Files();
        Install(old);
        var now = Files();
        now["app/sub/d.txt"] = Text("delta two ");
        var zip = Zip(now);
        var rel = new ReleaseInfo("v9.9.9", new Version(9, 9, 9), "", "x.zip", "https://x/x.zip", zip.Length, null);
        var staged = await Updater.DownloadDeltaAsync(rel, Path.Combine(_root, "install"), Path.Combine(_root, "work"), null, default, Serve(zip));
        Assert.NotNull(staged);
        Assert.Equal(new[] { Path.Combine(staged!, "app", "sub", "d.txt") }, Directory.GetFiles(staged!, "*", SearchOption.AllDirectories));
    }

    [Fact]
    public async Task WhenMostFilesChangedTheWholePackageIsTheBetterDownload()
    {
        Install(new Dictionary<string, byte[]> { ["app/a.txt"] = Text("old ") });   // nothing else installed
        var zip = Zip(Files());
        var rel = new ReleaseInfo("v9.9.9", new Version(9, 9, 9), "", "x.zip", "https://x/x.zip", zip.Length, null);
        Assert.Null(await Updater.DownloadDeltaAsync(rel, Path.Combine(_root, "install"), Path.Combine(_root, "work"), null, default, Serve(zip)));
    }
}
