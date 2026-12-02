using System.Text.Json.Nodes;
using Lighthouse.Core;
using Xunit;

namespace Lighthouse.Core.Tests;

/// <summary>
/// Against the real engine. They run only when LIGHTHOUSE_ENGINE (the engine program) and LIGHTHOUSE_PHOTO
/// (a JPEG) are set, so CI without an engine skips them silently.
/// </summary>
public class RealEngineTests
{
    private static (string Engine, string Photo)? Setup()
    {
        var e = Environment.GetEnvironmentVariable("LIGHTHOUSE_ENGINE");
        var p = Environment.GetEnvironmentVariable("LIGHTHOUSE_PHOTO");
        return e is not null && p is not null && File.Exists(e) && File.Exists(p) ? (e, p) : null;
    }

    [Fact]
    public async Task LightroomSidecarEditsLandInTheHistory()
    {
        if (Setup() is not { } s) return;
        var dir = Path.Combine(Path.GetTempPath(), "lh-" + Guid.NewGuid().ToString("N")[..8]);
        var photos = Path.Combine(dir, "photos");
        Directory.CreateDirectory(photos);
        var photo = Path.Combine(photos, "shot.jpg");
        File.Copy(s.Photo, photo);
        File.WriteAllText(Path.Combine(photos, "shot.xmp"),
            "<x:xmpmeta><rdf:Description crs:Exposure2012=\"+0.75\" crs:Contrast2012=\"+20\" crs:Tint=\"+4\"/></x:xmpmeta>");
        try
        {
            await using var engine = await EngineClient.StartAsync(Path.Combine(dir, "cfg"), s.Engine);
            Assert.False((await engine.CallAsync("import_images", new() { ["folder"] = photos })).IsError);

            var log = new List<string>();
            var done = await Lightroom.ApplyAsync(engine, Lightroom.FromFolder(photos), log: log.Add);
            Assert.Equal(1, done["applied"]);
            Assert.Contains(log, l => l.Contains("Tint"));

            var id = (await engine.CallAsync("list_images")).Json![0]!["imgid"]!.GetValue<int>();
            var values = DevelopTable.ValuesFromHistory((await engine.CallAsync("get_history", new() { ["imgid"] = id })).Json);
            Assert.Equal(0.75, values["exposure.exposure"], 3);
            Assert.Equal(20, values["colorbalancergb.contrast"], 3);

            // a second run leaves an edited photo alone
            var again = await Lightroom.ApplyAsync(engine, Lightroom.FromFolder(photos));
            Assert.Equal(1, again["skipped"]);
        }
        finally { try { Directory.Delete(dir, true); } catch (IOException) { } }
    }

    [Fact]
    public async Task EditorSessionEditsAndPresetUndoWork()
    {
        if (Setup() is not { } s) return;
        var dir = Path.Combine(Path.GetTempPath(), "lh-" + Guid.NewGuid().ToString("N")[..8]);
        var photos = Path.Combine(dir, "photos");
        Directory.CreateDirectory(photos);
        File.Copy(s.Photo, Path.Combine(photos, "shot.jpg"));
        try
        {
            await using var engine = await EngineClient.StartAsync(Path.Combine(dir, "cfg"), s.Engine);
            await engine.CallAsync("import_images", new() { ["folder"] = photos });
            var id = (await engine.CallAsync("list_images")).Json![0]!["imgid"]!.GetValue<int>();

            var session = new EditorSession(engine, id, settleMs: 50, commitMs: 100);
            byte[]? png = null;
            session.PreviewReady += b => png = b;
            await session.LoadAsync();
            await Task.Delay(3000);
            Assert.NotNull(png);                                   // a real picture came back

            session.SetValue("exposure.exposure", 0.5);
            await session.FlushCommitAsync();
            var saved = DevelopTable.ValuesFromHistory((await engine.CallAsync("get_history", new() { ["imgid"] = id })).Json);
            Assert.Equal(0.5, saved["exposure.exposure"], 3);

            var styles = Preset.ParseList((await engine.CallAsync("list_styles", new() { ["limit"] = 50 })).Json!["styles"]);
            if (styles.Count == 0) return;
            var before = ((JsonArray)(await engine.CallAsync("get_history", new() { ["imgid"] = id })).Json!).Count;
            await session.ApplyPresetAsync(styles[0]);
            var grown = ((JsonArray)(await engine.CallAsync("get_history", new() { ["imgid"] = id })).Json!).Count;
            Assert.True(grown >= before);
            await session.UndoAsync();
            var after = ((JsonArray)(await engine.CallAsync("get_history", new() { ["imgid"] = id })).Json!).Count;
            Assert.True(after <= grown && after >= before - 1, $"history {before} -> {grown} -> {after}");
            Assert.Equal(0.5, session.Values["exposure.exposure"], 3);   // the slider edit survives undoing the preset
        }
        finally { try { Directory.Delete(dir, true); } catch (IOException) { } }
    }

    [Fact]
    public async Task ExportWritesAResizedFile()
    {
        if (Setup() is not { } s) return;
        var dir = Path.Combine(Path.GetTempPath(), "lh-" + Guid.NewGuid().ToString("N")[..8]);
        var photos = Path.Combine(dir, "photos");
        var outDir = Path.Combine(dir, "out");
        Directory.CreateDirectory(photos);
        File.Copy(s.Photo, Path.Combine(photos, "shot.jpg"));
        try
        {
            await using var engine = await EngineClient.StartAsync(Path.Combine(dir, "cfg"), s.Engine);
            await engine.CallAsync("import_images", new() { ["folder"] = photos });
            var id = (await engine.CallAsync("list_images")).Json![0]!["imgid"]!.GetValue<int>();
            var args = ExportOptions.Arguments([id], outDir, "jpeg", 80, 640);
            var res = await engine.CallAsync("export_images", args);
            Assert.False(res.IsError, res.Text);
            Assert.Equal(1, res.Json!["exported"]!.GetValue<int>());
            var file = Directory.GetFiles(outDir, "*.jpg").Single();
            Assert.True(new FileInfo(file).Length > 1000);
        }
        finally { try { Directory.Delete(dir, true); } catch (IOException) { } }
    }
}
