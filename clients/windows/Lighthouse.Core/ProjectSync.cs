using System.Globalization;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace Lighthouse.Core;

/// <summary>A project on a network share. The catalog is a database, and a database does not work over SMB (file locks that
/// do not lock, writes that arrive late), so the engine uses a copy on this computer's disk (<see cref="Project.ConfigDir"/>)
/// and the copy on the share (<see cref="Project.Remote"/>) is brought up to date when the project is closed. The same scheme
/// as clients/linux/lighthouse_gtk/projects.py.</summary>
public static class ProjectSync
{
    public const string StampName = ".lighthouse-sync.json";
    private static readonly string[] Databases = ["data.db", "library.db"];

    /// <summary>True for a UNC path or a drive mapped to a share. LIGHTHOUSE_FORCE_NETWORK=1 says yes (for tests).</summary>
    public static bool IsNetworkPath(string path)
    {
        if (Environment.GetEnvironmentVariable("LIGHTHOUSE_FORCE_NETWORK") == "1") return true;
        if (path.StartsWith(@"\\") || path.StartsWith("//")) return true;
        try
        {
            var root = Path.GetPathRoot(Path.GetFullPath(path));
            return !string.IsNullOrEmpty(root) && new DriveInfo(root).DriveType == DriveType.Network;
        }
        catch (Exception ex) when (ex is ArgumentException or IOException or UnauthorizedAccessException) { return false; }
    }

    /// <summary>Where the engine keeps the catalog of a project that is on a network share: on this computer's disk.</summary>
    public static string WorkDir(string projectFile, string? baseDir = null)
    {
        baseDir ??= Environment.GetEnvironmentVariable("LIGHTHOUSE_DATA_DIR")
                    ?? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Lighthouse");
        var stem = Path.GetFileNameWithoutExtension(projectFile);
        var hash = Convert.ToHexString(SHA1.HashData(Encoding.UTF8.GetBytes(Path.GetFullPath(projectFile)))).ToLowerInvariant()[..10];
        return Path.Combine(baseDir, "network-libraries", $"{stem}-{hash}.library");
    }

    /// <summary>The file's text, giving up on a share that has stopped answering (an IOException then).</summary>
    public static string ReadText(string path)
    {
        var read = Task.Run(() => File.ReadAllText(path));
        try
        {
            if (!read.Wait(TimeSpan.FromSeconds(8))) throw new IOException("the share is not answering");
        }
        catch (AggregateException e) when (e.InnerException is IOException or UnauthorizedAccessException) { throw e.InnerException; }
        return read.Result;
    }

    /// <summary>True when this computer keeps a copy of the library of the project at `path`, one on a share.</summary>
    public static bool HasLocalCopy(string path) => File.Exists(Path.Combine(WorkDir(path), "library.db"));

    private static bool Readable(string path)
    {
        try { ReadText(path); return true; }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { return false; }
    }

    /// <summary>The files that make up a library's state: not caches, backups, locks or the engine's own scratch.</summary>
    private static bool IsStateFile(string name) =>
        !(name.StartsWith('.') && name != StampName) && !name.Contains("lock", StringComparison.OrdinalIgnoreCase) && !name.EndsWith(".tmp-lh");

    /// <summary>What the catalog databases in `folder` look like now: name, size and whole-second mtime of each.</summary>
    private static List<string> Signature(string folder)
    {
        var sig = new List<string>();
        foreach (var name in Databases)
        {
            var f = new FileInfo(Path.Combine(folder, name));
            if (f.Exists) sig.Add(string.Create(CultureInfo.InvariantCulture, $"{name}|{f.Length}|{new DateTimeOffset(f.LastWriteTimeUtc).ToUnixTimeSeconds()}"));
        }
        return sig;
    }

    /// <summary>Copy the state files of `src` into `dst`, each written aside and renamed so a broken link leaves the old one.</summary>
    private static void CopyFiles(string src, string dst, Action<string>? progress = null)
    {
        Directory.CreateDirectory(dst);
        var files = new DirectoryInfo(src).GetFiles().Where(f => f.Name != StampName && IsStateFile(f.Name)).OrderBy(f => f.Name).ToList();
        var total = Math.Max(1, files.Sum(f => f.Length));
        long done = 0;
        foreach (var f in files)
        {
            var tmp = Path.Combine(dst, f.Name + ".tmp-lh");
            using (var fin = f.OpenRead())
            using (var fout = File.Create(tmp))
            {
                var buf = new byte[8 << 20];            // big reads: each one is a round trip on a share
                int n;
                while ((n = fin.Read(buf, 0, buf.Length)) > 0)
                {
                    fout.Write(buf, 0, n);
                    done += n;
                    progress?.Invoke($"Copying the catalog: {done >> 20} of {total >> 20} MB");
                }
            }
            File.SetLastWriteTimeUtc(tmp, f.LastWriteTimeUtc);
            File.Move(tmp, Path.Combine(dst, f.Name), true);
        }
    }

    private static (List<string> Remote, List<string> Local)? ReadStamp(string folder)
    {
        try
        {
            if (JsonNode.Parse(File.ReadAllText(Path.Combine(folder, StampName))) is not JsonObject o) return null;
            List<string> Get(string k) => (o[k] as JsonArray)?.Select(x => x?.GetValue<string>() ?? "").ToList() ?? [];
            return (Get("remote"), Get("local"));
        }
        catch (Exception ex) when (ex is IOException or JsonException or InvalidOperationException or UnauthorizedAccessException) { return null; }
    }

    private static void WriteStamp(Project p)
    {
        var o = new JsonObject
        {
            ["remote"] = new JsonArray(Signature(p.Remote!).Select(s => (JsonNode)s).ToArray()),
            ["local"] = new JsonArray(Signature(p.ConfigDir).Select(s => (JsonNode)s).ToArray()),
            ["synced"] = DateTimeOffset.UtcNow.ToUnixTimeSeconds(),
        };
        File.WriteAllText(Path.Combine(p.ConfigDir, StampName), o.ToJsonString());
    }

    /// <summary>Before the engine opens a project that is on a network share: make sure the copy on this computer's disk is
    /// the right one. Returns a sentence for the user when something needed their attention. Projects on a local disk need
    /// nothing. Throws <see cref="ProjectException"/> when the share cannot be read.</summary>
    public static string? Prepare(Project p, Action<string>? progress = null)
    {
        if (p.Remote is null) return null;
        if (p.Path is { } file && !Readable(file) && HasLocalCopy(file))
            return "The project's share or drive cannot be reached, so the copy on this computer is open. It is written back when the project is closed with the share connected.";
        try
        {
            Directory.CreateDirectory(p.ConfigDir);
            var remote = Signature(p.Remote);
            var local = Signature(p.ConfigDir);
            var stamp = ReadStamp(p.ConfigDir);
            if (remote.Count == 0) return null;                  // nothing on the share yet: the local copy is the project
            if (stamp is null || local.Count == 0) CopyFiles(p.Remote, p.ConfigDir, progress);          // first time on this computer
            else if (remote.SequenceEqual(stamp.Value.Remote)) return null;                               // the share is as it was
            else if (local.SequenceEqual(stamp.Value.Local)) CopyFiles(p.Remote, p.ConfigDir, progress); // changed on the share only: take it
            else
            {
                // edited on both sides since they last met: the share's wins, and what was here is kept beside it
                var aside = p.ConfigDir.TrimEnd('\\', '/') + ".conflict-" + DateTime.Now.ToString("yyyyMMdd-HHmmss", CultureInfo.InvariantCulture);
                CopyTree(p.ConfigDir, aside);
                CopyFiles(p.Remote, p.ConfigDir, progress);
                WriteStamp(p);
                return "This project was changed on the share by someone else while it was edited here. The share's version is open; "
                       + "the version from this computer is kept in " + aside;
            }
            WriteStamp(p);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            throw new ProjectException("Could not read the project on the network share: " + ex.Message);
        }
        return null;
    }

    private static void CopyTree(string from, string to)
    {
        Directory.CreateDirectory(to);
        foreach (var f in Directory.GetFiles(from)) File.Copy(f, Path.Combine(to, Path.GetFileName(f)), true);
        foreach (var d in Directory.GetDirectories(from))
            if (Path.GetFileName(d) is not ("cache" or "backups")) CopyTree(d, Path.Combine(to, Path.GetFileName(d)));
    }

    /// <summary>After the engine has closed: write this computer's copy of the library back to the share. True when written.</summary>
    public static bool Push(Project p)
    {
        if (p.Remote is null) return false;
        try
        {
            // not there: an unmounted share leaves an empty folder, and writing into that would only look like saving
            if (p.Path is { } file && !Readable(file)) return false;
            // changed there since the two last met: left alone, and Prepare sorts it out the next time
            var stamp = ReadStamp(p.ConfigDir);
            var theirs = Signature(p.Remote);
            if (theirs.Count > 0 && stamp is { } met && !theirs.SequenceEqual(met.Remote)) return false;
            CopyFiles(p.ConfigDir, p.Remote);
            WriteStamp(p);
            return true;
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { return false; }    // the share is away: the next open pushes it
    }
}
