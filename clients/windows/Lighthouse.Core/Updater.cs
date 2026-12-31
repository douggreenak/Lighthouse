using System.Diagnostics;
using System.IO.Compression;
using System.Security.Cryptography;
using System.Text.Json;

namespace Lighthouse.Core;

/// <summary>What the newest GitHub release offers this platform.</summary>
public sealed record ReleaseInfo(string Tag, Version Version, string Notes, string AssetName, string AssetUrl, long Size, string? Sha256);

/// <summary>In-app updates from the project's GitHub releases: check, download (checked against the
/// digest GitHub reports) and swap the files in after the app has quit. Nothing opens a browser.</summary>
public static class Updater
{
    public const string DefaultApi = "https://api.github.com/repos/douggreenak/Lighthouse/releases?per_page=20";
    /// <summary>The release's Windows package is the installer, Lighthouse-VERSION-win64-setup.exe.</summary>
    public const string AssetName = "-win64-setup.exe";

    /// <summary>The running build's version: the assembly version the release workflow stamps from the tag.</summary>
    public static Version Current(System.Reflection.Assembly? asm = null)
    {
        var v = (asm ?? typeof(Updater).Assembly).GetName().Version;
        return v is null ? new Version(0, 0) : new Version(v.Major, v.Minor, Math.Max(v.Build, 0));
    }

    public static bool TryParseTag(string tag, out Version version)
    {
        var s = tag.TrimStart('v', 'V');
        var cut = s.IndexOfAny(new[] { '-', '+', '~' });
        if (cut >= 0) s = s[..cut];
        if (Version.TryParse(s, out var v) && v is not null)
        {
            version = new Version(v.Major, v.Minor, Math.Max(v.Build, 0));
            return true;
        }
        version = new Version(0, 0);
        return false;
    }

    /// <summary>Read GitHub's "latest release" JSON. Null when the release has no package for this platform.</summary>
    public static ReleaseInfo? Parse(string json, string assetSuffix = AssetName)
    {
        using var doc = JsonDocument.Parse(json);
        var root = doc.RootElement;
        var tag = root.GetProperty("tag_name").GetString() ?? "";
        if (!TryParseTag(tag, out var version)) return null;
        var notes = root.TryGetProperty("body", out var b) ? b.GetString() ?? "" : "";
        if (!root.TryGetProperty("assets", out var assets)) return null;
        foreach (var a in assets.EnumerateArray())
        {
            var assetName = a.GetProperty("name").GetString() ?? "";
            if (!assetName.EndsWith(assetSuffix, StringComparison.Ordinal)) continue;
            string? sha = null;
            if (a.TryGetProperty("digest", out var d) && d.GetString() is { } dg && dg.StartsWith("sha256:"))
                sha = dg["sha256:".Length..];
            return new ReleaseInfo(tag, version, notes, assetName, a.GetProperty("browser_download_url").GetString() ?? "",
                a.GetProperty("size").GetInt64(), sha);
        }
        return null;
    }

    private static HttpClient Client()
    {
        var c = new HttpClient { Timeout = TimeSpan.FromMinutes(30) };
        c.DefaultRequestHeaders.UserAgent.ParseAdd("Lighthouse-updater");
        c.DefaultRequestHeaders.Accept.ParseAdd("application/vnd.github+json");
        return c;
    }

    /// <summary>The newer release, or null when this build is current.</summary>
    public static async Task<ReleaseInfo?> CheckAsync(Version current, string? api = null, CancellationToken ct = default)
    {
        api ??= Environment.GetEnvironmentVariable("LIGHTHOUSE_UPDATE_URL") ?? DefaultApi;
        using var http = Client();
        var json = await http.GetStringAsync(api, ct);
        var rel = Newest(json);
        return rel is not null && rel.Version > current ? rel : null;
    }

    /// <summary>The newest published release that has a package for this platform, from GitHub's list of releases (or one
    /// release). Newest by version, not by date; a release still missing this platform's package (the others are
    /// uploaded a little later), a draft or a pre-release is passed over, so none of them hides a good one.</summary>
    public static ReleaseInfo? Newest(string json, string assetSuffix = AssetName)
    {
        using var doc = JsonDocument.Parse(json);
        var items = doc.RootElement.ValueKind == JsonValueKind.Array ? doc.RootElement.EnumerateArray().ToArray()
                                                                      : new[] { doc.RootElement };
        ReleaseInfo? best = null;
        foreach (var item in items)
        {
            if (item.ValueKind != JsonValueKind.Object) continue;
            if (item.TryGetProperty("draft", out var d) && d.ValueKind == JsonValueKind.True) continue;
            if (item.TryGetProperty("prerelease", out var pr) && pr.ValueKind == JsonValueKind.True) continue;
            var rel = Parse(item.GetRawText(), assetSuffix);
            if (rel is not null && rel.Size > 0 && (best is null || rel.Version > best.Version)) best = rel;
        }
        return best;
    }

    /// <summary>Download the package into <paramref name="dir"/> and check it. Returns the file path.</summary>
    public static async Task<string> DownloadAsync(ReleaseInfo rel, string dir, IProgress<double>? progress = null, CancellationToken ct = default)
    {
        Directory.CreateDirectory(dir);
        var path = Path.Combine(dir, rel.AssetName);
        using var http = Client();
        using var resp = await http.GetAsync(rel.AssetUrl, HttpCompletionOption.ResponseHeadersRead, ct);
        resp.EnsureSuccessStatusCode();
        var total = resp.Content.Headers.ContentLength ?? rel.Size;
        using (var src = await resp.Content.ReadAsStreamAsync(ct))
        using (var dst = File.Create(path))
        {
            var buf = new byte[1 << 20];
            long done = 0;
            int n;
            while ((n = await src.ReadAsync(buf, ct)) > 0)
            {
                await dst.WriteAsync(buf.AsMemory(0, n), ct);
                done += n;
                if (total > 0) progress?.Report((double)done / total);
            }
        }
        if (!Verify(path, rel))
        {
            File.Delete(path);
            throw new InvalidDataException("The download does not match the checksum GitHub published. It was discarded.");
        }
        return path;
    }

    /// <summary>A range fetcher over the release's package. Throws when the server answers with the whole file instead of the part.</summary>
    public static RangeFetch HttpRange(HttpClient http, string url, long size) => async (offset, length, ct) =>
    {
        length = Math.Min(length, size - offset);
        using var req = new HttpRequestMessage(HttpMethod.Get, url);
        req.Headers.Range = new System.Net.Http.Headers.RangeHeaderValue(offset, offset + length - 1);
        req.Headers.AcceptEncoding.Clear();
        using var resp = await http.SendAsync(req, HttpCompletionOption.ResponseHeadersRead, ct);
        if (resp.StatusCode != System.Net.HttpStatusCode.PartialContent) throw new HttpRequestException("The server does not serve parts of the package.");
        var bytes = await resp.Content.ReadAsByteArrayAsync(ct);
        if (bytes.Length != length) throw new HttpRequestException("The server sent a different part than was asked for.");
        return bytes;
    };

    /// <summary>The share of the package a delta may be before the whole package is the better download.</summary>
    public const double DeltaWorthwhile = 0.6;

    /// <summary>Fetch only the files of the package that differ from what is installed in <paramref name="installDir"/>.
    /// Returns the folder holding just those files (lay it over the install), or null when a delta is not possible
    /// or would not save enough; the caller then downloads the whole package.</summary>
    public static async Task<string?> DownloadDeltaAsync(ReleaseInfo rel, string installDir, string workDir,
        IProgress<double>? progress = null, CancellationToken ct = default, RangeFetch? fetch = null)
    {
        try
        {
            using var http = Client();
            fetch ??= HttpRange(http, rel.AssetUrl, rel.Size);
            var entries = await ZipDelta.ReadDirectoryAsync(rel.Size, fetch, ct);
            var changed = await Task.Run(() => ZipDelta.Changed(entries, installDir), ct);
            if (changed.Sum(e => e.CompressedSize) > rel.Size * DeltaWorthwhile) return null;
            var staged = Path.Combine(workDir, "staged");
            if (Directory.Exists(staged)) Directory.Delete(staged, true);
            Directory.CreateDirectory(staged);
            await ZipDelta.DownloadAsync(changed, fetch, staged, progress, ct);
            return staged;
        }
        catch (Exception ex) when (ex is HttpRequestException or InvalidDataException or IOException)
        {
            return null;    // anything unexpected: the whole package is the safe way
        }
    }

    /// <summary>The same as <see cref="Stage"/> for files already unpacked into <paramref name="staged"/>.</summary>
    public static void StageFolder(string staged, string installDir, string exeName, int pid, string workDir)
    {
        var script = Path.Combine(workDir, "apply-update.ps1");
        WriteScript(script, ScriptText(staged, installDir, exeName, pid));
        var args = $"-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File \"{script}\"";
        if (IsWritable(installDir))
            Process.Start(new ProcessStartInfo("powershell.exe", args) { UseShellExecute = false, CreateNoWindow = true });
        else
            Process.Start(new ProcessStartInfo("powershell.exe", args) { UseShellExecute = true, Verb = "runas", WindowStyle = ProcessWindowStyle.Hidden });
    }

    public static bool Verify(string path, ReleaseInfo rel)
    {
        if (new FileInfo(path).Length != rel.Size) return false;
        if (rel.Sha256 is null) return true;
        using var fs = File.OpenRead(path);
        var hex = Convert.ToHexString(SHA256.HashData(fs));
        return string.Equals(hex, rel.Sha256, StringComparison.OrdinalIgnoreCase);
    }

    /// <summary>Unpack the package beside the install, write a small script that waits for this process to
    /// exit, copies the new files over the old ones and starts the app again, and launch it. The caller then quits.</summary>
    public static void Stage(string zipPath, string installDir, string exeName, int pid, string workDir)
    {
        var staged = Path.Combine(workDir, "staged");
        if (Directory.Exists(staged)) Directory.Delete(staged, true);
        ZipFile.ExtractToDirectory(zipPath, staged);
        var script = Path.Combine(workDir, "apply-update.ps1");
        WriteScript(script, ScriptText(staged, installDir, exeName, pid));
        var args = $"-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File \"{script}\"";
        // an all-users install (Program Files) is not writable by a normal user: ask Windows for permission
        if (IsWritable(installDir))
            Process.Start(new ProcessStartInfo("powershell.exe", args) { UseShellExecute = false, CreateNoWindow = true });
        else
            Process.Start(new ProcessStartInfo("powershell.exe", args) { UseShellExecute = true, Verb = "runas", WindowStyle = ProcessWindowStyle.Hidden });
    }

    /// <summary>Run the downloaded installer silently once this process has exited, over the install it came from (it keeps
    /// to the same all-users or current-user choice), then start the app again. The caller then quits.</summary>
    public static void StageInstaller(string setupPath, string installDir, string exeName, int pid, string workDir)
    {
        var script = Path.Combine(workDir, "apply-update.ps1");
        WriteScript(script, InstallerScriptText(setupPath, installDir, exeName, pid));
        var args = $"-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File \"{script}\"";
        Process.Start(new ProcessStartInfo("powershell.exe", args) { UseShellExecute = false, CreateNoWindow = true });
    }

    // with a byte order mark: without it Windows PowerShell reads the script in the ANSI code page, and a folder
    // name with accented or non-Latin letters comes out wrong
    public static void WriteScript(string path, string text) => File.WriteAllText(path, text, new System.Text.UTF8Encoding(true));

    public static string InstallerScriptText(string setupPath, string installDir, string exeName, int pid)
    {
        static string Q(string s) => "'" + s.Replace("'", "''") + "'";
        var dir = installDir.Replace("\"", "");
        return $@"try {{ Wait-Process -Id {pid} -Timeout 120 -ErrorAction SilentlyContinue }} catch {{}}
Start-Sleep -Milliseconds 500
$p = Start-Process -FilePath {Q(setupPath)} -ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/CLOSEAPPLICATIONS',{Q("/DIR=\"" + dir + "\"")} -Wait -PassThru
Remove-Item {Q(setupPath)} -Force -ErrorAction SilentlyContinue
Start-Process -FilePath {Q(Path.Combine(installDir, exeName))}
";
    }

    public static bool IsWritable(string dir)
    {
        try
        {
            var probe = Path.Combine(dir, $".write-test-{Environment.ProcessId}");
            File.WriteAllText(probe, "");
            File.Delete(probe);
            return true;
        }
        catch { return false; }
    }

    public static string ScriptText(string staged, string installDir, string exeName, int pid)
    {
        static string Q(string s) => "'" + s.Replace("'", "''") + "'";
        return $@"$ErrorActionPreference = 'Stop'
try {{ Wait-Process -Id {pid} -Timeout 120 -ErrorAction SilentlyContinue }} catch {{}}
Start-Sleep -Milliseconds 500
$null = robocopy {Q(staged)} {Q(installDir)} /E /IS /IT /R:5 /W:2 /NFL /NDL /NJH /NJS
if ($LASTEXITCODE -ge 8) {{ exit 1 }}
Remove-Item {Q(staged)} -Recurse -Force -ErrorAction SilentlyContinue
Start-Process -FilePath {Q(Path.Combine(installDir, exeName))}
";
    }
}
