using System.Text.Json.Nodes;
using Lighthouse.Core;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Input;
using Windows.ApplicationModel.DataTransfer;
using Windows.Storage;

namespace Lighthouse;

/// <summary>Library niceties the other clients have: search, thumbnail size, drop to import, the photo menu, smart sidebar entries.</summary>
public sealed partial class MainWindow
{
    private bool _merging;

    private async void OnMergeHdr(object sender, RoutedEventArgs e) => await MergeSelectedAsync("hdr");
    private async void OnMergePano(object sender, RoutedEventArgs e) => await MergeSelectedAsync("panorama");

    /// <summary>Merge the selected photos into one HDR picture ("hdr") or stitch them into a panorama ("panorama"). The
    /// photo open in the editor counts as one of them when others are selected. The result is a new photo beside the
    /// first, and it opens.</summary>
    public async Task MergeSelectedAsync(string mode)
    {
        if (_engine is null || _merging) return;
        var what = mode == "hdr" ? "an HDR picture" : "a panorama";
        var picked = SelectedPhotos();
        if (_editor is not null && picked.Count > 0 && !picked.Any(p => p.ImgId == _editor.Photo.ImgId))
            picked.Add(_editor.Photo);
        picked = _photos.Where(p => picked.Any(q => q.ImgId == p.ImgId)).ToList();
        if (picked.Count < 2)
        {
            ShowToast($"Select the photos for {what} first: Ctrl+click each one, or Shift+click a range.", InfoBarSeverity.Informational);
            return;
        }
        var hideBefore = Prefs.GetBool("mergeHideSources");
        var answer = await new MergeDialog(Content.XamlRoot, mode, picked.Count, null, hideBefore, false).AskAsync();
        if (answer is not { } chosen) return;
        Prefs.Set("mergeHideSources", chosen.Hide);
        _merging = true;
        try
        {
            if (_editor is not null) await _editor.FlushAsync();     // the edits made so far go into the merge
            ShowToast(mode == "hdr" ? "Merging to HDR…" : "Stitching the panorama…", InfoBarSeverity.Informational);
            var ids = new JsonArray();
            foreach (var p in picked) ids.Add(p.ImgId);
            var r = await _engine.CallAsync("merge_images", new JsonObject
            {
                ["imgids"] = ids, ["mode"] = mode, ["settings"] = MergeSettings.ToJson(chosen.Settings), ["hide_sources"] = chosen.Hide,
            });
            if (r.IsError || r.Json?["imgid"] is not { } id)
            {
                ShowToast("Could not merge the photos: " + r.Text, InfoBarSeverity.Error);
                return;
            }
            var newId = id.GetValue<int>();
            await RefreshAsync();
            await LoadPhotosAsync();
            if (_photos.FirstOrDefault(p => p.ImgId == newId) is { } made)
            {
                PhotoGrid.SelectedItems.Clear();
                PhotoGrid.SelectedItems.Add(made);
                if (_editor is not null) CloseEditor();
                OpenEditor(made);
            }
            ShowToast(mode == "hdr" ? $"Merged {picked.Count} photos to HDR" : $"Stitched {picked.Count} photos into a panorama",
                      InfoBarSeverity.Success);
        }
        catch (Exception ex) { ShowToast("Could not merge the photos: " + ex.Message, InfoBarSeverity.Error); }
        finally { _merging = false; }
    }

    private async void OnMergeSettings(object sender, RoutedEventArgs e)
    {
        var photo = _editor?.Photo ?? (SelectedPhotos() is [var one] ? one : null);
        if (photo is null) { ShowToast("Select the merged photo whose settings you want to change.", InfoBarSeverity.Informational); return; }
        await EditMergeAsync(photo);
    }

    /// <summary>Open the settings of a merged photo again; making the merge again replaces the picture.</summary>
    public async Task EditMergeAsync(PhotoItem photo)
    {
        if (_engine is null || _merging) return;
        var r = await _engine.CallAsync("get_merge", new JsonObject { ["imgid"] = photo.ImgId });
        if (r.IsError || MergeRecord.Parse(r.Text) is not { } rec) { ShowToast("This photo was not made by a merge.", InfoBarSeverity.Informational); return; }
        if (!rec.CanRedo)
        {
            await new ContentDialog { Title = "Cannot make this merge again", XamlRoot = Content.XamlRoot, CloseButtonText = "OK",
                Content = new TextBlock { Text = "Some of the photos it was made from are no longer in the project.", TextWrapping = TextWrapping.Wrap } }.ShowInTurnAsync();
            return;
        }
        var answer = await new MergeDialog(Content.XamlRoot, rec.Mode, rec.Sources, rec.Settings, rec.HideSources, true).AskAsync();
        if (answer is not { } chosen) return;
        _merging = true;
        try
        {
            if (_editor is not null) await _editor.FlushAsync();
            ShowToast("Making the merge again…", InfoBarSeverity.Informational);
            var res = await _engine.CallAsync("remerge", new JsonObject
            {
                ["imgid"] = photo.ImgId, ["settings"] = MergeSettings.ToJson(chosen.Settings), ["hide_sources"] = chosen.Hide,
            });
            if (res.IsError) { ShowToast("Could not make the merge again: " + res.Text, InfoBarSeverity.Error); return; }
            await LoadPhotosAsync();
            if (_editor is not null && _editor.Photo.ImgId == photo.ImgId) { CloseEditor(); OpenEditor(_photos.FirstOrDefault(p => p.ImgId == photo.ImgId) ?? photo); }
            ShowToast("Merge made again", InfoBarSeverity.Success);
        }
        catch (Exception ex) { ShowToast("Could not make the merge again: " + ex.Message, InfoBarSeverity.Error); }
        finally { _merging = false; }
    }

    private string? _view;      // a sidebar entry that narrows the library: "rejected", "label:red", "stars:3"

    /// <summary>The filter the user set, narrowed by the sidebar entry in use.</summary>
    private LibraryFilter ViewFilter() => _view switch
    {
        "rejected" => _filter with { Rejected = true },
        "flagged" => _filter with { Flagged = true },
        "edited" => _filter with { Edited = true },
        { } v when v.StartsWith("label:") => _filter with { Color = v[6..] },
        { } v when v.StartsWith("stars:") => _filter with { Rating = int.Parse(v[6..]) },
        _ => _filter,
    };

    private InfoBadge? _editedBadge;
    private int _editedAsk;

    /// <summary>Bring the Edited count up to date after a save or a reset. Calls close together make one request.</summary>
    private async void RefreshEditedCount()
    {
        var ask = ++_editedAsk;
        await Task.Delay(400);
        if (ask != _editedAsk || _engine is null || _editedBadge is null) return;
        try
        {
            var r = await _engine.CallAsync("list_images");
            // a big library's answer is read off the UI thread
            _editedBadge.Value = await Task.Run(() => (r.Json as JsonArray ?? []).Count(im => im?["edited"]?.GetValue<bool>() ?? false));
        }
        catch (EngineException) { }                                   // a stopped engine: the window reports it
    }

    private async Task AddViewItemsAsync()
    {
        if (_engine is null) return;
        var listed = await _engine.CallAsync("list_images");
        var all = await Task.Run(() => listed.Json as JsonArray ?? []);
        int rejected = 0, flagged = 0, edited = 0;
        var labels = LibraryFilter.Colors.ToDictionary(c => c, _ => 0);
        var stars = new int[6];
        foreach (var im in all)
        {
            var rej = im?["rejected"]?.GetValue<bool>() ?? false;
            if (rej) rejected++;
            if (im?["flagged"]?.GetValue<bool>() ?? false) flagged++;
            if (im?["edited"]?.GetValue<bool>() ?? false) edited++;
            foreach (var l in im?["color_labels"] as JsonArray ?? [])
                if (l?.GetValue<string>()?.ToLowerInvariant() is { } c && labels.ContainsKey(c)) labels[c]++;
            if (!rej)
                for (var n = 1; n <= (im?["rating"]?.GetValue<int>() ?? 0) && n <= 5; n++) stars[n]++;
        }
        NavigationViewItem Item(string text, string tag, Symbol icon, int count) =>
            new() { Content = text, Tag = "view:" + tag, Icon = new SymbolIcon(icon), InfoBadge = new InfoBadge { Value = count } };
        Nav.MenuItems.Add(new NavigationViewItemHeader { Content = "Quick filters" });
        var editedItem = Item("Edited", "edited", Symbol.Edit, edited);
        _editedBadge = editedItem.InfoBadge;
        Nav.MenuItems.Add(editedItem);
        Nav.MenuItems.Add(Item("Flagged", "flagged", Symbol.Flag, flagged));
        Nav.MenuItems.Add(Item("Rejected", "rejected", Symbol.Cancel, rejected));
        foreach (var c in LibraryFilter.Colors)
            Nav.MenuItems.Add(Item(char.ToUpper(c[0]) + c[1..] + " label", "label:" + c, Symbol.Tag, labels[c]));
        for (var n = 5; n >= 1; n--)
            Nav.MenuItems.Add(Item(new string('★', n) + (n < 5 ? " & up" : ""), "stars:" + n, Symbol.OutlineStar, stars[n]));
    }

    // -- search and size -------------------------------------------------
    private async void OnSearchChanged(object sender, TextChangedEventArgs e)
    {
        if (!_syncingFilter) OnFilterChanged(sender, e);
        await Task.CompletedTask;
    }

    private void OnThumbSize(object sender, Microsoft.UI.Xaml.Controls.Primitives.RangeBaseValueChangedEventArgs e)
    {
        foreach (var photo in _photos)
            if (PhotoGrid.ContainerFromItem(photo) is GridViewItem c) SizeTile(c);
    }

    /// <summary>The width of a tile in the editor's filmstrip: small, so the photo keeps the room.</summary>
    private double StripTileWidth = 150;
    private bool _stripTiles;

    private void SizeTile(DependencyObject container)
    {
        if (container is not GridViewItem { ContentTemplateRoot: FrameworkElement tile }) return;
        var width = _stripTiles ? StripTileWidth : SizeSlider.Value;
        tile.Width = width;
        if (tile is StackPanel sp && sp.Children.FirstOrDefault() is Border art) art.Height = width * 0.75;
    }

    // -- drop to import --------------------------------------------------
    private void OnGridDragOver(object sender, DragEventArgs e)
    {
        if (e.DataView.Contains(StandardDataFormats.StorageItems))
        {
            e.AcceptedOperation = DataPackageOperation.Copy;
            e.DragUIOverride.Caption = "Import these photos";
        }
    }

    private async void OnGridDrop(object sender, DragEventArgs e)
    {
        if (!e.DataView.Contains(StandardDataFormats.StorageItems)) return;
        var items = await e.DataView.GetStorageItemsAsync();
        // a dropped folder is imported whole; dropped files bring in the folder they sit in
        var folders = items.Select(i => i is StorageFolder f ? f.Path : Path.GetDirectoryName(i.Path)).Where(p => !string.IsNullOrEmpty(p))
                           .Distinct().ToList();
        foreach (var f in folders) await ImportAsync(f!);
    }

    // -- the photo menu --------------------------------------------------
    private void OnNavSize(object sender, SizeChangedEventArgs e) => FitPane();

    private async void OnEditInfoMenu(object sender, RoutedEventArgs e) => await WithSelection(EditInfoAsync);
    private async void OnVirtualCopyMenu(object sender, RoutedEventArgs e) => await WithSelection(MakeVirtualCopyAsync);
    private async void OnStackMenu(object sender, RoutedEventArgs e) =>
        await WithSelection(photos => StackAsync((string)((FrameworkElement)sender).Tag, photos));

    private async Task WithSelection(Func<List<PhotoItem>, Task> act)
    {
        var photos = SelectedPhotos().ToList();
        if (photos.Count == 0) { ShowToast("Select photos first.", InfoBarSeverity.Informational); return; }
        await act(photos);
    }

    private void OnGridRightTapped(object sender, RightTappedRoutedEventArgs e)
    {
        if (e.OriginalSource is not FrameworkElement { DataContext: PhotoItem photo }) return;
        if (!PhotoGrid.SelectedItems.Contains(photo)) { PhotoGrid.SelectedItems.Clear(); PhotoGrid.SelectedItems.Add(photo); }
        var targets = SelectedPhotos();
        var menu = new MenuFlyout();
        MenuFlyoutItem Item(string text, Func<Task> act)
        {
            var i = new MenuFlyoutItem { Text = text };
            i.Click += async (_, _) => await act();
            return i;
        }
        menu.Items.Add(Item("Open", () => { OpenEditor(photo); return Task.CompletedTask; }));
        menu.Items.Add(new MenuFlyoutSeparator());
        var rating = new MenuFlyoutSubItem { Text = "Rating" };
        for (var n = 0; n <= 5; n++)
        {
            var action = Culling.ActionFor((char)('0' + n))!;
            rating.Items.Add(Item(n == 0 ? "No stars" : new string('★', n), () => CullAsync(targets, action)));
        }
        menu.Items.Add(rating);
        var colors = new MenuFlyoutSubItem { Text = "Color label" };
        foreach (var c in LibraryFilter.Colors)
        {
            var action = new CullAction.Label(c);
            colors.Items.Add(Item(char.ToUpper(c[0]) + c[1..], () => CullAsync(targets, action)));
        }
        menu.Items.Add(colors);
        menu.Items.Add(Item(targets.All(t => t.Flagged) ? "Remove flag" : "Flag as pick", () => CullAsync(targets, new CullAction.Flag())));
        menu.Items.Add(Item(targets.All(t => t.Rejected) ? "Remove reject" : "Reject", () => CullAsync(targets, new CullAction.Reject())));
        menu.Items.Add(new MenuFlyoutSeparator());
        var turn = new MenuFlyoutSubItem { Text = "Rotate and flip" };
        foreach (var (text, op) in new[] { ("Rotate left", "rotate_left"), ("Rotate right", "rotate_right"), ("Flip horizontally", "flip_horizontal"), ("Flip vertically", "flip_vertical") })
            turn.Items.Add(Item(text, () => TransformAsync(op, targets)));
        menu.Items.Add(turn);
        menu.Items.Add(Item("Title, caption and keywords…", () => EditInfoAsync(targets)));
        menu.Items.Add(Item("Make virtual copy", () => MakeVirtualCopyAsync(targets)));
        var stacks = new MenuFlyoutSubItem { Text = "Stacks" };
        stacks.Items.Add(Item("Stack the selected photos", () => StackAsync("stack", targets)));
        stacks.Items.Add(Item("Unstack", () => StackAsync("unstack", targets)));
        stacks.Items.Add(Item("Stack bursts (shots 2 seconds apart)", () => StackAsync("bursts", targets)));
        menu.Items.Add(stacks);
        menu.Items.Add(Item("Edit in another app…", () => EditInAnotherAppAsync(targets.FirstOrDefault())));
        menu.Items.Add(Item("Rename files…", () => RenameFilesAsync(targets)));
        menu.Items.Add(Item("Change capture time…", () => ChangeCaptureTimeAsync(targets)));
        menu.Items.Add(Item("Copy settings", CopySettingsAsync));
        menu.Items.Add(Item("Paste settings", () => PasteSettingsAsync()));
        menu.Items.Add(Item("Reset edits", ResetEditsAsync));
        menu.Items.Add(new MenuFlyoutSeparator());
        menu.Items.Add(Item("Export…", () => ExportAsync(targets)));
        menu.Items.Add(Item("Show in Explorer", () => { ShowInExplorer(targets); return Task.CompletedTask; }));
        menu.Items.Add(Item("Copy file path", () =>
        {
            var text = new DataPackage();
            text.SetText(string.Join("\r\n", targets.Select(t => t.Path)));
            Clipboard.SetContent(text);
            ShowToast(targets.Count == 1 ? "File path copied." : $"{targets.Count} file paths copied.", InfoBarSeverity.Success);
            return Task.CompletedTask;
        }));
        menu.Items.Add(new MenuFlyoutSeparator());
        menu.Items.Add(Item("Add to collection…", AskCollectionAsync));
        menu.Items.Add(Item("Add to Quick Collection (B)", () => CollectAsync(QuickCollection)));
        if (_tag is { } tag && tag.StartsWith(CollectionPrefix, StringComparison.Ordinal))
            menu.Items.Add(Item("Remove from this collection", () => CollectAsync(tag, true)));
        menu.Items.Add(Item("Remove or move to the Recycle Bin…", RemoveSelectedAsync));
        menu.ShowAt((FrameworkElement)e.OriginalSource, e.GetPosition((FrameworkElement)e.OriginalSource));
        e.Handled = true;
    }

    private static void ShowInExplorer(IReadOnlyList<PhotoItem> photos)
    {
        // Explorer selects one file; several photos open the folder of the first
        if (photos.Count == 0) return;
        try
        {
            System.Diagnostics.Process.Start("explorer.exe", $"/select,\"{photos[0].Path}\"");
        }
        catch (Exception) { /* nothing to show */ }
    }
}
