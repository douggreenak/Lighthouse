using System.IO.Compression;
using Lighthouse.Core;
using Xunit;

namespace Lighthouse.Core.Tests;

public class UpdaterTests
{
    const string Json = """
        {"tag_name":"v0.5.0","body":"Notes here","assets":[
          {"name":"Lighthouse-0.5.0-win64.exe","size":5,"browser_download_url":"https://x/a.exe"},
          {"name":"Lighthouse-9.9.9-win64-setup.exe","size":3,"browser_download_url":"https://x/n.exe","digest":"sha256:ABC123"}]}
        """;

    [Fact]
    public void ReadsTheNativePackageFromTheReleaseJson()
    {
        var r = Updater.Parse(Json)!;
        Assert.Equal(new Version(0, 5, 0), r.Version);
        Assert.Equal("https://x/n.exe", r.AssetUrl);
        Assert.Equal("ABC123", r.Sha256);
        Assert.Equal("Notes here", r.Notes);
        Assert.Null(Updater.Parse(Json, "nothing.zip"));
    }

    [Fact]
    public void TheNewestReleaseWithAWindowsPackageWinsWhateverTheOrder()
    {
        const string list = """
            [{"tag_name":"v1.0.44","assets":[{"name":"Lighthouse-1.0.44-macos.dmg","size":9,"browser_download_url":"u/m"}]},
             {"tag_name":"v1.0.43","assets":[{"name":"Lighthouse-1.0.43-win64-setup.exe","size":9,"browser_download_url":"u/w43"}]},
             {"tag_name":"v1.0.45","draft":true,"assets":[{"name":"Lighthouse-1.0.45-win64-setup.exe","size":9,"browser_download_url":"u/w45"}]},
             {"tag_name":"v1.0.9","assets":[{"name":"Lighthouse-1.0.9-win64-setup.exe","size":9,"browser_download_url":"u/w9"}]}]
            """;
        Assert.Equal("v1.0.43", Updater.Newest(list)!.Tag);
        Assert.Equal("v1.0.43", Updater.Newest("""{"tag_name":"v1.0.43","assets":[{"name":"Lighthouse-1.0.43-win64-setup.exe","size":9,"browser_download_url":"u"}]}""")!.Tag);
        Assert.Null(Updater.Newest("""[{"tag_name":"v1.0.44","assets":[]}]"""));
    }

    [Fact]
    public void TheInstallerScriptWaitsRunsSetupSilentlyOverTheInstallAndStartsTheApp()
    {
        var s = Updater.InstallerScriptText(@"C:\w\Lighthouse-1-win64-setup.exe", @"C:\Apps\Light'house", "Lighthouse.exe", 42);
        Assert.Contains("Wait-Process -Id 42", s);
        Assert.Contains("/VERYSILENT", s);
        Assert.Contains("Light''house", s);
        Assert.Contains("Lighthouse.exe'", s);   // the path separator is the platform's
    }

    [Theory]
    [InlineData("v0.5.0", 0, 5, 0)]
    [InlineData("0.10.2", 0, 10, 2)]
    [InlineData("v1.0-rc1", 1, 0, 0)]
    public void TagsBecomeVersions(string tag, int a, int b, int c)
    {
        Assert.True(Updater.TryParseTag(tag, out var v));
        Assert.Equal(new Version(a, b, c), v);
        Assert.True(new Version(0, 10, 0) > new Version(0, 9, 0));   // numeric, not text, order
    }

    [Fact]
    public void RejectsABadTag() => Assert.False(Updater.TryParseTag("nightly", out _));

    [Fact]
    public void VerifyChecksSizeAndDigest()
    {
        var f = Path.GetTempFileName();
        File.WriteAllBytes(f, new byte[] { 1, 2, 3 });
        var good = Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(new byte[] { 1, 2, 3 }));
        Assert.True(Updater.Verify(f, new ReleaseInfo("v1", new Version(1, 0), "", "a", "u", 3, good.ToLowerInvariant())));
        Assert.False(Updater.Verify(f, new ReleaseInfo("v1", new Version(1, 0), "", "a", "u", 3, "00")));
        Assert.False(Updater.Verify(f, new ReleaseInfo("v1", new Version(1, 0), "", "a", "u", 4, null)));
        File.Delete(f);
    }

    [Fact]
    public void TheApplyScriptWaitsForTheAppThenCopiesAndRestarts()
    {
        var s = Updater.ScriptText(@"C:\w\staged", @"C:\Apps\Light'house", "Lighthouse.exe", 42);
        Assert.Contains("Wait-Process -Id 42", s);
        Assert.Contains("robocopy 'C:\\w\\staged' 'C:\\Apps\\Light''house'", s);
        Assert.Contains("Start-Process -FilePath '" + Path.Combine(@"C:\Apps\Light''house", "Lighthouse.exe") + "'", s);
    }

    [Fact]
    public void TheApplyScriptReallySwapsFilesAndRestarts()
    {
        if (!OperatingSystem.IsWindows()) return;
        var root = Path.Combine(Path.GetTempPath(), "lh-upd-" + Guid.NewGuid().ToString("N"));
        var install = Path.Combine(root, "install");
        var staged = Path.Combine(root, "staged");
        Directory.CreateDirectory(install);
        Directory.CreateDirectory(Path.Combine(staged, "sub"));
        File.WriteAllText(Path.Combine(install, "data.txt"), "old");
        File.WriteAllText(Path.Combine(install, "keep.txt"), "mine");
        File.WriteAllText(Path.Combine(staged, "data.txt"), "new");
        File.WriteAllText(Path.Combine(staged, "sub", "more.txt"), "added");
        File.WriteAllText(Path.Combine(staged, "run.cmd"), "@echo started> \"%~dp0started.txt\"\r\n");
        var done = System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo("cmd.exe", "/c exit") { CreateNoWindow = true })!;
        done.WaitForExit();
        var script = Path.Combine(root, "apply.ps1");
        File.WriteAllText(script, Updater.ScriptText(staged, install, "run.cmd", done.Id));
        var p = System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo("powershell.exe",
            $"-NoProfile -ExecutionPolicy Bypass -File \"{script}\"") { CreateNoWindow = true })!;
        Assert.True(p.WaitForExit(60000));
        Assert.Equal("new", File.ReadAllText(Path.Combine(install, "data.txt")));
        Assert.Equal("mine", File.ReadAllText(Path.Combine(install, "keep.txt")));
        Assert.Equal("added", File.ReadAllText(Path.Combine(install, "sub", "more.txt")));
        Assert.False(Directory.Exists(staged));
        for (var i = 0; i < 50 && !File.Exists(Path.Combine(install, "started.txt")); i++) Thread.Sleep(100);
        Assert.True(File.Exists(Path.Combine(install, "started.txt")));
        Directory.Delete(root, true);
    }
}
