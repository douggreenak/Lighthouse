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
        if (_missingRolls.Contains(roll.Id))
        {
            var locate = new MenuFlyoutItem { Text = "Locate the folder…" };
            locate.Click += async (_, _) => await ShowRelinkAsync([roll]);
            menu.Items.Add(locate);
            item.Icon = new SymbolIcon(Symbol.Important);
        }
        item.ContextFlyout = menu;
    }

    /// <summary>Give a folder in the sidebar the name it is to be shown by (kept in the project; the folder itself is not touched).</summary>
    private async Task RenameRollAsync(RollInfo roll)
    {
        if (_engine is null) return;
        var box = new TextBox { Text = roll.Name, MinWidth = 320 };
        var body = new StackPanel { Spacing = 10 };
        body.Children.Add(new TextBlock
        {
            TextWrapping = TextWrapping.Wrap,
            Text = "This is the name the sidebar shows. The folder on the disk keeps its own name. Leave it empty to go back to the folder's name ("
                   + RollInfo.LastPart(roll.Folder) + ").",
        });
        body.Children.Add(box);
        var dlg = new ContentDialog { Title = "Rename", XamlRoot = Content.XamlRoot, PrimaryButtonText = "Rename", CloseButtonText = "Cancel", DefaultButton = ContentDialogButton.Primary, Content = body };
        if (await dlg.ShowInTurnAsync() != ContentDialogResult.Primary) return;
        await _engine.CallAsync("rename_film_roll", new JsonObject { ["film_roll"] = roll.Id, ["name"] = box.Text });
        await RefreshAsync();
    }

    /// <summary>After the sidebar is filled: find the rolls that are not there (off the UI thread) and, if any, say so.</summary>
    private async Task CheckMissingRollsAsync()
    {
        if (_engine is null) return;
        var r = await _engine.CallAsync("list_film_rolls");
        if (r.IsError) return;
        var all = RollInfo.Parse(r.Text);
        var gone = await Task.Run(() => RollInfo.Missing(all));
        _missingRolls = gone.Select(g => g.Id).ToHashSet();
        if (gone.Count == 0) return;
        foreach (var item in Nav.MenuItems.OfType<NavigationViewItem>())
            if (item.Tag is int id && _missingRolls.Contains(id) && all.FirstOrDefault(x => x.Id == id) is { } info) AttachRollMenu(item, info);
        if (_relinkAsked) return;
        _relinkAsked = true;
        await ShowRelinkAsync(gone);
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
            var all = RollInfo.Parse(r.Text);
            rolls = await Task.Run(() => RollInfo.Missing(all));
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
            Text = "This project was made on another computer, or the photos have been moved. The edits are safe in the project; Lighthouse only needs to know where the photos are now.",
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
            await RefreshAsync();
            if (failed is { Count: > 0 })
                ShowToast($"{failed.Count} could not be moved to the Recycle Bin and stayed in the library: {failed[0]?["error"]}", InfoBarSeverity.Warning);
            else
                ShowToast($"{n} photo{(n == 1 ? "" : "s")} {(trash ? "moved to the Recycle Bin" : "removed from the library")}", InfoBarSeverity.Success);
        }
        catch (EngineException ex) { ShowToast(ex.Message, InfoBarSeverity.Error); }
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
