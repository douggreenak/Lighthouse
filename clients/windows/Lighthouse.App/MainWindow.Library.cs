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

    private readonly List<NavigationViewItem> _viewItems = [];      // the quick filters of the sidebar
    private int _countsAsk;

    /// <summary>Bring the numbers beside the quick filters up to date after a save, a rating, a flag or a label. Calls close
    /// together make one request.</summary>
    private async void RefreshViewCounts()
    {
        var ask = ++_countsAsk;
        await Task.Delay(400);
        if (ask != _countsAsk || _engine is null || _viewItems.Count == 0) return;
        try { ShowViewCounts(await ViewCountsAsync()); }
        catch (EngineException) { }                                   // a stopped engine: the window reports it
    }

    private async Task<ViewCounts> ViewCountsAsync()
    {
        var listed = await _engine!.CallAsync("list_images");
        return await Task.Run(() => ViewCounts.Of(listed.Json as JsonArray));      // a big library's answer is read off the UI thread
    }

    private void ShowViewCounts(ViewCounts counts)
    {
        foreach (var item in _viewItems)
        {
            var view = ((string)item.Tag)[5..];
            item.InfoBadge.Value = counts[view];
            // labels and stars are listed once a photo has them: rows of zeros are only in the way
            item.Visibility = counts.Listed(view) || _view == view ? Visibility.Visible : Visibility.Collapsed;
        }
    }

    private async Task AddViewItemsAsync()
    {
        _viewItems.Clear();
        if (_engine is null) return;
        var counts = await ViewCountsAsync();
        if (counts.Total == 0) return;
        void Add(string text, string view, IconElement icon) => _viewItems.Add(
            new() { Content = text, Tag = "view:" + view, Icon = icon, InfoBadge = new InfoBadge { Value = 0 } });
        Add("Edited", "edited", new SymbolIcon(Symbol.Edit));
        Add("Flagged", "flagged", new SymbolIcon(Symbol.Flag));
        Add("Rejected", "rejected", new SymbolIcon(Symbol.Cancel));
        foreach (var c in LibraryFilter.Colors)
            Add(char.ToUpper(c[0]) + c[1..] + " label", "label:" + c, new FontIcon { Glyph = "\uEA3B", Foreground = PhotoItem.LabelBrush(c) });
        for (var n = 5; n >= 1; n--)
            Add(new string('★', n) + (n < 5 ? " & up" : ""), "stars:" + n, new SymbolIcon(Symbol.OutlineStar));
        ShowViewCounts(counts);
        Nav.MenuItems.Add(new NavigationViewItemHeader { Content = "Quick filters" });
        foreach (var item in _viewItems) Nav.MenuItems.Add(item);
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
        var width = _stripTiles ? StripTileWidth : GridTileWidth();
        tile.Width = width;
        // most photos are 3:2: with the picture's margins taken off, that is the shape left for it
        if (tile is StackPanel sp && sp.Children.FirstOrDefault() is Border art) art.Height = Math.Round((width - 12) * 2 / 3) + 8;
    }

    /// <summary>At least the size asked for, and wider when the columns would leave a gap at the right end.</summary>
    private double GridTileWidth()
    {
        const double around = 12;           // a tile's margin and border, both sides
        var room = PhotoGrid.ActualWidth - PhotoGrid.Padding.Left - PhotoGrid.Padding.Right - 1;
        var columns = Math.Floor(room / (SizeSlider.Value + around));
        return columns < 1 ? SizeSlider.Value : Math.Floor(room / columns) - around;
    }

    private double _tilesFor;

    private void OnGridSize(object sender, SizeChangedEventArgs e)
    {
        var width = GridTileWidth();
        if (_stripTiles || width == _tilesFor) return;
        _tilesFor = width;
        foreach (var photo in _photos)
            if (PhotoGrid.ContainerFromItem(photo) is GridViewItem c) SizeTile(c);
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
        // a dropped folder is imported whole, dropped pictures by themselves
        foreach (var folder in items.OfType<StorageFolder>().Where(f => !string.IsNullOrEmpty(f.Path))) await ImportAsync(folder.Path);
        var files = items.OfType<StorageFile>().Select(f => f.Path).Where(p => !string.IsNullOrEmpty(p)).ToList();
        if (files.Count > 0) await ImportAsync(new JsonObject { ["paths"] = new JsonArray(files.Select(p => (JsonNode)p).ToArray()) });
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
        menu.Items.Add(Item("Copy settings", CopySettingsAsync));
        menu.Items.Add(Item("Paste settings", () => PasteSettingsAsync()));
        menu.Items.Add(Item("Apply a preset…", () => ApplyPresetToAsync(targets)));
        menu.Items.Add(Item("Reset edits", ResetEditsAsync));
        menu.Items.Add(new MenuFlyoutSeparator());
        var turn = new MenuFlyoutSubItem { Text = "Rotate and flip" };
        foreach (var (text, op) in new[] { ("Rotate left", "rotate_left"), ("Rotate right", "rotate_right"), ("Flip horizontally", "flip_horizontal"), ("Flip vertically", "flip_vertical") })
            turn.Items.Add(Item(text, () => TransformAsync(op, targets)));
        menu.Items.Add(turn);
        var stacks = new MenuFlyoutSubItem { Text = "Stacks" };
        stacks.Items.Add(Item("Stack the selected photos", () => StackAsync("stack", targets)));
        stacks.Items.Add(Item("Unstack", () => StackAsync("unstack", targets)));
        stacks.Items.Add(Item("Stack bursts (shots 2 seconds apart)", () => StackAsync("bursts", targets)));
        menu.Items.Add(stacks);
        var collections = new MenuFlyoutSubItem { Text = "Collections" };
        collections.Items.Add(Item("Add to collection…", AskCollectionAsync));
        collections.Items.Add(Item("Add to Quick Collection (B)", () => CollectAsync(QuickCollection)));
        if (_tag is { } tag && tag.StartsWith(CollectionPrefix, StringComparison.Ordinal))
            collections.Items.Add(Item("Remove from this collection", () => CollectAsync(tag, true)));
        menu.Items.Add(collections);
        menu.Items.Add(Item("Make virtual copy", () => MakeVirtualCopyAsync(targets)));
        menu.Items.Add(Item("AI Denoise…", () => AskDenoiseAsync(targets)));
        menu.Items.Add(Item("Super Resolution…", () => AskEnlargeAsync(targets)));
        menu.Items.Add(Item("Title, caption and keywords…", () => EditInfoAsync(targets)));
        menu.Items.Add(new MenuFlyoutSeparator());
        menu.Items.Add(Item("Export…", () => ExportAsync(targets)));
        menu.Items.Add(Item("Edit in another app…", () => EditInAnotherAppAsync(targets.FirstOrDefault())));
        menu.Items.Add(Item("Show in Explorer", () => { ShowInExplorer(targets); return Task.CompletedTask; }));
        var files = new MenuFlyoutSubItem { Text = "Files" };
        files.Items.Add(Item("Rename files…", () => RenameFilesAsync(targets)));
        files.Items.Add(Item("Change capture time…", () => ChangeCaptureTimeAsync(targets)));
        files.Items.Add(Item("Copy file path", () =>
        {
            var text = new DataPackage();
            text.SetText(string.Join("\r\n", targets.Select(t => t.Path)));
            Clipboard.SetContent(text);
            ShowToast(targets.Count == 1 ? "File path copied." : $"{targets.Count} file paths copied.", InfoBarSeverity.Success);
            return Task.CompletedTask;
        }));
        menu.Items.Add(files);
        menu.Items.Add(new MenuFlyoutSeparator());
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
