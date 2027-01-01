using System.Text.Json.Nodes;
using Lighthouse.Core;
using Microsoft.UI;
using Microsoft.UI.Input;
using Microsoft.UI.Windowing;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media;
using Microsoft.UI.Xaml.Media.Imaging;
using System.Runtime.InteropServices.WindowsRuntime;
using Windows.Storage.Streams;
using Windows.System;

namespace Lighthouse;

/// <summary>Turning and mirroring, Previous and Sync, export again, auto advance and lights out.</summary>
public sealed partial class MainWindow
{
    private PhotoItem? _lastOpened, _previousPhoto;

    private void RememberOpened(PhotoItem photo)
    {
        if (_lastOpened is not null && _lastOpened.ImgId != photo.ImgId) _previousPhoto = _lastOpened;
        _lastOpened = photo;
    }

    private List<PhotoItem> Targets() => _editor is not null ? [_editor.Photo] : SelectedPhotos();

    /// <summary>Edits were changed behind the editor's back: new thumbnails, and the open photo is read again.</summary>
    private void AfterEdit(IReadOnlyList<PhotoItem> photos)
    {
        var open = _editor?.Photo;
        var reopen = open is not null && photos.Any(p => p.ImgId == open.ImgId);
        if (reopen) CloseEditor();            // it keeps its picture as it closes, which PhotoEdited then drops
        foreach (var p in photos) PhotoEdited(p);
        if (!reopen) return;
        OpenEditor(open!);
        // a menu closing puts the focus back on a button that is gone by now
        DispatcherQueue.TryEnqueue(Microsoft.UI.Dispatching.DispatcherQueuePriority.Low, () => _editor?.Focus(FocusState.Programmatic));
    }

    public async Task TransformAsync(string op, IReadOnlyList<PhotoItem>? photos = null)
    {
        photos ??= Targets();
        if (_engine is null) return;
        if (photos.Count == 0) { ShowToast("Select photos first.", InfoBarSeverity.Informational); return; }
        if (_editor is not null) await _editor.SaveNowAsync();
        BusyBegin();
        try
        {
            var r = await _engine.CallAsync("transform_images",
                new JsonObject { ["imgids"] = new JsonArray(photos.Select(p => (JsonNode)p.ImgId).ToArray()), ["op"] = op });
            if (r.IsError) ShowToast("Could not turn the photo: " + r.Text, InfoBarSeverity.Error);
            AfterEdit(photos);
        }
        catch (EngineException e) { ShowToast("Could not turn the photo: " + e.Message, InfoBarSeverity.Error); }
        finally { BusyEnd(); }
    }

    private async Task CopyOntoAsync(PhotoItem source, IReadOnlyList<PhotoItem> targets, string done)
    {
        if (_engine is null) return;
        if (_editor is not null) await _editor.SaveNowAsync();
        BusyBegin();
        try
        {
            var stack = Settings.StackFromHistory((await _engine.CallAsync("get_history", new JsonObject { ["imgid"] = source.ImgId })).Json);
            if (stack.Count == 0) { ShowToast("That photo has no edits to copy.", InfoBarSeverity.Informational); return; }
            var kept = await KeepEditsAsync(targets);
            foreach (var p in targets)
            {
                var r = await _engine.CallAsync("render", new JsonObject
                {
                    ["input"] = new JsonObject { ["imgid"] = p.ImgId }, ["width"] = 64, ["height"] = 64, ["stack"] = stack.DeepClone(),
                });
                if (r.IsError) throw new EngineException(r.Text);
            }
            AfterEdit(targets);
            ToastUndo($"{done} onto {targets.Count} photo{(targets.Count == 1 ? "" : "s")}.", kept);
        }
        catch (EngineException e) { ShowToast("Could not apply the settings: " + e.Message, InfoBarSeverity.Error); }
        finally { BusyEnd(); }
    }

    /// <summary>The settings of the last photo edited, onto this one.</summary>
    public async Task ApplyPreviousAsync()
    {
        var targets = Targets().Where(p => p.ImgId != _previousPhoto?.ImgId).ToList();
        if (_previousPhoto is not { } previous || targets.Count == 0)
        {
            ShowToast("Open another photo first: Previous copies from the last one you edited.", InfoBarSeverity.Informational);
            return;
        }
        await CopyOntoAsync(previous, targets, "Applied the previous photo's settings");
    }

    /// <summary>The open (or first selected) photo's settings onto the rest of the selection.</summary>
    public async Task SyncSettingsAsync()
    {
        var picked = SelectedPhotos();
        var source = _editor?.Photo ?? picked.FirstOrDefault();
        var targets = picked.Where(p => p.ImgId != source?.ImgId).ToList();
        if (source is null || targets.Count == 0)
        {
            ShowToast("Select the photos to sync to (Ctrl+click or Shift+click).", InfoBarSeverity.Informational);
            return;
        }
        await CopyOntoAsync(source, targets, "Synced the settings");
    }

    private async void OnApplyPreset(object sender, RoutedEventArgs e) => await ApplyPresetToAsync(Targets());

    /// <summary>Ask for one of the presets and put it on every photo given.</summary>
    private async Task ApplyPresetToAsync(IReadOnlyList<PhotoItem> photos)
    {
        if (_engine is null) return;
        if (photos.Count == 0) { ShowToast("Select photos first.", InfoBarSeverity.Informational); return; }
        var s = photos.Count == 1 ? "" : "s";
        try
        {
            var listed = await _engine.CallAsync("list_styles", new JsonObject { ["limit"] = 2000 });
            var presets = Preset.ParseList(listed.IsError ? null : listed.Json?["styles"]);
            var list = new StackPanel { Margin = new Thickness(0, 0, 16, 0) };
            var search = new TextBox { PlaceholderText = "Search presets" };
            var body = new StackPanel { Spacing = 8, Width = 400 };
            body.Children.Add(search);
            body.Children.Add(new ScrollViewer { Content = list, Height = 400 });
            var dialog = new ContentDialog { Title = $"Apply a preset to {photos.Count} photo{s}", Content = body, CloseButtonText = "Cancel", XamlRoot = Content.XamlRoot };
            Preset? chosen = null;
            void Fill() => EditorView.FillPresetList(list, presets, search.Text, p => { chosen = p; dialog.Hide(); });
            search.TextChanged += (_, _) => Fill();
            Fill();
            await dialog.ShowInTurnAsync();
            if (chosen is not { } preset) return;
            if (_editor is not null) await _editor.SaveNowAsync();
            BusyBegin();
            try
            {
                var kept = await KeepEditsAsync(photos);
                var r = await _engine.CallAsync("apply_style", new JsonObject
                {
                    ["name"] = preset.Name, ["imgids"] = new JsonArray(photos.Select(p => (JsonNode)p.ImgId).ToArray()),
                });
                AfterEdit(photos);
                if (r.IsError) ShowToast($"Could not apply {preset.Title}: {r.Text}", InfoBarSeverity.Error);
                else ToastUndo($"Applied {preset.Title} to {photos.Count} photo{s}.", kept);
            }
            finally { BusyEnd(); }
        }
        catch (EngineException e) { ShowToast("Could not apply the preset: " + e.Message, InfoBarSeverity.Error); }
    }

    /// <summary>Make the selected photos as bright as the open (or first selected) one, going by how each was shot.</summary>
    private async void OnMatchExposure(object sender, RoutedEventArgs e)
    {
        var picked = SelectedPhotos();
        var source = _editor?.Photo ?? picked.FirstOrDefault();
        var targets = picked.Where(p => p.ImgId != source?.ImgId).ToList();
        if (_engine is null || source is null || targets.Count == 0)
        {
            ShowToast("Select the photos to match (Ctrl+click or Shift+click).", InfoBarSeverity.Informational);
            return;
        }
        if (_editor is not null) await _editor.SaveNowAsync();
        BusyBegin();
        try
        {
            var kept = await KeepEditsAsync(targets);
            var r = await _engine.CallAsync("match_exposures", new JsonObject
            {
                ["reference"] = source.ImgId, ["imgids"] = new JsonArray(targets.Select(p => (JsonNode)p.ImgId).ToArray()),
            });
            if (r.IsError || r.Json is null) { ShowToast(r.Text, InfoBarSeverity.Error); return; }
            var (matched, skipped) = (r.Json["matched"]!.GetValue<int>(), r.Json["skipped"]!.GetValue<int>());
            AfterEdit(targets);
            ToastUndo($"Matched the exposure of {matched} photo{(matched == 1 ? "" : "s")}"
                      + (skipped > 0 ? $", {skipped} without shooting details left alone." : "."), matched > 0 ? kept : null);
        }
        catch (EngineException ex) { ShowToast(ex.Message, InfoBarSeverity.Error); }
        finally { BusyEnd(); }
    }

    /// <summary>Export with the format, size and folder used last time; asks when nothing was exported yet.</summary>
    public async Task ExportAgainAsync()
    {
        var photos = Targets();
        if (photos.Count == 0) { ShowToast("Select photos first.", InfoBarSeverity.Informational); return; }
        var folder = Prefs.GetString("export.folder");
        var found = Array.FindIndex(ExportOptions.Formats, f => f.Id == Prefs.GetString("export.format"));
        if (folder.Length == 0 || found < 0) { await ExportAsync(photos); return; }
        if (_editor is not null) await _editor.SaveNowAsync();
        var quality = int.TryParse(Prefs.GetString("export.quality"), out var q) ? q : 92;
        var size = int.TryParse(Prefs.GetString("export.size"), out var s) ? s : 0;
        var format = ExportOptions.Formats[found];
        await RunExportAsync(photos, folder, format.Id, format.Lossy ? quality : null, size);
    }

    private bool AutoAdvance => Prefs.GetBool("autoAdvance");

    /// <summary>After marking one photo, on to the next (the menu's switch, or Caps Lock).</summary>
    public void AdvanceAfter(IReadOnlyList<PhotoItem> photos)
    {
        var caps = InputKeyboardSource.GetKeyStateForCurrentThread(VirtualKey.CapitalLock).HasFlag(Windows.UI.Core.CoreVirtualKeyStates.Locked);
        if (!(AutoAdvance || caps) || photos.Count != 1 || _filter.Unrated) return;
        if (_editor is not null) { OpenNeighbor(_editor.Photo, 1); return; }
        var i = _photos.IndexOf(photos[0]) + 1;
        if (i <= 0 || i >= _photos.Count) return;
        PhotoGrid.SelectedItem = _photos[i];
        PhotoGrid.ScrollIntoView(_photos[i]);
    }

    private void OnAutoAdvance(object sender, RoutedEventArgs e)
    {
        Prefs.Set("autoAdvance", AutoAdvanceItem.IsChecked);
        ShowToast("Auto advance is " + (AutoAdvanceItem.IsChecked ? "on" : "off") + ".", InfoBarSeverity.Informational);
    }

    public void OpenEnd(bool last)
    {
        if (_photos.Count == 0) return;
        var photo = _photos[last ? _photos.Count - 1 : 0];
        if (_editor?.Photo == photo) return;
        OpenEditor(photo);
    }

    /// <summary>Choose a GPS track, then place the selected photos along it by when each was taken.</summary>
    private async void OnGpsTrack(object sender, RoutedEventArgs e)
    {
        var photos = SelectedPhotos();
        if (_engine is null || photos.Count == 0) { await ShowErrorAsync("Select the photos first."); return; }
        var picker = new Windows.Storage.Pickers.FileOpenPicker();
        picker.FileTypeFilter.Add(".gpx");
        WinRT.Interop.InitializeWithWindow.Initialize(picker, WinRT.Interop.WindowNative.GetWindowHandle(this));
        if ((await picker.PickSingleFileAsync())?.Path is not { } track) return;
        try
        {
            var r = await _engine.CallAsync("set_location",
                new JsonObject { ["imgids"] = new JsonArray(photos.Select(p => (JsonNode)p.ImgId).ToArray()), ["gpx"] = track });
            if (r.IsError || r.Json is null) { await ShowErrorAsync(r.Text); return; }
            var (placed, outside) = (r.Json["located"]!.GetValue<int>(), r.Json["outside"]!.GetValue<int>());
            CountText.Text = $"Placed {placed} photo{(placed == 1 ? "" : "s")}" + (outside > 0 ? $", {outside} taken outside the track" : "");
        }
        catch (EngineException ex) { await ShowErrorAsync(ex.Message); }
    }

    private async Task<string?> AskTextAsync(string title, string info, string text, string ok)
    {
        var box = new TextBox { Text = text };
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(box, title);
        var body = new StackPanel { Spacing = 8, Width = 380 };
        body.Children.Add(new TextBlock { Text = info, TextWrapping = TextWrapping.Wrap });
        body.Children.Add(box);
        var dlg = new ContentDialog { Title = title, Content = body, PrimaryButtonText = ok, CloseButtonText = "Cancel", DefaultButton = ContentDialogButton.Primary, XamlRoot = Content.XamlRoot };
        return await dlg.ShowInTurnAsync() == ContentDialogResult.Primary ? box.Text.Trim() : null;
    }

    /// <summary>Rename or re-date: then the list is read again, names and order included.</summary>
    private async Task ChangeFilesAsync(string tool, IReadOnlyList<PhotoItem> photos, string key, string value)
    {
        if (_engine is null) return;
        if (_editor is not null)
        {
            await _editor.SaveNowAsync();
            CloseEditor();                 // it holds the old name
        }
        BusyBegin();
        try
        {
            var r = await _engine.CallAsync(tool, new JsonObject { ["imgids"] = new JsonArray(photos.Select(p => (JsonNode)p.ImgId).ToArray()), [key] = value });
            if (r.IsError) ShowToast(r.Text, InfoBarSeverity.Error);
            else if ((int?)r.Json?["failed"] is > 0 and var failed)
                ShowToast($"{failed} could not be moved: a file of that name is already there, or it is missing", InfoBarSeverity.Warning);
            // a move changes the folders in the sidebar too
            if (tool == "move_images") await RefreshAsync(); else await LoadPhotosAsync();
        }
        catch (EngineException e) { ShowToast(e.Message, InfoBarSeverity.Error); }
        finally { BusyEnd(); }
    }

    /// <summary>Title, caption, creator, copyright and keywords of the selected photos.</summary>
    private async Task EditInfoAsync(IReadOnlyList<PhotoItem>? photos = null)
    {
        photos ??= Targets();
        if (_engine is null || photos.Count == 0) { ShowToast("Select photos first.", InfoBarSeverity.Informational); return; }
        JsonArray Ids() => new(photos.Select(p => (JsonNode)JsonValue.Create(p.ImgId)!).ToArray());
        try
        {
            var got = await _engine.CallAsync("get_info", new JsonObject { ["imgids"] = Ids() });
            if (got.IsError || got.Json is not { } info) { ShowToast(got.Text, InfoBarSeverity.Error); return; }
            var mixed = (info["mixed"] as JsonArray)?.Select(m => m!.GetValue<string>()).ToHashSet() ?? [];
            var panel = new StackPanel { Spacing = 12, Width = 420 };
            if (photos.Count > 1)
                panel.Children.Add(new TextBlock { Text = $"{photos.Count} photos: a field you leave alone stays as each photo has it, and only the keywords they all share are listed.", TextWrapping = TextWrapping.Wrap });
            var boxes = new Dictionary<string, TextBox>();
            foreach (var (key, title) in new[] { ("title", "Title"), ("caption", "Caption"), ("creator", "Creator"), ("copyright", "Copyright") })
            {
                boxes[key] = new TextBox { Header = title, Text = info[key]?.GetValue<string>() ?? "", PlaceholderText = mixed.Contains(key) ? "differs between photos" : "" };
                panel.Children.Add(boxes[key]);
            }
            // the creator and copyright last saved, so they are typed once
            var (creator, rights) = (Prefs.GetString("owner.creator", ""), Prefs.GetString("owner.copyright", ""));
            if (creator.Length > 0 || rights.Length > 0)
            {
                var mine = new HyperlinkButton { Content = "Fill in my creator and copyright" };
                mine.Click += (_, _) => { if (creator.Length > 0) boxes["creator"].Text = creator; if (rights.Length > 0) boxes["copyright"].Text = rights; };
                panel.Children.Add(mine);
            }
            var before = (info["keywords"] as JsonArray)?.Select(k => k!.GetValue<string>()).ToList() ?? [];
            var words = new TextBox { Header = "Keywords, separated by commas", Text = string.Join(", ", before), TextWrapping = TextWrapping.Wrap };
            panel.Children.Add(words);
            var dialog = new ContentDialog { Title = "Information", Content = panel, PrimaryButtonText = "Save", CloseButtonText = "Cancel",
                                             DefaultButton = ContentDialogButton.Primary, XamlRoot = Content.XamlRoot };
            if (await dialog.ShowInTurnAsync() != ContentDialogResult.Primary) return;
            var set = new JsonObject();
            foreach (var (key, box) in boxes)
                if (box.Text.Trim() != (info[key]?.GetValue<string>() ?? "")) set[key] = box.Text.Trim();
            foreach (var key in new[] { "creator", "copyright" })
                if (set[key]?.GetValue<string>() is { Length: > 0 } own) Prefs.Set("owner." + key, own);
            var after = words.Text.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries).Distinct().ToList();
            var add = after.Except(before).ToList();
            var remove = before.Except(after).ToList();
            var changed = set.Count > 0 || add.Count > 0 || remove.Count > 0;
            if (set.Count > 0) { set["imgids"] = Ids(); await _engine.CallAsync("set_info", set); }
            foreach (var (tags, off) in new[] { (add, false), (remove, true) })
                if (tags.Count > 0)
                    await _engine.CallAsync("tag_images", new JsonObject { ["imgids"] = Ids(), ["tags"] = new JsonArray(tags.Select(t => (JsonNode)JsonValue.Create(t)!).ToArray()), ["remove"] = off });
            if (changed) { ShowToast("Saved", InfoBarSeverity.Success); await RefreshAsync(keepPlace: true); }
        }
        catch (EngineException e) { ShowToast(e.Message, InfoBarSeverity.Error); }
    }

    /// <summary>Another version of each photo, with its own edits, starting from the same ones.</summary>
    private readonly HashSet<int> _editedOutside = [];

    /// <summary>A 16-bit copy of the photo as edited joins the library and opens in the image editor of your choice.</summary>
    private async Task EditInAnotherAppAsync(PhotoItem? photo)
    {
        photo ??= _editor?.Photo ?? SelectedPhotos().FirstOrDefault();
        if (_engine is null || photo is null) { ShowToast("Select a photo first.", InfoBarSeverity.Informational); return; }
        if (_editor is not null) await _editor.SaveNowAsync();
        BusyBegin();
        try
        {
            var r = await _engine.CallAsync("edit_copy", new JsonObject { ["imgid"] = photo.ImgId });
            if (r.IsError || r.Json is null) { ShowToast(r.Text, InfoBarSeverity.Error); return; }
            if (_editedOutside.Count == 0) Activated += OnBackFromOutside;
            _editedOutside.Add(r.Json["imgid"]!.GetValue<int>());
            await RefreshAsync(keepPlace: true);
            var file = await Windows.Storage.StorageFile.GetFileFromPathAsync(r.Json["path"]!.GetValue<string>());
            var options = new Windows.System.LauncherOptions { DisplayApplicationPicker = true };
            WinRT.Interop.InitializeWithWindow.Initialize(options, WinRT.Interop.WindowNative.GetWindowHandle(this));
            await Windows.System.Launcher.LaunchFileAsync(file, options);
        }
        catch (EngineException e) { ShowToast(e.Message, InfoBarSeverity.Error); }
        finally { BusyEnd(); }
    }

    /// <summary>Back in the window: the other program may have saved, so the copies are drawn again.</summary>
    private async void OnBackFromOutside(object sender, WindowActivatedEventArgs e)
    {
        if (e.WindowActivationState != WindowActivationState.Deactivated) await RefreshAsync(keepPlace: true);
    }

    private async void OnEditOutside(object sender, RoutedEventArgs e) => await EditInAnotherAppAsync(null);

    private async Task MakeVirtualCopyAsync(IReadOnlyList<PhotoItem>? photos = null)
    {
        photos ??= Targets();
        if (_engine is null || photos.Count == 0) { ShowToast("Select photos first.", InfoBarSeverity.Informational); return; }
        var made = 0;
        try
        {
            foreach (var p in photos)
            {
                var r = await _engine.CallAsync("duplicate_image", new JsonObject { ["imgid"] = p.ImgId, ["copy_edits"] = true });
                if (!r.IsError) made++;
            }
        }
        catch (EngineException e) { ShowToast(e.Message, InfoBarSeverity.Error); }
        ShowToast($"Made {made} virtual cop{(made == 1 ? "y" : "ies")}.", InfoBarSeverity.Success);
        await RefreshAsync(keepPlace: true);
    }

    private async Task RenameFilesAsync(IReadOnlyList<PhotoItem>? photos = null)
    {
        photos ??= Targets();
        if (photos.Count == 0) { ShowToast("Select photos first.", InfoBarSeverity.Informational); return; }
        var pattern = await AskTextAsync($"Rename {photos.Count} photo{(photos.Count == 1 ? "" : "s")}",
            "The files themselves are renamed, with their sidecars. Use {name} {seq} {date} {year} {month} {day}; the date is the capture date and the extension is kept.",
            photos.Count > 1 ? "{date}_{seq}" : Path.GetFileNameWithoutExtension(photos[0].Name), "Rename");
        if (!string.IsNullOrEmpty(pattern)) await ChangeFilesAsync("rename_images", photos, "pattern", pattern);
    }

    // a watched folder: what arrives there shows up by itself, until Lighthouse is closed
    private DispatcherTimer? _watchTimer;
    private string? _watched;
    private bool _watching;
    private int _watchNew;

    private async void OnWatchFolder(object sender, RoutedEventArgs e)
    {
        _watchTimer?.Stop();
        var on = WatchItem.IsChecked;
        _watched = on ? await PickFolderAsync() : null;
        WatchItem.IsChecked = _watched is not null;
        if (_watched is null) return;
        ShowToast($"Watching {Path.GetFileName(_watched)} for new photos", InfoBarSeverity.Informational);
        _watchTimer ??= NewWatchTimer();
        _watchTimer.Start();
    }

    private DispatcherTimer NewWatchTimer()
    {
        var timer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(4) };
        timer.Tick += async (_, _) =>
        {
            if (_engine is null || _watched is null || _watching) return;
            _watching = true;
            try
            {
                var r = await _engine.CallAsync("watch_folder", new JsonObject { ["folder"] = _watched });
                if (!r.IsError) _watchNew += (r.Json?["imported"] as JsonArray)?.Count ?? 0;
                if (_watchNew > 0 && _editor is null)      // not under someone's hands: after the editor is closed
                {
                    ShowToast($"Added {_watchNew} new photo{(_watchNew == 1 ? "" : "s")}", InfoBarSeverity.Success);
                    _watchNew = 0;
                    await RefreshAsync(keepPlace: true);
                }
            }
            catch (EngineException) { }        // the next look tries again
            finally { _watching = false; }
        };
        return timer;
    }

    /// <summary>Move the files themselves into another folder; edits and ratings stay with them.</summary>
    private async Task MoveFilesAsync(IReadOnlyList<PhotoItem>? photos = null)
    {
        photos ??= Targets();
        if (_engine is null || photos.Count == 0) { ShowToast("Select photos first.", InfoBarSeverity.Informational); return; }
        if (await PickFolderAsync() is { } folder) await ChangeFilesAsync("move_images", photos, "folder", folder);
    }

    private async void OnMoveFilesMenu(object sender, RoutedEventArgs e) => await MoveFilesAsync();

    private async void OnKeepHere(object sender, RoutedEventArgs e) => await OfflineCopiesAsync(true);
    private async void OnDropCopy(object sender, RoutedEventArgs e) => await OfflineCopiesAsync(false);

    /// <summary>Whole copies of the selected photos on this computer, for when their drive or share is away.</summary>
    private async Task OfflineCopiesAsync(bool keep)
    {
        var photos = Targets();
        if (_engine is null || photos.Count == 0) { ShowToast("Select photos first.", InfoBarSeverity.Informational); return; }
        ShowToast(keep ? "Copying to this computer\u2026" : "Removing the kept copies\u2026", InfoBarSeverity.Informational);
        var r = await _engine.CallAsync("offline_copies", new JsonObject
        {
            ["imgids"] = new JsonArray(photos.Select(p => (JsonNode)JsonValue.Create(p.ImgId)!).ToArray()), ["keep"] = keep,
        });
        if (r.IsError || r.Json is not JsonObject d) { ShowToast("Could not do that: " + r.Text, InfoBarSeverity.Error); return; }
        var (done, failed) = (d["done"]!.GetValue<int>(), d["failed"]!.GetValue<int>());
        ShowToast((keep ? $"{done} kept on this computer" : $"{done} kept copies removed") + (failed > 0 ? $", {failed} could not be reached" : ""),
                  InfoBarSeverity.Success);
    }

    private async Task ChangeCaptureTimeAsync(IReadOnlyList<PhotoItem>? photos = null)
    {
        photos ??= Targets();
        if (_engine is null || photos.Count == 0) { ShowToast("Select photos first.", InfoBarSeverity.Informational); return; }
        var taken = "";
        try
        {
            var r = await _engine.CallAsync("get_metadata", new JsonObject { ["imgid"] = photos[0].ImgId });
            if (r.Json?["exif"]?["datetime_taken"]?.GetValue<string>() is { Length: >= 19 } t)
                taken = t[..10].Replace(':', '-') + t[10..19];
        }
        catch (EngineException) { /* the box starts with a made-up time */ }
        var others = photos.Count > 2 ? $"; the other {photos.Count - 1} photos move by the same amount" : photos.Count == 2 ? "; the other photo moves by the same amount" : "";
        var to = await AskTextAsync("Change capture time", $"The new time of {photos[0].Name}{others}.",
            taken.Length > 0 ? taken : "2025-01-01 12:00:00", "Change");
        if (!string.IsNullOrEmpty(to)) await ChangeFilesAsync("set_capture_time", photos, "to", to);
    }

    private async void OnRenameFilesMenu(object sender, RoutedEventArgs e) => await RenameFilesAsync();

    private async void OnCaptureTimeMenu(object sender, RoutedEventArgs e) => await ChangeCaptureTimeAsync();

    private async void OnTransformMenu(object sender, RoutedEventArgs e)
    {
        if (sender is FrameworkElement { Tag: string op }) await TransformAsync(op);
    }

    private async void OnPreviousMenu(object sender, RoutedEventArgs e) => await ApplyPreviousAsync();

    private async void OnSyncMenu(object sender, RoutedEventArgs e) => await SyncSettingsAsync();

    private async void OnExportAgainMenu(object sender, RoutedEventArgs e) => await ExportAgainAsync();

    private void OnLightsOutMenu(object sender, RoutedEventArgs e) => LightsOut();

    /// <summary>Nothing but the photo on black; L, Esc or a click comes back, the arrows go on to the neighbors.</summary>
    public void LightsOut()
    {
        var photo = _editor?.Photo ?? SelectedPhotos().FirstOrDefault();
        if (photo is null || _engine is not { } engine) { ShowToast("Select a photo first.", InfoBarSeverity.Informational); return; }
        var window = new Window { Title = "Lights out" };
        var image = new Image { Stretch = Stretch.Uniform };
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(image, "The photo on black");
        var root = new Grid { Background = new SolidColorBrush(Colors.Black), IsTabStop = true };
        root.Children.Add(image);
        async void Load()
        {
            var wanted = photo;
            try
            {
                var r = await engine.CallAsync("preview", ScreenColor.For(new JsonObject { ["imgid"] = wanted.ImgId, ["size"] = 2048, ["format"] = "jpeg" }));
                if (r.IsError || r.ImageBytes is not { } bytes || wanted != photo) return;
                var bmp = new BitmapImage();
                using var stream = new InMemoryRandomAccessStream();
                await stream.WriteAsync(bytes.AsBuffer());
                stream.Seek(0);
                await bmp.SetSourceAsync(stream);
                if (wanted == photo) image.Source = bmp;
            }
            catch (EngineException) { window.Close(); }
        }
        root.Tapped += (_, _) => window.Close();
        root.KeyDown += (_, e) =>
        {
            if (e.Key is VirtualKey.Escape or VirtualKey.L) { e.Handled = true; window.Close(); return; }
            if (e.Key is not (VirtualKey.Left or VirtualKey.Right)) return;
            e.Handled = true;
            var i = _photos.IndexOf(photo) + (e.Key == VirtualKey.Left ? -1 : 1);
            if (i < 0 || i >= _photos.Count) return;
            photo = _photos[i];
            Load();
        };
        window.Content = root;
        window.AppWindow.SetPresenter(AppWindowPresenterKind.FullScreen);
        window.Activate();
        root.Focus(FocusState.Programmatic);
        Load();
    }
}
