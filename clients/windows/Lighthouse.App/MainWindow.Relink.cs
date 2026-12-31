using System.Text.Json.Nodes;
using Lighthouse.Core;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Windows.Storage.Pickers;
using WinRT.Interop;

namespace Lighthouse;

public sealed partial class MainWindow
{
    private HashSet<int> _missingRolls = [];
    private bool _relinkAsked;

    /// <summary>Menu on a folder in the sidebar: a name for it, and where it is when it cannot be found.</summary>
    private void AttachRollMenu(NavigationViewItem item, RollInfo roll)
    {
        var menu = new MenuFlyout();
        var rename = new MenuFlyoutItem { Text = "Rename…" };
        rename.Click += async (_, _) => await RenameRollAsync(roll);
        menu.Items.Add(rename);
        item.Margin = new Thickness(14 * roll.Depth, 0, 0, 0);      // inside the folder above it
        if (!roll.InProject && !_missingRolls.Contains(roll.Id))
        {
            var delete = new MenuFlyoutItem { Text = "Delete from disk…" };
            delete.Click += async (_, _) => await DeleteRollAsync(roll);
            menu.Items.Add(delete);
        }
        if (_missingRolls.Contains(roll.Id))
        {
            var locate = new MenuFlyoutItem { Text = "Locate the folder…" };
            locate.Click += async (_, _) => await ShowRelinkAsync([roll]);
            menu.Items.Add(locate);
            item.Icon = new SymbolIcon(Symbol.Important);
        }
        item.ContextFlyout = menu;
    }

    /// <summary>Give a folder a name: the one the sidebar shows (kept in the project), or with the box ticked the folder's own.</summary>
    private async Task RenameRollAsync(RollInfo roll)
    {
        if (_engine is null) return;
        var folder = RollInfo.LastPart(roll.Folder);
        var box = new TextBox { Text = roll.Name, MinWidth = 320 };
        var disk = new CheckBox { Content = "Rename the folder on the disk too", Visibility = roll.InProject ? Visibility.Collapsed : Visibility.Visible };
        // on the disk it is the folder's own name that is edited, not the longer one the sidebar may show
        disk.Checked += (_, _) => box.Text = folder;
        disk.Unchecked += (_, _) => box.Text = roll.Name;
        var body = new StackPanel { Spacing = 10 };
        body.Children.Add(new TextBlock
        {
            TextWrapping = TextWrapping.Wrap,
            Text = "This is the name the sidebar shows. Leave it empty to go back to the folder's name (" + folder + ").",
        });
        body.Children.Add(box);
        body.Children.Add(disk);
        var dlg = new ContentDialog { Title = "Rename", XamlRoot = Content.XamlRoot, PrimaryButtonText = "Rename", CloseButtonText = "Cancel", DefaultButton = ContentDialogButton.Primary, Content = body };
        if (await dlg.ShowInTurnAsync() != ContentDialogResult.Primary) return;
        var tool = disk.IsChecked == true ? "rename_folder" : "rename_film_roll";
        await ChangeFolderAsync(tool, new JsonObject { ["film_roll"] = roll.Id, ["name"] = box.Text });
    }

    private async Task DeleteRollAsync(RollInfo roll)
    {
        if (_engine is null) return;
        var dlg = new ContentDialog
        {
            Title = "Delete “" + roll.Name + "” from disk?",
            XamlRoot = Content.XamlRoot,
            PrimaryButtonText = "Move to Recycle Bin",
            CloseButtonText = "Cancel",
            DefaultButton = ContentDialogButton.Close,
            Content = new TextBlock
            {
                TextWrapping = TextWrapping.Wrap,
                Text = "Its " + roll.Images + " photos and their sidecar files go to the Recycle Bin. Other files in the folder stay, and so do folders inside it.",
            },
        };
        if (await dlg.ShowInTurnAsync() != ContentDialogResult.Primary) return;
        await ChangeFolderAsync("delete_folder", new JsonObject { ["film_roll"] = roll.Id });
    }

    /// <summary>Show the folders and photos as they now are, and say what did not work.</summary>
    private async Task ChangeFolderAsync(string tool, JsonObject args)
    {
        var r = await _engine!.CallAsync(tool, args);
        var failed = r.IsError ? null : (r.Json as JsonObject)?["failed"] as JsonArray;
        await RefreshPastRemovedAsync();
        if (r.IsError) ShowToast(r.Text, InfoBarSeverity.Error);
        else if (failed is { Count: > 0 })
            ShowToast(failed.Count + " could not be moved to the Recycle Bin: " + failed[0]?["error"]?.GetValue<string>(), InfoBarSeverity.Warning);
    }

    private Dictionary<int, string>? _folderStates;     // per film roll, as the engine last said
    private DispatcherTimer? _folderWatch;
    private bool _askingFolders;

    /// <summary>After the sidebar is filled: ask how the folders are, now and every few seconds, so that a share that
    /// drops or returns is noticed.</summary>
    private async Task CheckMissingRollsAsync()
    {
        if (_folderWatch is null)
        {
            _folderWatch = new DispatcherTimer { Interval = TimeSpan.FromSeconds(6) };
            _folderWatch.Tick += async (_, _) => await CheckMissingRollsAsync();
            _folderWatch.Start();
        }
        if (_engine is not { } engine || _askingFolders) return;
        _askingFolders = true;
        try
        {
            var r = await engine.CallAsync("folder_status");
            if (!r.IsError && engine == _engine && FolderStatus.Parse(r.Text) is { } rows) await FoldersSeenAsync(engine, rows);
        }
        catch (EngineException) { }      // the engine stopped; the next tick asks its successor
        finally { _askingFolders = false; }
    }

    private void ForgetFolders()
    {
        _folderStates = null;
        _missingRolls = [];
        _relinkAsked = false;
        FolderBar.IsOpen = false;
    }

    private async Task FoldersSeenAsync(EngineClient engine, List<FolderStatus> rows)
    {
        var first = _folderStates is null;
        var before = _folderStates ?? [];
        var states = rows.ToDictionary(r => r.Id, r => r.State);
        _folderStates = states;
        _missingRolls = states.Where(s => s.Value != "ok").Select(s => s.Key).ToHashSet();
        var text = FolderStatus.Summary(rows);
        if (FolderBar.Message != text) FolderBar.Message = text;
        FolderBar.IsOpen = text.Length > 0;
        var changed = states.Count != before.Count || states.Any(s => before.GetValueOrDefault(s.Key, "ok") != s.Value);
        if (states.Any(s => s.Value == "ok" && before.GetValueOrDefault(s.Key, "ok") != "ok"))
        {
            ShowToast("The photos are available again", InfoBarSeverity.Success);
            foreach (var p in _photos)
            {
                p.Retry();
                if (PhotoGrid.ContainerFromItem(p) is not null) _ = p.LoadThumbnailAsync(engine);
            }
            _editor?.Reread();
        }
        // asked once: about everything that is not there when the project opens (it may be from another computer), and
        // later only about folders moved or deleted, since a share that drops only needs connecting again
        var ask = states.Where(s => s.Value == "missing" || (first && s.Value == "offline")).Select(s => s.Key).ToHashSet();
        if (!changed) return;
        var l = await engine.CallAsync("list_film_rolls");
        if (l.IsError) return;
        var all = RollInfo.Parse(l.Text);
        foreach (var item in Nav.MenuItems.OfType<NavigationViewItem>())
            if (item.Tag is int id && all.FirstOrDefault(x => x.Id == id) is { } info)
            {
                if (!_missingRolls.Contains(id)) item.Icon = new SymbolIcon(Symbol.Folder);
                AttachRollMenu(item, info);
            }
        if (ask.Count == 0 || _relinkAsked) return;
        _relinkAsked = true;
        await ShowRelinkAsync(all.Where(r => ask.Contains(r.Id)).ToList());
    }

    private async void OnPhotosNotFound(object sender, RoutedEventArgs e) => await ShowRelinkAsync(null);

    /// <summary>Photos whose folder is not where the project says: the project was opened on another computer, a drive has another
    /// letter, a folder was moved. One window lists every folder that cannot be found and lets the user say where each one is now
    /// (or one folder that holds them all).</summary>
    private async Task ShowRelinkAsync(List<RollInfo>? only)
    {
        if (_engine is null) return;
        var engine = _engine;
        var rolls = only;
        if (rolls is null)
        {
            var r = await engine.CallAsync("list_film_rolls");
            rolls = RollInfo.Parse(r.Text).Where(x => _missingRolls.Contains(x.Id)).ToList();
            if (rolls.Count == 0) { ShowToast("No photos are missing.", InfoBarSeverity.Success); return; }
        }
        var rows = new Dictionary<int, (TextBlock Sub, Button Locate)>();
        var list = new StackPanel { Spacing = 10 };
        var done = new HashSet<int>();
        ContentDialog? dlg = null;
        void Finished() { if (dlg is not null) dlg.CloseButtonText = done.Count == rolls.Count ? "Done" : "Not now"; }
        async Task Relink(RollInfo roll, string folder, bool quiet)
        {
            try
            {
                var res = await engine.CallAsync("relink_film_roll", new JsonObject { ["film_roll"] = roll.Id, ["folder"] = folder });
                if (res.IsError) { if (!quiet) ShowToast(res.Text, InfoBarSeverity.Error); return; }
                var found = res.Json?["found"]?.GetValue<int>() ?? 0;
                var total = res.Json?["images"]?.GetValue<int>() ?? roll.Images;
                rows[roll.Id].Sub.Text = $"{found} of {total} photos found in {folder}";
                rows[roll.Id].Locate.Visibility = Visibility.Collapsed;
                done.Add(roll.Id);
                _missingRolls.Remove(roll.Id);
                // folders that moved the same way were found with it
                foreach (var other in (res.Json?["also"] as JsonArray ?? []).Select(a => a?.GetValue<int>() ?? 0))
                    if (rows.TryGetValue(other, out var row))
                    {
                        row.Sub.Text = "found with it";
                        row.Locate.Visibility = Visibility.Collapsed;
                        done.Add(other);
                        _missingRolls.Remove(other);
                    }
                Finished();
            }
            catch (EngineException ex) { if (!quiet) ShowToast(ex.Message, InfoBarSeverity.Error); }
        }
        foreach (var roll in rolls)
        {
            var title = new TextBlock { Text = roll.Title, FontWeight = Microsoft.UI.Text.FontWeights.SemiBold };
            var sub = new TextBlock { Text = $"{roll.Folder}  ·  {roll.Images} photo{(roll.Images == 1 ? "" : "s")}", Opacity = 0.7, TextWrapping = TextWrapping.Wrap, FontSize = 12 };
            var locate = new Button { Content = "Locate…", VerticalAlignment = VerticalAlignment.Center };
            locate.Click += async (_, _) =>
            {
                if (await PickFolderAsync() is { } p) await Relink(roll, p, false);
            };
            rows[roll.Id] = (sub, locate);
            var grid = new Grid { ColumnSpacing = 12 };
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            var text = new StackPanel { Spacing = 2, Children = { title, sub } };
            grid.Children.Add(text);
            Grid.SetColumn(locate, 1);
            grid.Children.Add(locate);
            list.Children.Add(grid);
        }
        var all1 = new Button { Content = "They are all in one folder…", Visibility = rolls.Count > 1 ? Visibility.Visible : Visibility.Collapsed };
        all1.Click += async (_, _) =>
        {
            if (await PickFolderAsync() is not { } parent) return;
            // each missing folder is looked for by its own name inside the folder picked (or the folder itself, for one)
            foreach (var r in rolls.Where(r => !done.Contains(r.Id)))
                foreach (var c in RollInfo.Candidates(r, parent))
                    if (Directory.Exists(c)) { await Relink(r, c, true); break; }
        };
        var body = new StackPanel { Spacing = 12, Width = 520 };
        body.Children.Add(new TextBlock
        {
            TextWrapping = TextWrapping.Wrap, Opacity = 0.8,
            Text = "The edits are safe in the project. If these photos are on a network share or a drive, connect it and they come back by themselves. If they have moved (another computer, another drive letter, a new folder), say where they are now; folders that moved together are found together.",
        });
        body.Children.Add(new ScrollViewer { Content = list, MaxHeight = 300 });
        body.Children.Add(all1);
        dlg = new ContentDialog { Title = "Photos not found", XamlRoot = Content.XamlRoot, CloseButtonText = "Not now", DefaultButton = ContentDialogButton.Close, Content = body };
        await dlg.ShowInTurnAsync();
        if (done.Count > 0) { await RefreshAsync(); await CheckMissingRollsAsync(); }
    }

    // collections are tags under "Collections|", so they travel with a photo like any keyword
    private const string CollectionPrefix = "Collections|";
    private const string QuickCollection = "Collections|Quick Collection";

    private async void OnAddToCollection(object sender, RoutedEventArgs e) => await AskCollectionAsync();

    private async Task AskCollectionAsync()
    {
        if (SelectedPhotos().Count == 0) { ShowToast("Select the photos to add.", InfoBarSeverity.Informational); return; }
        var box = new TextBox { PlaceholderText = "Name of the collection" };
        var body = new StackPanel { Spacing = 8 };
        body.Children.Add(new TextBlock { Text = "A new name makes a new collection." });
        body.Children.Add(box);
        var dlg = new ContentDialog { Title = "Add to collection", XamlRoot = Content.XamlRoot, PrimaryButtonText = "Add", CloseButtonText = "Cancel", DefaultButton = ContentDialogButton.Primary, Content = body };
        if (await dlg.ShowInTurnAsync() != ContentDialogResult.Primary) return;
        // "|" would make it a nested one
        var name = string.Join(' ', box.Text.Replace('|', '/').Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries));
        if (name.Length > 0) await CollectAsync(CollectionPrefix + name);
    }

    private async Task CollectAsync(string tag, bool remove = false)
    {
        var photos = SelectedPhotos();
        if (_engine is null || photos.Count == 0) return;
        var ids = new JsonArray();
        foreach (var p in photos) ids.Add(p.ImgId);
        try
        {
            var r = await _engine.CallAsync("tag_images", new JsonObject { ["imgids"] = ids, ["tags"] = new JsonArray(tag), ["remove"] = remove });
            if (r.IsError) { ShowToast(r.Text, InfoBarSeverity.Error); return; }
            await RefreshAsync();
            ShowToast($"{(remove ? "Removed from" : "Added to")} {tag[CollectionPrefix.Length..]}", InfoBarSeverity.Success);
        }
        catch (EngineException ex) { ShowToast(ex.Message, InfoBarSeverity.Error); }
    }

    private async void OnRemovePhotos(object sender, RoutedEventArgs e) => await RemoveSelectedAsync();

    /// <summary>Take the selected photos out of the library; their files stay unless the Recycle Bin is asked for.</summary>
    private async Task RemoveSelectedAsync()
    {
        if (_engine is null) return;
        var photos = SelectedPhotos();
        if (photos.Count == 0) { ShowToast("Select the photos to remove.", InfoBarSeverity.Informational); return; }
        var dlg = new ContentDialog
        {
            Title = photos.Count == 1 ? "Remove this photo?" : $"Remove these {photos.Count} photos?", XamlRoot = Content.XamlRoot,
            PrimaryButtonText = "Remove from library", SecondaryButtonText = "Move to Recycle Bin", CloseButtonText = "Cancel", DefaultButton = ContentDialogButton.Close,
            Content = new TextBlock
            {
                TextWrapping = TextWrapping.Wrap,
                Text = "Removing from the library forgets the edits, rating and labels and leaves the files where they are. "
                       + "Moving to the Recycle Bin also puts the files there, where they can be got back from.",
            },
        };
        var answer = await dlg.ShowInTurnAsync();
        if (answer == ContentDialogResult.None) return;
        var trash = answer == ContentDialogResult.Secondary;
        var ids = new JsonArray();
        foreach (var p in photos) ids.Add(p.ImgId);
        try
        {
            var r = await _engine.CallAsync("remove_images", new JsonObject { ["imgids"] = ids, ["trash"] = trash });
            if (r.IsError) { ShowToast(r.Text, InfoBarSeverity.Error); return; }
            var n = (r.Json?["removed"] as JsonArray)?.Count ?? 0;
            var failed = r.Json?["failed"] as JsonArray;
            await RefreshPastRemovedAsync();
            if (failed is { Count: > 0 })
                ShowToast($"{failed.Count} could not be moved to the Recycle Bin and stayed in the library: {failed[0]?["error"]}", InfoBarSeverity.Warning);
            else
                ShowToast($"{n} photo{(n == 1 ? "" : "s")} {(trash ? "moved to the Recycle Bin" : "removed from the library")}", InfoBarSeverity.Success);
        }
        catch (EngineException ex) { ShowToast(ex.Message, InfoBarSeverity.Error); }
    }

    /// <summary>Show the list again after photos may have left it. The editor does not stay on one that is gone: it
    /// moves to the photo now in that place, or closes.</summary>
    private async Task RefreshPastRemovedAsync()
    {
        var open = _editor?.Photo;
        var at = open is null ? -1 : _photos.IndexOf(open);
        await RefreshAsync();
        if (open is null || _editor is null || _photos.Any(p => p.ImgId == open.ImgId)) return;
        CloseEditor();
        if (_photos.Count > 0) OpenEditor(_photos[Math.Clamp(at, 0, _photos.Count - 1)]);
    }

    /// <summary>Edits live in the project and no .xmp file is made beside the photos unless asked: this asks.</summary>
    private async void OnWriteXmp(object sender, RoutedEventArgs e)
    {
        if (_engine is null) return;
        var photos = SelectedPhotos();
        if (photos.Count == 0) { ShowToast("Select the photos to write XMP files for.", InfoBarSeverity.Informational); return; }
        var dlg = new ContentDialog
        {
            Title = "Write XMP files?", XamlRoot = Content.XamlRoot, PrimaryButtonText = "Write XMP files", CloseButtonText = "Cancel", DefaultButton = ContentDialogButton.Primary,
            Content = new TextBlock
            {
                TextWrapping = TextWrapping.Wrap,
                Text = $"This puts a small .xmp file beside each of the {photos.Count} selected photos, holding its edits, rating and labels, for other programs to read. "
                       + "The photos themselves are not changed, and your edits stay in the project either way.",
            },
        };
        if (await dlg.ShowInTurnAsync() != ContentDialogResult.Primary) return;
        var ids = new JsonArray();
        foreach (var p in photos) ids.Add(p.ImgId);
        try
        {
            var r = await _engine.CallAsync("write_sidecars", new JsonObject { ["imgids"] = ids });
            if (r.IsError) { ShowToast(r.Text, InfoBarSeverity.Error); return; }
            var n = (r.Json?["written"] as JsonArray)?.Count ?? 0;
            ShowToast($"{n} XMP file{(n == 1 ? "" : "s")} written", InfoBarSeverity.Success);
        }
        catch (EngineException ex) { ShowToast(ex.Message, InfoBarSeverity.Error); }
    }

    /// <summary>The selected photos and their edits into a folder that imports anywhere, to move work to another computer.</summary>
    private async void OnCopyWithEdits(object sender, RoutedEventArgs e)
    {
        if (_engine is null) return;
        var photos = SelectedPhotos();
        if (photos.Count == 0) { ShowToast("Select the photos to copy.", InfoBarSeverity.Informational); return; }
        if (await PickFolderAsync() is not { } folder) return;
        var ids = new JsonArray();
        foreach (var p in photos) ids.Add(p.ImgId);
        BusyBegin();
        try
        {
            var r = await _engine.CallAsync("copy_with_edits", new JsonObject { ["imgids"] = ids, ["destination"] = folder });
            if (r.IsError) { ShowToast(r.Text, InfoBarSeverity.Error); return; }
            var n = (int?)r.Json?["photos"] ?? 0;
            var missing = (int?)r.Json?["missing"] ?? 0;
            ShowToast($"Copied {n} photo{(n == 1 ? "" : "s")} with edits. Import that folder to bring them in."
                      + (missing > 0 ? $" {missing} could not be found." : ""), InfoBarSeverity.Success);
        }
        catch (EngineException ex) { ShowToast(ex.Message, InfoBarSeverity.Error); }
        finally { BusyEnd(); }
    }
}
