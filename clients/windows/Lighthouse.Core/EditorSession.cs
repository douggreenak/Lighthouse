using System.Text.Json.Nodes;

namespace Lighthouse.Core;

/// <summary>One undo step: the slider values before it, and for a preset the history length before it.</summary>
public sealed record UndoStep(Dictionary<string, double> Values, (string Name, int NBefore)? Preset,
                              (int Id, int HistoryEnd)? Reset = null, Extras? Extras = null,
                              (string Action, int End, string? Name)? Move = null,
                              bool Tablet = false, (int Id, int HistoryEnd)? Swap = null);

/// <summary>The edits that are not sliders (masks, spots, the tone curves), copied, so an undo step can put them back.</summary>
public sealed record Extras(List<LocalAdjustment> Locals, List<Spot> Spots, List<(List<(double X, double Y)> Nodes, string Kind)> Curves, string Signature);

/// <summary>Where the masks stood at one moment, for Cancel.</summary>
public sealed record ExtrasMark(Extras Extras, int Steps);

/// <summary>
/// The state of one open photo in the viewer: slider values, undo, live preview, saving. No UI in
/// here; the view binds to the events. Mirrors clients/linux/lighthouse_gtk/editor.py. Create it on the
/// UI thread: its timers resume on the creating context, so events arrive there too.
/// </summary>
public sealed class EditorSession
{
    public const int PreviewSize = 1600;     // the sharp picture, shown once the slider stops
    public const int DragSize = 640;         // while a slider moves: about 3x quicker from the engine
    public const int ZoomMax = 8192;            // the largest whole picture the engine draws; a part of one has no such limit
    public const int UndoLimit = 100;

    private readonly IEngine _engine;
    private readonly int _settleMs, _commitMs, _groupMs;
    private CancellationTokenSource? _settle, _commit, _group;
    private int _seq, _shown;
    private bool _loading;
    private readonly List<UndoStep> _undo = [], _redo = [];

    public EditorSession(IEngine engine, int imgId, int settleMs = 350, int commitMs = 1200, int groupMs = 800)
    {
        _engine = engine;
        ImgId = imgId;
        (_settleMs, _commitMs, _groupMs) = (settleMs, commitMs, groupMs);
    }

    public int ImgId { get; }

    /// <summary>Auto sync: the other photos that follow this one's edits, and what to do once they have.</summary>
    public Func<IReadOnlyList<int>>? SyncTargets { get; set; }
    public Action<int>? SyncedTo;
    private readonly HashSet<string> _dirtyOps = [];
    public Dictionary<string, double> Values { get; private set; } = DevelopTable.NeutralValues();
    public HashSet<string> ActiveOps { get; private set; } = [];
    public List<LocalAdjustment> Locals { get; private set; } = [];
    /// <summary>Ask the engine for PNG previews (exact pixels, for the clipping overlay) instead of faster JPEG ones.</summary>
    public bool Lossless { get; set; }
    public SpotSet Spots { get; private set; } = new();
    /// <summary>Show previews as fine detail alone, so sensor dust stands out.</summary>
    public bool ShowDust { get; set; }
    /// <summary>Soft proofing with this ICC profile; empty is off.</summary>
    public string ProofProfile { get; set; } = "";
    public bool ProofWarn { get; set; }

    private void AddProof(JsonObject args)
    {
        if (ProofProfile.Length > 0) args["proof"] = new JsonObject { ["profile"] = ProofProfile, ["warn"] = ProofWarn };
        else ScreenColor.For(args);
    }

    public async Task<List<(string Name, string Path)>> ProofProfilesAsync()
    {
        var r = await _engine.CallAsync("list_proof_profiles");
        return r.IsError || r.Json is not JsonArray list ? [] :
            list.OfType<JsonObject>().Select(p => (p["name"]!.GetValue<string>(), p["path"]!.GetValue<string>())).ToList();
    }
    public void Redraw() => RequestPreview();
    /// <summary>The combined curve, then red, green and blue; <see cref="Curve"/> is the one on screen.</summary>
    public ToneCurve[] Curves { get; private set; } = [new(), new(), new(), new()];
    public int Channel { get; set; }
    public ToneCurve Curve => Curves[Channel];
    private bool _channelsActive;

    private List<JsonObject> CurveEntries()
    {
        var list = new List<JsonObject>();
        if (Curves[0].Entry() is { } linked) list.Add(linked);
        if (ToneCurve.ChannelsEntry(Curves[1..], _channelsActive) is { } chans) list.Add(chans);
        return list;
    }

    private JsonArray FullStack()
    {
        var stack = new JsonArray();
        foreach (var curve in CurveEntries()) stack.Add(curve);
        foreach (var e in DevelopTable.StackFor(RenderValues(), ActiveOps))
        {
            var entry = (JsonObject)e!.DeepClone();
            // no trimming while the crop is being set: show what goes
            if (CropActive && TurnedOnly != 0 && entry["operation"]?.GetValue<string>() == "ashift" && entry["params"] is JsonObject p) p["cropmode"] = 0;
            stack.Add(entry);
        }
        foreach (var e in LocalAdjustment.Stack(Locals)) stack.Add(e);
        foreach (var e in Spots.Entries()) stack.Add(e);
        return stack;
    }

    // -- the crop tool --------------------------------------------------
    /// <summary>The angle, when the photo is straightened and not otherwise bent: the turned picture can then be shown whole.</summary>
    public double TurnedOnly => Values.GetValueOrDefault("ashift.lensshift_v") != 0 || Values.GetValueOrDefault("ashift.lensshift_h") != 0
        ? 0 : Values.GetValueOrDefault("ashift.rotation");

    /// <summary>The crop tool is open: the whole frame is shown, with the crop drawn over it to be dragged.</summary>
    public bool CropActive { get; private set; }

    public void SetCropActive(bool on)
    {
        if (CropActive == on) return;
        CropActive = on;
        RequestPreview();       // the whole frame while the crop is being set, the cropped photo after
    }

    /// <summary>The values the preview is drawn from: the crop is left out while its tool is open.</summary>
    private Dictionary<string, double> RenderValues()
    {
        if (!CropActive) return Values;
        var v = new Dictionary<string, double>(Values) { ["crop.cx"] = 0, ["crop.cy"] = 0, ["crop.cw"] = 100, ["crop.ch"] = 100 };
        return v;
    }

    public CropFrame CropFrameNow => new(Values.GetValueOrDefault("crop.cx") / 100, Values.GetValueOrDefault("crop.cy") / 100,
                                         Values.GetValueOrDefault("crop.cw", 100) / 100, Values.GetValueOrDefault("crop.ch", 100) / 100);

    /// <summary>Start a change to the crop: one undo step.</summary>
    public void BeginCropEdit() => _cropFresh = true;

    private bool _cropFresh;        // the frame is held and has not moved yet: a press that moves nothing is no step to undo

    /// <summary>Move the frame. The picture shown is the whole frame whatever the crop, so only the saved edit changes.</summary>
    public void SetCropFrame(CropFrame f)
    {
        if (_cropFresh)
        {
            if (f == CropFrameNow) return;
            _cropFresh = false;
            Checkpoint();
        }
        Values["crop.cx"] = f.L * 100; Values["crop.cy"] = f.T * 100; Values["crop.cw"] = f.R * 100; Values["crop.ch"] = f.B * 100;
        _dirtyOps.Add("crop");
        ScheduleCommit();
    }

    /// <summary>The drag is over: the crop sliders follow the frame.</summary>
    public void CropEditEnded() => ValuesReset?.Invoke();

    /// <summary>The tone curve was edited: preview it and save it shortly.</summary>
    public void CurveChanged()
    {
        _dirtyOps.Add("rgbcurve");
        LocalsChanged();
    }

    /// <summary>A local adjustment was added, moved or removed: preview it and save it shortly.</summary>
    /// <summary>Look for sensor dust and heal it. Returns how many spots were added, or why it could not look.</summary>
    public async Task<(int Added, string? Error)> FindDustAsync()
    {
        var img = ImgId;
        var r = await _engine.CallAsync("find_dust", new JsonObject { ["imgid"] = img, ["stack"] = FullStack() });
        if (ImgId != img) return (0, null);
        if (r.IsError || r.Json is not JsonArray found) return (0, r.Text);
        var n = Spots.AddFound(found);
        if (n > 0) LocalsChanged();
        return (n, null);
    }

    public void LocalsChanged()
    {
        SendMask();
        if (!_maskDragging) RecordExtras();
        if (_maskDragging)
        {
            // small quick pictures while the button is down; a full render or a save would hold up the ones that follow
            _settle?.Cancel();
            _commit?.Cancel();
            _commit = null;
            DragPreview();
            return;
        }
        RequestPreview();
        ScheduleCommit();
    }

    private bool _maskDragging;

    /// <summary>A mask is being painted or dragged. Ending it shows the full picture and saves.</summary>
    public bool MaskDragging
    {
        get => _maskDragging;
        set
        {
            if (_maskDragging == value) return;
            _maskDragging = value;
            _extrasUntil = 0;       // every stroke and drag is a step of its own
            if (value) return;
            RecordExtras();
            _extrasUntil = 0;
            ScheduleSettle();
            ScheduleCommit();
        }
    }
    public bool Zoomed { get; private set; }
    public int LongEdge { get; private set; }
    public bool CanUndo => _undo.Count > 0;
    public bool CanRedo => _redo.Count > 0;
    /// <summary>The long edge, in screen pixels, of the area the photo is shown in; the view sets it.</summary>
    public int FitPixels { get; set; }

    /// <summary>The preview's long edge when the whole photo is shown: as many pixels as the screen gives it
    /// (a high-density screen has more than the window's size), never more than the photo has.</summary>
    public int FitSize => Math.Max(PreviewSize, Math.Min(FitPixels, Math.Min(LongEdge > 0 ? LongEdge : PreviewSize, ZoomMax)));

    /// <summary>The photo's long edge at 100%: cropped and straightened as the engine last drew it, the file's own until then.</summary>
    public int PhotoEdge => _ownEdge > 0 ? _ownEdge : LongEdge;
    private int _ownEdge;

    /// <summary>The size of the picture kept on disk for opening and flipping: one size for every photo, so a neighbour fetched in
    /// the background is the very file the viewer asks for when it gets there.</summary>
    public const int ViewSize = 1600;

    /// <summary>The photo's metadata (get_metadata) arrived: file, size, camera and exposure for the info overlay.</summary>
    public event Action<JsonNode?>? MetaReady;

    /// <summary>A stand-in picture (the saved one, or the camera's own preview) is ready: shown until a render arrives.</summary>
    public event Action<byte[]>? InterimReady;
    private int _interim;     // 1: the camera's stored preview, 2: the saved picture (it has the edits)

    /// <summary>The saved picture when this photo has been seen before (a file read), else the camera's own stored preview, which is
    /// there at once even for a big raw. The first one to arrive is shown; a render replaces them.</summary>
    public async Task ShowInterimAsync(Func<bool> stillWanted)
    {
        async Task Try(string tool, JsonObject args, int rank)
        {
            try
            {
                var r = await _engine.CallAsync(tool, args);
                if (r.IsError || r.Cancelled || r.ImageBytes is not { Length: > 0 } png || _interim >= rank || !stillWanted()) return;
                _interim = rank;
                InterimReady?.Invoke(png);
            }
            catch (EngineException) { }
        }
        await Task.WhenAll(Try("thumbnail", new() { ["imgid"] = ImgId, ["size"] = ViewSize, ["quick"] = true }, 1),
                           Try("view", new() { ["imgid"] = ImgId, ["size"] = ViewSize }, 2));
    }

    /// <summary>A preview picture (PNG bytes) is ready to show.</summary>
    public event Action<byte[]>? PreviewReady;
    /// <summary>The values changed from outside the sliders (load, undo, reset): move the sliders to them.</summary>
    public event Action? ValuesReset;
    /// <summary>Undo, redo or Cancel put masks, spots and curves back: draw their panels again.</summary>
    public event Action? ExtrasRestored;
    public event Action<string>? Status;
    public event Action? UndoChanged;
    public event Action? Busy;
    public event Action? Idle;
    /// <summary>The edit was saved to the library, so the grid's thumbnail is stale.</summary>
    public event Action? Edited;

    // -- loading --------------------------------------------------------
    public async Task LoadAsync()
    {
        _loading = true;
        try
        {
            var meta = await _engine.CallAsync("get_metadata", new() { ["imgid"] = ImgId });
            if (!meta.IsError) MetaReady?.Invoke(meta.Json);
            if (!meta.IsError && meta.Json?["dimensions"] is JsonObject d)
            {
                LongEdge = Math.Max(d["width"]?.GetValue<int>() ?? 0, d["height"]?.GetValue<int>() ?? 0);
                var h = d["height"]?.GetValue<int>() ?? 0;
                if (h > 0) FrameRatio = (d["width"]?.GetValue<int>() ?? 0) / (double)h;
            }
        }
        catch (EngineException) { }
        await ReloadHistoryAsync();
    }

    /// <summary>Read the sliders back from the image's history (after a preset, a revert or a reset).</summary>
    public async Task ReloadHistoryAsync()
    {
        JsonNode? history = null;
        try
        {
            var r = await _engine.CallAsync("get_history", new() { ["imgid"] = ImgId });
            if (!r.IsError) history = r.Json;
        }
        catch (EngineException) { }
        Values = DevelopTable.ValuesFromHistory(history);
        Locals = LocalAdjustment.FromHistory(history);
        Spots = SpotSet.FromHistory(history);
        var chans = ToneCurve.ChannelsFromHistory(history);
        Curves = [ToneCurve.FromHistory(history), chans[0], chans[1], chans[2]];
        _channelsActive = chans.Any(c => !c.IsIdentity);
        ActiveOps = (history as JsonArray ?? []).Select(i => i!)
            .Where(i => (i["enabled"]?.GetValue<bool>() ?? false) && (i["multi_priority"]?.GetValue<int>() ?? 0) == 0)
            .Select(i => i["operation"]!.GetValue<string>()).ToHashSet();
        _loading = false;
        _extrasBase = TakeExtras();
        _extrasUntil = 0;
        _liveSent = new(Values);
        ValuesReset?.Invoke();
        OfferAmount();
        RequestPreview();
        SendMask();
        var waiting = _tabletWaiting.ToList();
        _tabletWaiting.Clear();
        foreach (var change in waiting) ApplyLive(change);
    }

    // -- editing --------------------------------------------------------
    public void SetValue(string key, double value)
    {
        if (_loading || (Values.TryGetValue(key, out var current) && current == value)) return;   // a slider echoing a value back
        Checkpoint();
        Values[key] = value;
        _dirtyOps.Add(key.Split('.')[0]);
        SendLive();
        DragPreview();
        ScheduleSettle();
        ScheduleCommit();
    }

    // -- the tablet -----------------------------------------------------
    private Dictionary<string, double> _liveSent = [];

    /// <summary>A tablet moved these sliders: show them; the view moves its own from this.</summary>
    public event Action<IReadOnlyList<string>>? LiveMoved;

    private void SendLive()
    {
        var changed = new JsonObject();
        foreach (var (key, value) in Values)
            if (!_liveSent.TryGetValue(key, out var had) || had != value) { changed[key] = value; _liveSent[key] = value; }
        if (changed.Count > 0) _engine.Live(new JsonObject { ["imgid"] = ImgId, ["values"] = changed });
    }

    private readonly List<JsonObject> _tabletWaiting = [];    // what came while the photo was still being read

    /// <summary>A tablet moved sliders, which it also saves; a mask it moved is saved here.</summary>
    public void ApplyLive(JsonObject change)
    {
        if (_loading)
        {
            _tabletWaiting.Add((JsonObject)change.DeepClone());
            if (_tabletWaiting.Count > 50) _tabletWaiting.RemoveAt(0);
            return;
        }
        if (change["undo"] is not null && _undo.Count > 0 && _undo[^1].Tablet) _ = UndoAsync();
        else if (change["before"] is JsonObject before)
        {
            // the first values of a change there: a step of its own, from what the sliders were before it
            var was = new Dictionary<string, double>(Values);
            foreach (var (key, node) in before)
                if (node is not null && was.ContainsKey(key)) was[key] = node.GetValue<double>();
            EndAmount();
            _group?.Cancel();
            _group = null;
            _undo.Add(new UndoStep(was, null, Extras: TakeExtras(), Tablet: true));
            if (_undo.Count > UndoLimit) _undo.RemoveAt(0);
            _redo.Clear();
            UndoChanged?.Invoke();
        }
        if (change["mask"] is JsonObject mask && MaskTarget is { Removed: false } a)
        {
            foreach (var (key, node) in mask)
                if (node is not null && LocalAdjustment.Keys.Contains(key)) a.Set(key, node.GetValue<double>());
            _extrasBase = TakeExtras();
            _extrasUntil = 0;
            SendMask();
            DragPreview();
            ScheduleSettle();
            ScheduleCommit();
            MaskMoved?.Invoke();
        }
        if (change["values"] is not JsonObject values) return;
        var moved = values.Where(kv => kv.Value is not null && Values.TryGetValue(kv.Key, out var had) && had != kv.Value.GetValue<double>()).ToList();
        if (moved.Count == 0) return;
        if (_undo.Count == 0 || !_undo[^1].Tablet) Checkpoint();
        foreach (var (key, node) in moved)
        {
            Values[key] = _liveSent[key] = node!.GetValue<double>();
            _dirtyOps.Add(key.Split('.')[0]);
            ActiveOps.Add(key.Split('.')[0]);     // the tablet saves it: taking it back here has to switch it off
        }
        LiveMoved?.Invoke(moved.Select(kv => kv.Key).ToList());
        DragPreview();
        ScheduleSettle();
    }

    /// <summary>The photo was reset, or given a preset, from a tablet: read it again, as an undo step of its own.</summary>
    public async Task RereadAsync()
    {
        if (_loading) return;
        CheckpointNow(null);
        _undo[^1] = _undo[^1] with { Tablet = true };
        await ReloadHistoryAsync();
    }

    /// <summary>What the engine kept of the edits before that reset or preset: Undo puts them all back.</summary>
    public void TabletKept(int snapshot, int historyEnd)
    {
        if (_undo.Count > 0 && _undo[^1].Tablet) _undo[^1] = _undo[^1] with { Swap = (snapshot, historyEnd) };
    }

    /// <summary>Exchange the photo's edits for the kept ones, keeping these so that the other direction can come back.</summary>
    private async Task SwapAsync((int Id, int HistoryEnd) kept, UndoStep step, List<UndoStep> other)
    {
        await FlushCommitAsync();
        _group?.Cancel();
        _group = null;
        var before = new Dictionary<string, double>(Values);
        try
        {
            var now = await _engine.CallAsync("keep_history", new() { ["imgids"] = new JsonArray(ImgId) });
            if (now.IsError || now.Json is not JsonArray { Count: > 0 } list || list[0] is not JsonObject d) { Status?.Invoke("Could not undo that"); return; }
            var r = await _engine.CallAsync("reset_history",
                new() { ["imgid"] = ImgId, ["snapshot"] = kept.Id, ["history_end"] = kept.HistoryEnd });
            if (r.IsError) { Status?.Invoke(r.Text); return; }
            other.Add(new UndoStep(before, null, Tablet: step.Tablet, Swap: ((int?)d["snapshot"] ?? 0, (int?)d["history_end"] ?? 0)));
            UndoChanged?.Invoke();
            await ReloadHistoryAsync();
            Edited?.Invoke();
        }
        catch (EngineException e) { Status?.Invoke(e.Message); }
    }

    // -- the mask a tablet shows the sliders of ---------------------------
    private LocalAdjustment? _maskTarget;
    private string? _maskSent;

    /// <summary>The mask being worked on, or null: a watching tablet shows its sliders in place of the photo's.</summary>
    public LocalAdjustment? MaskTarget
    {
        get => _maskTarget;
        set { _maskTarget = value; SendMask(); }
    }

    /// <summary>A tablet moved the mask's sliders.</summary>
    public event Action? MaskMoved;

    private void SendMask()
    {
        if (_loading) return;
        JsonObject? mask = null;
        if (_maskTarget is { Removed: false } a)
        {
            var values = new JsonObject();
            foreach (var key in LocalAdjustment.Keys.Where(k => !LocalAdjustment.Partners.Contains(k))) values[key] = a.Value(key);
            mask = new JsonObject { ["title"] = a.Title, ["values"] = values };
        }
        var said = mask?.ToJsonString();
        if (said == _maskSent) return;
        _maskSent = said;
        _engine.Live(new JsonObject { ["imgid"] = ImgId, ["state"] = new JsonObject { ["mask"] = mask } });
    }

    private bool _dragWait, _dragPending;

    /// <summary>A slider in motion changes many times per frame: the first change asks for a preview at once, the rest are
    /// folded into one request every 16 ms, so the interface does one round of work per frame.</summary>
    private void DragPreview()
    {
        if (_dragWait) { _dragPending = true; return; }
        RequestPreview(DragSize);
        _dragWait = true;
        var ctx = SynchronizationContext.Current;
        _ = Task.Delay(16).ContinueWith(_ =>
        {
            void Tick() { _dragWait = false; if (_dragPending) { _dragPending = false; DragPreview(); } }
            if (ctx is not null) ctx.Post(_ => Tick(), null); else Tick();
        });
    }

    /// <summary>Width over height of the whole photo; 0 until the engine has said.</summary>
    public double FrameRatio { get; private set; }

    /// <summary>Crop to a shape (null: the whole photo), centered; one undo step.</summary>
    public void SetCrop(double? ratio, double fallbackFrame)
    {
        var (l, t, r, b) = CropMath.ForAspect(ratio, FrameRatio > 0 ? FrameRatio : fallbackFrame);
        CheckpointNow(null);
        foreach (var (k, v) in new[] { ("crop.cx", l), ("crop.cy", t), ("crop.cw", r), ("crop.ch", b) })
        {
            Values[k] = v;
        }
        _dirtyOps.Add("crop");
        ValuesReset?.Invoke();
        RequestPreview();
        ScheduleCommit();
    }

    /// <summary>Set several sliders at once (the Auto button); one undo step.</summary>
    /// <summary>Set Temp and Tint so that the point at these fractions of the picture comes out grey.</summary>
    public Task PickWhiteBalanceAsync(double x, double y) =>
        WhiteBalanceAsync(new JsonObject { ["imgid"] = ImgId, ["x"] = x, ["y"] = y, ["stack"] = FullStack() });

    /// <summary>Set Temp and Tint for a light of this color temperature; 0 is the picture as shot.</summary>
    public Task WhiteBalancePresetAsync(int kelvin, int tint) =>
        WhiteBalanceAsync(new JsonObject { ["imgid"] = ImgId, ["kelvin"] = kelvin, ["tint"] = tint });

    private async Task WhiteBalanceAsync(JsonObject args)
    {
        try
        {
            var r = await _engine.CallAsync("pick_white_balance", args);
            if (r.IsError || r.Json is not JsonObject found) { Status?.Invoke(r.IsError ? r.Text : "Could not read the white balance there"); return; }
            var set = new Dictionary<string, double>();
            foreach (var kv in found) if (kv.Value is not null) set["channelmixerrgb." + kv.Key] = kv.Value.GetValue<double>();
            ApplyValues(set);
        }
        catch (EngineException e) { Status?.Invoke(e.Message); }
    }

    /// <summary>The turn that levels the picture from its own lines, or null when it has no clear ones.</summary>
    public async Task<double?> DetectLevelAsync()
    {
        var r = await _engine.CallAsync("detect_level", new JsonObject { ["imgid"] = ImgId, ["stack"] = FullStack() });
        if (r.IsError || r.Json?["found"]?.GetValue<bool>() != true) return null;
        return r.Json["tilt"]!.GetValue<double>();
    }

    /// <summary>The perspective that fits the photo's lines, in the module's own numbers, or null when it has no
    /// clear ones. <paramref name="full"/> levels the horizontals too.</summary>
    public async Task<(double Rotation, double Vertical, double Horizontal)?> AutoPerspectiveAsync(bool full)
    {
        var r = await _engine.CallAsync("auto_perspective", new JsonObject { ["imgid"] = ImgId, ["stack"] = FullStack(), ["full"] = full });
        if (r.IsError || r.Json?["found"]?.GetValue<bool>() != true) return null;
        return (r.Json["rotation"]!.GetValue<double>(), r.Json["lensshift_v"]!.GetValue<double>(), r.Json["lensshift_h"]!.GetValue<double>());
    }

    /// <summary>Angle and both perspective sliders at once, as one undo step.</summary>
    public void SetGeometry(double rotation, double vertical, double horizontal)
    {
        var values = new Dictionary<string, double>();
        foreach (var (key, param) in new[] { ("ashift.rotation", rotation), ("ashift.lensshift_v", vertical), ("ashift.lensshift_h", horizontal) })
        {
            var p = DevelopTable.All.First(d => d.Key == key);
            values[key] = Math.Clamp(param / p.Factor, p.Lo, p.Hi);
        }
        ApplyValues(values);
    }

    public void ApplyValues(IReadOnlyDictionary<string, double> values)
    {
        Checkpoint();
        foreach (var (key, v) in values)
        {
            Values[key] = v;
            _dirtyOps.Add(key.Split('.')[0]);
        }
        ValuesReset?.Invoke();
        RequestPreview();
        ScheduleCommit();
    }

    /// <summary>Every edit of this photo back to its default: sliders, masks, spots, curve and presets. One undo step.</summary>
    public Task ResetAllAsync() => ResetAsync(redoing: false);

    /// <summary>Fill in what was painted ("Fill with AI"). The fill is the engine's own step of history, so one Undo
    /// puts the edits from before back. The engine's reason when it could not, else null.</summary>
    public async Task<string?> FillAsync(JsonArray strokes, double radius)
    {
        if (_loading) return "The photo is still loading";
        await FlushCommitAsync();
        _group?.Cancel();
        _group = null;
        var before = new Dictionary<string, double>(Values);
        _loading = true;
        try
        {
            var kept = await _engine.CallAsync("keep_history", new() { ["imgids"] = new JsonArray(ImgId) });
            var r = await _engine.CallAsync("ai_remove", new() { ["imgid"] = ImgId, ["strokes"] = strokes, ["radius"] = radius });
            if (r.IsError) return r.Text;
            if (!kept.IsError && kept.Json is JsonArray { Count: > 0 } list && list[0] is JsonObject d)
                _undo.Add(new UndoStep(before, null, Swap: ((int?)d["snapshot"] ?? 0, (int?)d["history_end"] ?? 0)));
            if (_undo.Count > UndoLimit) _undo.RemoveAt(0);
            _redo.Clear();
            UndoChanged?.Invoke();
            await ReloadHistoryAsync();
            Edited?.Invoke();
            return null;
        }
        catch (EngineException e) { return e.Message; }
        finally { _loading = false; }
    }

    private async Task ResetAsync(bool redoing)
    {
        if (_loading) return;
        await FlushCommitAsync();
        _group?.Cancel();
        _group = null;
        var before = new Dictionary<string, double>(Values);
        _loading = true;
        try
        {
            var r = await _engine.CallAsync("reset_history", new() { ["imgid"] = ImgId });
            if (r.IsError || r.Json is not JsonObject d) { Status?.Invoke("Could not reset this photo"); return; }
            _undo.Add(new UndoStep(before, null, ((int?)d["snapshot"] ?? 0, (int?)d["history_end"] ?? 0)));
            if (_undo.Count > UndoLimit) _undo.RemoveAt(0);
            if (!redoing) _redo.Clear();
            UndoChanged?.Invoke();
            await ReloadHistoryAsync();
            Edited?.Invoke();
        }
        catch (EngineException e) { Status?.Invoke(e.Message); }
        finally { _loading = false; }
    }

    /// <summary>Go to a step of the history ("go") or bring back a saved version ("restore"). One undo step.</summary>
    public Task ChangeHistoryAsync(string action, int end = 0, string? name = null) => MoveAsync((action, end, name), redoing: false);

    private async Task MoveAsync((string Action, int End, string? Name) move, bool redoing)
    {
        if (_loading) return;
        await FlushCommitAsync();
        _group?.Cancel();
        _group = null;
        var before = new Dictionary<string, double>(Values);
        _loading = true;
        try
        {
            var args = new JsonObject { ["imgid"] = ImgId, ["action"] = move.Action, ["end"] = move.End };
            if (move.Name is not null) args["name"] = move.Name;
            var r = await _engine.CallAsync("change_history", args);
            if (r.IsError || r.Json is not JsonObject d) { Status?.Invoke(r.Text); return; }
            // what a reset answers, so undo puts it back the same way
            _undo.Add(new UndoStep(before, null, ((int?)d["snapshot"] ?? 0, (int?)d["history_end"] ?? 0), Move: move));
            if (_undo.Count > UndoLimit) _undo.RemoveAt(0);
            if (!redoing) _redo.Clear();
            UndoChanged?.Invoke();
            await ReloadHistoryAsync();
            Edited?.Invoke();
        }
        catch (EngineException e) { Status?.Invoke(e.Message); }
        finally { _loading = false; }
    }

    private async Task RestoreResetAsync((int Id, int HistoryEnd) snapshot)
    {
        try
        {
            await _engine.CallAsync("reset_history",
                new() { ["imgid"] = ImgId, ["snapshot"] = snapshot.Id, ["history_end"] = snapshot.HistoryEnd });
        }
        catch (EngineException e) { Status?.Invoke(e.Message); }
        await ReloadHistoryAsync();
        Edited?.Invoke();
    }

    // -- undo of what is not a slider -------------------------------------
    private Extras? _extrasBase;         // as they were after the last change
    private long _extrasUntil;           // changes before this moment join the step already made

    private Extras TakeExtras()
    {
        var locals = Locals.Where(a => !a.Removed).Select(a => a.Clone()).ToList();
        var spots = Spots.Spots.Select(s => s.Clone()).ToList();
        var curves = Curves.Select(c => (c.Nodes.ToList(), c.Kind)).ToList();
        var sig = new System.Text.StringBuilder();
        foreach (var a in locals)
        {
            sig.Append(a.K).Append(a.Mask().ToJsonString()).Append(a.Brush && a.Empty ? a.Points.Count : 0);
            foreach (var kv in a.Values.OrderBy(kv => kv.Key, StringComparer.Ordinal)) sig.Append(kv.Key).Append(kv.Value.ToString("R"));
        }
        foreach (var s in spots) sig.Append(s.ToJson().ToJsonString());
        foreach (var (nodes, kind) in curves) sig.Append('|').Append(kind).Append(string.Join(';', nodes));
        return new Extras(locals, spots, curves, sig.ToString());
    }

    private void RecordExtras()
    {
        if (_loading || _extrasBase is null) return;
        var now = TakeExtras();
        if (now.Signature == _extrasBase.Signature) return;
        var tick = Environment.TickCount64;
        if (tick >= _extrasUntil || _undo.Count == 0 || _undo[^1].Extras is null)
        {
            _group?.Cancel();
            _group = null;
            _undo.Add(new UndoStep(new(Values), null, Extras: _extrasBase));
            if (_undo.Count > UndoLimit) _undo.RemoveAt(0);
            UndoChanged?.Invoke();
        }
        _redo.Clear();
        _extrasUntil = tick + _groupMs;
        _extrasBase = now;
    }

    private void PutExtras(Extras e)
    {
        var active = Locals.ToDictionary(a => a.K, a => a.ActiveOps);
        var back = e.Locals.Select(a => a.Clone()).ToList();
        foreach (var a in back) if (active.TryGetValue(a.K, out var ops)) a.ActiveOps.UnionWith(ops);    // so it can be switched off
        var kept = back.Select(a => a.K).ToHashSet();
        foreach (var a in Locals.Where(a => !kept.Contains(a.K)))
        {
            var gone = a.Clone();
            gone.Removed = true;            // saved as switched off, then dropped
            back.Add(gone);
        }
        Locals = back;
        Spots.Spots = e.Spots.Select(s => s.Clone()).ToList();
        Spots.Selected = -1;
        for (var i = 0; i < Curves.Length && i < e.Curves.Count; i++)
        {
            Curves[i].SetNodes(e.Curves[i].Nodes);
            Curves[i].Kind = e.Curves[i].Kind;
        }
        _extrasBase = TakeExtras();
        _extrasUntil = 0;
        ExtrasRestored?.Invoke();
    }

    /// <summary>Where the masks, spots and curves stand now.</summary>
    public ExtrasMark MarkExtras() => new(TakeExtras(), _undo.Count);

    /// <summary>Back to a mark, the undo steps made since included.</summary>
    public void CancelTo(ExtrasMark mark)
    {
        _group?.Cancel();
        _group = null;
        if (_undo.Count > mark.Steps) _undo.RemoveRange(mark.Steps, _undo.Count - mark.Steps);
        _redo.Clear();
        PutExtras(mark.Extras);
        UndoChanged?.Invoke();
        RequestPreview();
        ScheduleCommit();
    }

    // -- how strongly a preset applies ----------------------------------
    private Dictionary<string, double>? _amountFrom;       // slider values from just before the preset being applied
    private Dictionary<string, (double Without, double Full)>? _amountEnds;

    /// <summary>True when the last preset moved sliders and its amount can be turned, false when that is over.</summary>
    public event Action<bool>? AmountOffered;

    private void OfferAmount()
    {
        if (_amountFrom is not { } before) return;
        _amountFrom = null;
        var ends = Values.Where(v => before.TryGetValue(v.Key, out var was) && was != v.Value
                                     && !v.Key.StartsWith("ashift.") && !v.Key.StartsWith("crop.")
                                     && !v.Key.StartsWith("clipping.") && !v.Key.StartsWith("flip."))
                         .ToDictionary(v => v.Key, v => (before[v.Key], v.Value));
        if (ends.Count == 0) return;
        _amountEnds = ends;
        AmountOffered?.Invoke(true);
    }

    public void EndAmount()
    {
        if (_amountEnds is null) return;
        _amountEnds = null;
        AmountOffered?.Invoke(false);
    }

    /// <summary>The preset's slider changes at <paramref name="percent"/> of what it asked for, 0 to 200.</summary>
    public void SetAmount(double percent)
    {
        if (_amountEnds is null || _loading) return;
        foreach (var (key, (without, full)) in _amountEnds)
        {
            var v = without + (full - without) * percent / 100;
            if (DevelopTable.All.FirstOrDefault(p => p.Key == key) is { } slider) v = Math.Clamp(v, slider.Lo, slider.Hi);
            Values[key] = v;
            _dirtyOps.Add(key.Split('.')[0]);
        }
        LiveMoved?.Invoke(_amountEnds.Keys.ToList());
        SendLive();
        DragPreview();
        ScheduleSettle();
        ScheduleCommit();
    }

    // -- undo -----------------------------------------------------------
    /// <summary>Remember the values as they are, unless this change joins an open step.</summary>
    private void Checkpoint()
    {
        EndAmount();
        var open = _group is not null;
        _group?.Cancel();
        if (!open) Push(null);
        var cts = _group = new CancellationTokenSource();
        _ = CloseGroupAsync(cts);
    }

    private async Task CloseGroupAsync(CancellationTokenSource cts)
    {
        try { await Task.Delay(_groupMs, cts.Token); } catch (OperationCanceledException) { return; }
        if (_group == cts) _group = null;
    }

    private void Push((string Name, int NBefore)? preset)
    {
        _undo.Add(new UndoStep(new(Values), preset));
        if (_undo.Count > UndoLimit) _undo.RemoveAt(0);
        _redo.Clear();
        UndoChanged?.Invoke();
    }

    /// <summary>An undo step of its own, never merged with a slider move.</summary>
    private void CheckpointNow((string Name, int NBefore)? preset)
    {
        EndAmount();
        _group?.Cancel();
        _group = null;
        Push(preset);
    }

    public Task UndoAsync()
    {
        EndAmount();
        if (_undo.Count == 0) return Task.CompletedTask;
        var step = _undo[^1]; _undo.RemoveAt(_undo.Count - 1);
        if (step.Swap is { } kept) return SwapAsync(kept, step, _redo);
        _redo.Add(new UndoStep(new(Values), step.Preset, step.Reset, step.Extras is null ? null : TakeExtras(), step.Move, step.Tablet));
        return RestoreAsync(step, again: false);
    }

    public Task RedoAsync()
    {
        EndAmount();
        if (_redo.Count == 0) return Task.CompletedTask;
        var step = _redo[^1]; _redo.RemoveAt(_redo.Count - 1);
        if (step.Swap is { } kept) return SwapAsync(kept, step, _undo);
        if (step.Move is { } move) return MoveAsync(move, redoing: true);
        if (step.Reset is not null) return ResetAsync(redoing: true);
        _undo.Add(new UndoStep(new(Values), step.Preset, Extras: step.Extras is null ? null : TakeExtras(), Tablet: step.Tablet));
        return RestoreAsync(step, again: true);
    }

    private async Task RestoreAsync(UndoStep step, bool again)
    {
        _group?.Cancel();
        _group = null;
        // undo and redo are edits too, for auto sync
        foreach (var (key, value) in step.Values)
            if (!Values.TryGetValue(key, out var had) || had != value) _dirtyOps.Add(key.Split('.')[0]);
        var curvesBefore = string.Concat(CurveEntries().Select(e => e.ToJsonString()));
        _loading = true;
        Values = new(step.Values);
        _loading = false;
        if (step.Extras is { } extras) PutExtras(extras);
        if (string.Concat(CurveEntries().Select(e => e.ToJsonString())) != curvesBefore) _dirtyOps.Add("rgbcurve");
        ValuesReset?.Invoke();
        SendLive();                 // a tablet follows an undo at once
        SendMask();
        UndoChanged?.Invoke();
        if (step.Reset is { } snapshot) { await RestoreResetAsync(snapshot); return; }
        if (step.Preset is { } preset)
        {
            if (again) { _loading = true; await SendPresetAsync(preset.Name, null); }
            else await RevertPresetAsync(preset.NBefore);
            return;
        }
        RequestPreview();
        ScheduleCommit();
    }

    /// <summary>Undo a preset by cutting the history back to its length before.</summary>
    private async Task RevertPresetAsync(int nBefore)
    {
        await FlushCommitAsync();
        var call = Preset.RevertCall(nBefore, DevelopTable.StackFor(Values, ActiveOps));
        var args = call.Arguments;
        if (call.Tool == "render") args["input"] = new JsonObject { ["imgid"] = ImgId };
        else args["imgid"] = ImgId;
        try { await _engine.CallAsync(call.Tool, args); } catch (EngineException e) { Status?.Invoke(e.Message); }
        await ReloadHistoryAsync();
        Edited?.Invoke();
    }

    // -- presets --------------------------------------------------------
    /// <summary>Add a preset from a style file; the engine's words when it cannot.</summary>
    public async Task<string?> ImportPresetAsync(string path)
    {
        try
        {
            var r = await _engine.CallAsync("import_style", new() { ["path"] = path });
            return r.IsError ? "Could not import that preset: " + r.Text : null;
        }
        catch (EngineException e) { return e.Message; }
    }

    /// <summary>The photo as it would look with a preset, without applying it; null when it could not be drawn.</summary>
    public async Task<byte[]?> PresetLookAsync(Preset preset)
    {
        await FlushCommitAsync();       // the look goes on top of the saved edits
        try
        {
            var r = await _engine.CallAsync("preview", ScreenColor.For(new() { ["imgid"] = ImgId, ["size"] = 1600, ["format"] = "jpeg", ["style"] = preset.Name }));
            return r.IsError ? null : r.ImageBytes;
        }
        catch (EngineException) { return null; }
    }

    public async Task ApplyPresetAsync(Preset preset)
    {
        await FlushCommitAsync();
        _loading = true;
        var n = -1;
        try
        {
            var h = await _engine.CallAsync("get_history", new() { ["imgid"] = ImgId });
            if (!h.IsError && h.Json is JsonArray a) n = a.Count;
        }
        catch (EngineException) { }
        // no length, no way to cut the history back: the step then undoes sliders only
        CheckpointNow(n >= 0 ? (preset.Name, n) : null);
        _amountFrom = new(Values);
        await SendPresetAsync(preset.Name, preset.Title);
    }

    private async Task SendPresetAsync(string name, string? title)
    {
        try
        {
            var r = await _engine.CallAsync("apply_style", new()
            {
                ["name"] = name, ["imgids"] = new JsonArray(JsonValue.Create(ImgId)),
            });
            if (r.IsError) { _loading = false; _amountFrom = null; Status?.Invoke("Could not apply " + (title ?? name)); return; }
        }
        catch (EngineException e) { _loading = false; _amountFrom = null; Status?.Invoke(e.Message); return; }
        await ReloadHistoryAsync();
        Edited?.Invoke();
    }

    /// <summary>Keep this photo's edits as a preset. True when it was saved.</summary>
    public async Task<bool> SavePresetAsync(string name)
    {
        name = name.Trim();
        if (name.Length == 0) return false;
        await FlushCommitAsync();
        try
        {
            var r = await _engine.CallAsync("save_style", new() { ["name"] = name, ["description"] = "", ["imgid"] = ImgId });
            Status?.Invoke(r.IsError ? "Could not save the preset" : "Saved preset " + name);
            return !r.IsError;
        }
        catch (EngineException) { Status?.Invoke("Could not save the preset"); return false; }
    }

    // -- zoom -----------------------------------------------------------
    public void SetZoom(bool on)
    {
        if (on == Zoomed) return;
        Zoomed = on;
        if (on) return;             // the view says when it has come to rest: ViewMoved
        DropPart();
        RequestPreview();
    }

    // -- the part in view, while zoomed ----------------------------------

    /// <summary>Asks the view what it shows of the zoomed photo, with a margin of so much of the view's size, and the long edge
    /// the whole photo has at this zoom in the screen's pixels.</summary>
    public Func<double, (double[] Part, int Edge)?>? PartInView { get; set; }

    /// <summary>A sharp picture of the part in view, and its place in the whole (see ToolResult.Place).</summary>
    public event Action<byte[], int[]>? PartReady;

    /// <summary>The sharp part no longer goes with the picture under it.</summary>
    public event Action? PartGone;

    private int[]? _partPlace;
    private string? _partFrom, _wholeFrom;       // the edits each of the two pictures shows
    private int _partsOut;
    private bool _viewWait, _softParts;
    private CancellationTokenSource? _whole;

    /// <summary>The part in view and the long edge to draw the whole at: null when the picture made for the window
    /// is as sharp as this zoom shows it.</summary>
    private (double[] Part, int Edge)? WantedPart(double margin) =>
        Zoomed && _shown > 0 && PartInView?.Invoke(margin) is { } v && Math.Min(v.Edge, PhotoEdge) is var edge && edge > FitSize * 1.05
            ? (v.Part, edge) : null;

    private string MadeFrom(JsonArray stack) => $"{Lossless}{ShowDust}{ProofProfile}{ProofWarn}{stack.ToJsonString()}";

    private bool PartIsCurrent(string from) =>
        WantedPart(0) is not { } want
        || (_partFrom == from && ZoomPart.Covers(_partPlace, want.Part) && Math.Max(_partPlace![4], _partPlace[5]) >= want.Edge * 0.98);

    private void DropPart()
    {
        _partPlace = null;
        _partFrom = null;
        PartGone?.Invoke();
    }

    /// <summary>Panned or zoomed: soon after, draw what came into view, one part at a time.</summary>
    public async void ViewMoved()
    {
        if (_viewWait || !Zoomed) return;
        _viewWait = true;
        await Task.Delay(50);
        _viewWait = false;
        if (_partsOut == 0 && WantedPart(0) is not null && !PartIsCurrent(MadeFrom(FullStack()))) RequestPreview();
    }

    private async Task PartAsync(double[] part, int edge, JsonArray stack, string from, bool draft)
    {
        _whole?.Cancel();
        var seq = ++_seq;
        _partsOut++;
        var sent = System.Diagnostics.Stopwatch.StartNew();
        ToolResult res;
        try
        {
            var args = new JsonObject
            {
                ["imgid"] = ImgId, ["size"] = draft && _softParts ? edge / 2 : edge, ["stack"] = stack, ["format"] = Lossless ? "png" : "jpeg",
                ["region"] = new JsonArray(part.Select(v => (JsonNode)JsonValue.Create(Math.Round(v, 5))!).ToArray()),
            };
            if (ShowDust) args["show_dust"] = true;
            AddProof(args);
            res = await _engine.CallAsync("preview", args);
        }
        catch (EngineException e) { Status?.Invoke(e.Message); Idle?.Invoke(); return; }
        finally { _partsOut--; }
        if (res.Cancelled || seq < _shown || !Zoomed) return;
        if (draft && _partsOut == 0 && sent.ElapsedMilliseconds > 220) _softParts = true;      // a slow computer: softer while a slider moves
        if (res.IsError) Status?.Invoke(res.Text);
        else if (res.ImageBytes is { } png && res.Place is { } place)
        {
            _shown = seq;
            Status?.Invoke("");
            _partPlace = place;
            _partFrom = from;
            NoteSize(res);
            PartReady?.Invoke(png, place);
        }
        if (seq != _seq) return;
        Idle?.Invoke();
        if (!draft && _wholeFrom != from) _ = WholeSoonAsync();
        ViewMoved();
    }

    /// <summary>The histogram, and what a pan uncovers, come from the whole picture: once nothing else is wanted.</summary>
    private async Task WholeSoonAsync()
    {
        var cts = _whole = new CancellationTokenSource();
        try { await Task.Delay(200, cts.Token); } catch (OperationCanceledException) { return; }
        await PreviewAsync(FitSize);
    }

    private void NoteSize(ToolResult res)
    {
        if (res.PhotoSize is { } own) _ownEdge = Math.Max(own[0], own[1]);
    }

    // -- previews -------------------------------------------------------
    private void ScheduleSettle()
    {
        _settle?.Cancel();
        var cts = _settle = new CancellationTokenSource();
        _ = SettleAsync(cts);
    }

    private async Task SettleAsync(CancellationTokenSource cts)
    {
        try { await Task.Delay(_settleMs, cts.Token); } catch (OperationCanceledException) { return; }
        // a drag step still waiting would ask for the small preview after this one, and it would stay on screen
        _dragPending = false;
        RequestPreview();
    }

    public void RequestPreview(int size = 0)
    {
        if (WantedPart(0.08) is { } want)
        {
            var stack = FullStack();
            var from = MadeFrom(stack);
            if (size > 0 || !PartIsCurrent(from)) { _ = PartAsync(want.Part, want.Edge, stack, from, size > 0); return; }
            if (_wholeFrom == from) return;     // the last draft was already the finished part, and the whole follows it
        }
        _ = PreviewAsync(size > 0 ? size : FitSize);
    }

    private async Task PreviewAsync(int size)
    {
        _whole?.Cancel();
        var seq = ++_seq;
        var stack = FullStack();
        var from = MadeFrom(stack);
        Busy?.Invoke();
        ToolResult res;
        try
        {
            var args = new JsonObject
            {
                ["imgid"] = ImgId, ["size"] = size, ["stack"] = stack,
                ["format"] = Lossless ? "png" : "jpeg",   // a JPEG is several times faster to make; clipping paint needs exact pixels
            };
            if (ShowDust) args["show_dust"] = true;
            AddProof(args);
            res = await _engine.CallAsync("preview", args);
        }
        catch (EngineException e) { Status?.Invoke(e.Message); Idle?.Invoke(); return; }
        if (res.Cancelled || seq < _shown) return;     // a newer request is on its way or already shown
        if (res.IsError) Status?.Invoke(res.Text);
        else if (res.ImageBytes is { } png)
        {
            _shown = seq;
            Status?.Invoke("");
            _wholeFrom = from;
            NoteSize(res);
            if (_partFrom is not null && _partFrom != from) DropPart();     // it shows other edits than the picture now does
            PreviewReady?.Invoke(png);
        }
        if (seq == _seq) Idle?.Invoke();
        ViewMoved();
    }

    // -- saving ---------------------------------------------------------
    private void ScheduleCommit()
    {
        _commit?.Cancel();
        var cts = _commit = new CancellationTokenSource();
        _ = CommitLaterAsync(cts);
    }

    private async Task CommitLaterAsync(CancellationTokenSource cts)
    {
        try { await Task.Delay(_commitMs, cts.Token); } catch (OperationCanceledException) { return; }
        if (_commit == cts) _commit = null;
        await CommitAsync();
    }

    /// <summary>Save now what is still waiting for its delay; call before export, preset save or leaving.</summary>
    public async Task FlushCommitAsync()
    {
        MaskDragging = false;       // a stroke not yet let go is saved too
        if (_commit is null) return;
        _commit.Cancel();
        _commit = null;
        await CommitAsync();
    }

    private async Task CommitAsync()
    {
        var stack = DevelopTable.StackFor(Values, ActiveOps);
        var localEntries = LocalAdjustment.Stack(Locals);
        var curveEntries = CurveEntries();
        var spotEntries = Spots.Entries();
        if (stack.Count == 0 && localEntries.Count == 0 && curveEntries.Count == 0 && spotEntries.Count == 0) return;
        if (curveEntries.Count > 0)
        {
            Curves[0].Active = !Curves[0].IsIdentity;
            _channelsActive = Curves.Skip(1).Any(c => !c.IsIdentity);
        }
        var on = DevelopTable.OpsOn(stack);
        var off = DevelopTable.OpsOff(stack);
        ActiveOps = ActiveOps.Union(on).Except(off).ToHashSet();
        foreach (var a in Locals) a.Commit(localEntries);
        Spots.Commit(spotEntries);
        Locals.RemoveAll(a => a.Removed);
        var sent = new JsonArray();
        foreach (var ce in curveEntries) sent.Add(ce);
        foreach (var e in stack) sent.Add(e!.DeepClone());
        foreach (var e in localEntries) sent.Add(e);
        foreach (var e in spotEntries) sent.Add(e);
        try
        {
            var saved = await _engine.CallAsync("render", new()
            {
                ["input"] = new JsonObject { ["imgid"] = ImgId }, ["width"] = 64, ["height"] = 64, ["stack"] = sent,
            });
            // a refused save loses every change since the last one: never in silence
            if (saved.IsError) { Status?.Invoke("Could not save the edit: " + saved.Text); return; }
        }
        catch (EngineException e) { Status?.Invoke(e.Message); return; }
        Edited?.Invoke();
        var synced = new JsonArray();
        foreach (var e in curveEntries.Concat(stack.Select(x => (JsonObject)x!))) synced.Add(e.DeepClone());
        await SyncAsync(synced);
    }

    /// <summary>Copy the modules changed since the last save onto the synced photos.</summary>
    private async Task SyncAsync(JsonArray stack)
    {
        var changed = new JsonArray(stack.Where(e => _dirtyOps.Contains(e?["operation"]?.GetValue<string>() ?? ""))
                                         .Select(e => e!.DeepClone()).ToArray());
        _dirtyOps.Clear();
        if (changed.Count == 0 || SyncTargets?.Invoke() is not { Count: > 0 } targets) return;
        foreach (var id in targets)
        {
            try
            {
                await _engine.CallAsync("render", new()
                {
                    ["input"] = new JsonObject { ["imgid"] = id }, ["width"] = 64, ["height"] = 64, ["stack"] = changed.DeepClone(),
                });
            }
            catch (EngineException) { continue; }
            SyncedTo?.Invoke(id);
        }
    }
}
