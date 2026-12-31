using System.Text.Json.Nodes;
using Lighthouse.Core;
using Xunit;

namespace Lighthouse.Core.Tests;

/// <summary>An engine that records calls and answers from a script, so the viewer logic runs with no process.</summary>
sealed class StubEngine : IEngine
{
    public List<(string Tool, JsonObject Args)> Calls { get; } = [];
    public JsonArray History { get; set; } = [];
    public bool FailStyle { get; set; }
    private readonly object _lock = new();

    private static ToolResult Text(string text, bool error = false) =>
        new(new JsonObject { ["isError"] = error, ["content"] = new JsonArray(new JsonObject { ["type"] = "text", ["text"] = text }) });
    private static ToolResult Png() =>
        new(new JsonObject { ["content"] = new JsonArray(new JsonObject { ["type"] = "image", ["data"] = Convert.ToBase64String([1, 2, 3]) }) });

    public Task<ToolResult> CallAsync(string tool, JsonObject? arguments = null)
    {
        lock (_lock) Calls.Add((tool, (JsonObject)(arguments?.DeepClone() ?? new JsonObject())));
        return Task.FromResult(tool switch
        {
            "get_metadata" => Text("""{"dimensions":{"width":6000,"height":4000}}"""),
            "get_history" => Text(History.ToJsonString()),
            "preview" => Png(),
            "reset_history" => Text("""{"ok":true,"snapshot":3,"history_end":2}"""),
            "apply_style" => FailStyle ? Text("nope", true) : Text("""{"ok":true}"""),
            _ => Text("""{"ok":true}"""),
        });
    }

    public int Count(string tool) { lock (_lock) return Calls.Count(c => c.Tool == tool); }
    public (string Tool, JsonObject Args) Last(string tool) { lock (_lock) return Calls.Last(c => c.Tool == tool); }
}

public class EditorSessionTests
{
    [Fact]
    public async Task AutoSyncSendsOnlyTheChangedModulesToTheOtherPhotos()
    {
        var e = new StubEngine();
        var s = Make(e);
        var synced = new List<int>();
        s.SyncTargets = () => [7, 8];
        s.SyncedTo = synced.Add;
        await s.LoadAsync();
        s.SetValue("exposure.exposure", 0.5);
        await Until(() => synced.Count == 2);
        var renders = e.Calls.Where(c => c.Tool == "render").ToList();
        Assert.Equal(3, renders.Count);
        Assert.Equal([5, 7, 8], renders.Select(c => c.Args["input"]!["imgid"]!.GetValue<int>()).ToArray());
        var stack = renders[1].Args["stack"]!.AsArray();
        Assert.Single(stack);
        Assert.Equal("exposure", stack[0]!["operation"]!.GetValue<string>());
        Assert.Equal([7, 8], synced);
    }

    private static EditorSession Make(StubEngine e) => new(e, 5, settleMs: 40, commitMs: 120, groupMs: 60);

    /// <summary>Wait for what the session's timers are to do: a busy build machine runs them late.</summary>
    private static async Task Until(Func<bool> done)
    {
        for (var i = 0; i < 1000 && !done(); i++) await Task.Delay(10);
        Assert.True(done(), "the editor session did not get there in time");
    }

    [Fact]
    public async Task LoadReadsSizeAndHistoryAndAsksForAPreview()
    {
        var e = new StubEngine();
        e.History = (JsonArray)JsonNode.Parse("""[{"operation":"exposure","enabled":true,"multi_priority":0,"fields":{"exposure":0.5}}]""")!;
        var s = Make(e);
        byte[]? png = null;
        s.PreviewReady += b => png = b;
        await s.LoadAsync();
        await Until(() => png is not null);
        Assert.Equal(6000, s.LongEdge);
        Assert.Equal(0.5, s.Values["exposure.exposure"]);
        Assert.Contains("exposure", s.ActiveOps);
        Assert.Equal([1, 2, 3], png);
        Assert.Equal(EditorSession.PreviewSize, e.Last("preview").Args["size"]!.GetValue<int>());
    }

    [Fact]
    public async Task ADragUsesTheSmallPreviewThenSettlesAndCommitsOnce()
    {
        var e = new StubEngine();
        // saving only well after the drag: a late step of the drag must not look like the end of it
        var s = new EditorSession(e, 5, settleMs: 40, commitMs: 2000, groupMs: 60);
        await s.LoadAsync();
        await Task.Delay(60);
        e.Calls.Clear();
        for (var i = 1; i <= 5; i++) { s.SetValue("exposure.exposure", i * 0.1); await Task.Delay(5); }
        Assert.Equal(EditorSession.DragSize, e.Calls.First(c => c.Tool == "preview").Args["size"]!.GetValue<int>());
        await Until(() => e.Count("render") > 0 && e.Last("preview").Args["size"]!.GetValue<int>() == EditorSession.PreviewSize);
        await Task.Delay(200);          // time for a second save, which there must not be
        Assert.Equal(1, e.Count("render"));
        var stack = e.Last("render").Args["stack"]!.AsArray();
        Assert.Equal("exposure", stack[0]!["operation"]!.GetValue<string>());
    }

    /// <summary>Keeps what is posted to it until asked, to run it in an order of the test's choosing.</summary>
    private sealed class HeldContext : SynchronizationContext
    {
        private readonly List<(SendOrPostCallback Run, object? State)> _held = [];
        public override void Post(SendOrPostCallback d, object? state) { lock (_held) _held.Add((d, state)); }
        public void RunNewestFirst()
        {
            (SendOrPostCallback Run, object? State)[] now;
            lock (_held) { now = [.. _held]; _held.Clear(); }
            foreach (var (run, state) in now.Reverse()) run(state);
        }
    }

    [Fact]
    public void ADragRequestLeftOverDoesNotFollowTheFullPreview()
    {
        // an interface thread that was busy finds the drag's next step and the settling both waiting, in either order
        var before = SynchronizationContext.Current;
        var held = new HeldContext();
        SynchronizationContext.SetSynchronizationContext(held);
        try
        {
            var e = new StubEngine();
            var s = new EditorSession(e, 5, settleMs: 40, commitMs: 60_000, groupMs: 60_000);
            Assert.True(s.LoadAsync().IsCompleted);
            s.SetValue("exposure.exposure", 0.1);       // asks for a small preview at once
            s.SetValue("exposure.exposure", 0.2);       // waits for the next step of the drag
            Thread.Sleep(300);                          // both timers are up
            for (var i = 0; i < 20; i++) { held.RunNewestFirst(); Thread.Sleep(50); }   // the settling before the drag's step
            Assert.Equal(EditorSession.PreviewSize, e.Last("preview").Args["size"]!.GetValue<int>());
        }
        finally { SynchronizationContext.SetSynchronizationContext(before); }
    }

    [Fact]
    public async Task ADragIsOneUndoStepAndUndoRestores()
    {
        var e = new StubEngine();
        var s = Make(e);
        await s.LoadAsync();
        s.SetValue("exposure.exposure", 0.2);
        s.SetValue("exposure.exposure", 0.4);       // within the group window
        Assert.True(s.CanUndo);
        await s.UndoAsync();
        Assert.Equal(0, s.Values["exposure.exposure"]);
        Assert.False(s.CanUndo);
        Assert.True(s.CanRedo);
        await s.RedoAsync();
        Assert.Equal(0.4, s.Values["exposure.exposure"]);
    }

    [Fact]
    public async Task EchoedValuesAreNotEdits()
    {
        var s = Make(new StubEngine());
        await s.LoadAsync();
        s.SetValue("exposure.exposure", 0.0);
        Assert.False(s.CanUndo);
    }

    [Fact]
    public async Task ApplyingAPresetIsUndoneByCuttingTheHistoryBack()
    {
        var e = new StubEngine();
        e.History = (JsonArray)JsonNode.Parse("""[{"operation":"exposure","enabled":true,"multi_priority":0,"fields":{"exposure":0.5}},{"operation":"x"}]""")!;
        var s = Make(e);
        await s.LoadAsync();
        await s.ApplyPresetAsync(Preset.Parse("Warm"));
        Assert.Equal("Warm", e.Last("apply_style").Args["name"]!.GetValue<string>());
        Assert.True(s.CanUndo);
        await s.UndoAsync();
        var render = e.Last("render").Args;
        Assert.Equal(2, render["history_end"]!.GetValue<int>());     // the length before the preset
        await s.RedoAsync();
        Assert.Equal(2, e.Count("apply_style"));                     // redo applies it again
    }

    [Fact]
    public async Task APresetsAmountScalesTheSlidersItMoved()
    {
        var e = new StubEngine();
        var s = Make(e);
        var offered = new List<bool>();
        s.AmountOffered += offered.Add;
        await s.LoadAsync();
        e.History = (JsonArray)JsonNode.Parse("""[{"operation":"exposure","enabled":true,"multi_priority":0,"fields":{"exposure":1.0}}]""")!;
        await s.ApplyPresetAsync(Preset.Parse("Warm"));
        Assert.Equal([true], offered);
        s.SetAmount(50);
        Assert.Equal(0.5, s.Values["exposure.exposure"], 3);
        s.SetValue("exposure.exposure", 0.2);          // any other change ends it
        Assert.Equal([true, false], offered);
    }

    [Fact]
    public void SavedPlacesAreKeptByNameAndForgotten()
    {
        var file = Path.Combine(Path.GetTempPath(), $"places-{Guid.NewGuid():N}.json");
        var places = new Places(file);
        places.Save(new Place("Home", 61.2, -149.9));
        places.Save(new Place("Home", 61.3, -149.8));
        Assert.Equal(61.3, Assert.Single(places.Items()).Latitude);
        places.Remove("Home");
        Assert.Empty(places.Items());
        File.Delete(file);
    }

    [Fact]
    public void SharpestFirstPutsUnmeasuredAndRejectedLast()
    {
        JsonNode Im(int id, double? sharp, bool rejected = false)
        {
            var o = new JsonObject { ["imgid"] = id, ["rejected"] = rejected };
            if (sharp is { } s) o["sharpness"] = s;
            return o;
        }
        var order = new LibraryFilter { Sort = "sharp" }.Order([Im(1, 10), Im(2, null), Im(3, 90), Im(4, 500, true)]);
        Assert.Equal([3, 1, 2, 4], order.Select(i => i["imgid"]!.GetValue<int>()));
    }

    [Fact]
    public void AnEyeFixIsARoundMaskLimitedToTheColorClicked()
    {
        var red = LocalAdjustment.Eye([], 0.4, 0.6, 0.04, 200, 20, 30)!;
        Assert.Equal(0.04, red.RadiusX);
        Assert.Equal("color", red.Limit!.Type);
        Assert.Equal(-100, red.Value("colorbalancergb.saturation_global"));
        Assert.Null(LocalAdjustment.Eye([], 0.4, 0.6, 0.04, 230, 230, 230)!.Limit);      // a white glow has no hue
    }

    [Fact]
    public async Task UndoingAPresetOnAnUneditedPhotoResetsHistory()
    {
        var e = new StubEngine();
        var s = Make(e);
        await s.LoadAsync();
        await s.ApplyPresetAsync(Preset.Parse("Warm"));
        await s.UndoAsync();
        Assert.Equal(5, e.Last("reset_history").Args["imgid"]!.GetValue<int>());
    }

    [Fact]
    public async Task AFailedPresetSaysSoAndLeavesSlidersEditable()
    {
        var e = new StubEngine { FailStyle = true };
        var s = Make(e);
        string? said = null;
        s.Status += t => said = t;
        await s.LoadAsync();
        await s.ApplyPresetAsync(Preset.Parse("Warm"));
        Assert.Equal("Could not apply Warm", said);
        s.SetValue("exposure.exposure", 0.3);
        Assert.Equal(0.3, s.Values["exposure.exposure"]);
    }

    [Fact]
    public async Task FlushSavesAtOnceAndZoomAsksForTheFullSize()
    {
        var e = new StubEngine();
        var s = Make(e);
        await s.LoadAsync();
        s.SetValue("exposure.exposure", 0.3);
        await s.FlushCommitAsync();
        Assert.Equal(1, e.Count("render"));
        double[] view = [0.4, 0.4, 0.2, 0.2];
        s.PartInView = _ => (view, 6000);
        s.SetZoom(true);
        s.ViewMoved();
        await Until(() => e.Last("preview").Args["region"] is not null);
        var asked = e.Last("preview").Args;         // only the part in view, at the photo's own size
        Assert.Equal(6000, asked["size"]!.GetValue<int>());
        Assert.Equal(0.4, asked["region"]![0]!.GetValue<double>());
        s.SetZoom(false);
        await Until(() => e.Last("preview").Args["region"] is null);
        Assert.Null(e.Last("preview").Args["region"]);
    }

    [Fact]
    public void ThePartInViewIsWorkedOutFromWhereThePhotoLies()
    {
        var r = new MaskGeometry.Rect(-100, -50, 1000, 500);
        Assert.Equal([0.1, 0.1, 0.2, 0.2], ZoomPart.InView(r, 200, 100, 0)!.Select(v => Math.Round(v, 9)));
        Assert.Null(ZoomPart.InView(new MaskGeometry.Rect(500, 0, 100, 100), 200, 100));
        Assert.True(ZoomPart.Covers([100, 50, 200, 100, 1000, 500], [0.1, 0.1, 0.2, 0.2]));
        Assert.False(ZoomPart.Covers([100, 50, 200, 100, 1000, 500], [0.12, 0.1, 0.2, 0.2]));
        Assert.False(ZoomPart.Covers(null, [0, 0, 1, 1]));
    }

    [Fact]
    public async Task ResetAllPutsEverythingBackAndCanBeUndone()
    {
        var e = new StubEngine();
        var s = Make(e);
        await s.LoadAsync();
        s.SetValue("exposure.exposure", 1.0);
        await Task.Delay(100);        // close the group
        await s.ResetAllAsync();
        Assert.Equal(0, s.Values["exposure.exposure"]);
        Assert.Equal(1, e.Count("reset_history"));
        await s.UndoAsync();
        Assert.Equal(3, e.Last("reset_history").Args["snapshot"]!.GetValue<int>());   // the engine brings the edits back
        Assert.True(s.CanRedo);
        await s.RedoAsync();
        Assert.Equal(3, e.Count("reset_history"));
        Assert.True(s.CanUndo);
    }

    [Fact]
    public async Task UndoTakesBackMasksAndSpotsAndCancelGoesToTheMark()
    {
        var e = new StubEngine();
        var s = Make(e);
        await s.LoadAsync();

        s.Locals.Add(new LocalAdjustment(1, false));
        s.LocalsChanged();
        await Task.Delay(100);
        s.Spots.Spots.Add(new Spot { TX = 0.5, TY = 0.5, SX = 0.6, SY = 0.5 });
        s.LocalsChanged();
        await s.UndoAsync();
        Assert.Empty(s.Spots.Spots);
        Assert.Single(s.Locals, a => !a.Removed);
        await s.UndoAsync();
        Assert.DoesNotContain(s.Locals, a => !a.Removed);
        await s.RedoAsync();
        Assert.Single(s.Locals, a => !a.Removed);

        await Task.Delay(100);
        var mark = s.MarkExtras();
        s.Locals.Add(new LocalAdjustment(2, true));
        s.LocalsChanged();
        s.CancelTo(mark);
        Assert.Equal([1], s.Locals.Where(a => !a.Removed).Select(a => a.K).ToArray());
    }
}
