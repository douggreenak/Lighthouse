using System.Collections.ObjectModel;
using System.Runtime.InteropServices.WindowsRuntime;
using System.Text;
using System.Text.Json.Nodes;
using Lighthouse.Core;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Input;
using Microsoft.UI.Xaml.Media.Imaging;
using Windows.Graphics.Imaging;
using Windows.Storage;
using Windows.Storage.Pickers;
using Windows.Storage.Streams;
using Windows.System;
using WinRT.Interop;

namespace Lighthouse;

public sealed partial class MainWindow : Window
{
    private readonly PhotoList _photos = [];
    private EngineClient? _engine;
    private string? _importDir;
    private string? _screenshot;
    private double _screenshotDelay = 6;
    private bool _openFirst;
    private bool _zoomFirst;
    private Windows.Graphics.SizeInt32? _windowSize;
    private bool _cropFirst;
    private readonly List<(string Key, double Value)> _sets = [];
    private string? _addLocal;
    private bool _slideshow;
    private string? _printTest;     // for testing: develop the first photo for printing into this file, and do not open the print dialog
    private string? _mapAt;          // for screenshots: "lat,lon" gives the first photo that position and opens the map
    private double _zoomSteps;
    private bool _liftCurve;
    private string? _presetName;
    private bool _undoAfter;
    private string? _cullKeys;
    private int _filterRating;
    private bool _filterRejected;
    private LibraryFilter _filter = new();
    private int? _roll;
    private string? _tag;
    private bool _syncingFilter;
    private EditorView? _editor;
    private string _configDir = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "Lighthouse");
    private bool _configGiven;                 // --configdir or a project file on the command line: open it, no welcome screen
    private string? _projectPath;
    private bool _showWelcome;                 // for screenshots: the welcome screen even with a library named

    public MainWindow()
    {
        InitializeComponent();
        // the screen's color profile, asked again when the window is moved: it may be on another monitor now
        var window = WinRT.Interop.WindowNative.GetWindowHandle(this);
        ScreenProfile.Read(window);
        AppWindow.Changed += (_, moved) => { if (moved.DidPositionChange) ScreenProfile.Read(window); };
        AutoAdvanceItem.IsChecked = AutoAdvance;
        BuildPasteOnlyMenu();
        Title = "Lighthouse";
        try { AppWindow.SetIcon(System.IO.Path.Combine(AppContext.BaseDirectory, "Lighthouse.ico")); } catch (Exception) { }
        SystemBackdrop = new Microsoft.UI.Xaml.Media.MicaBackdrop();          // Windows 11; plain on 10
        ExtendsContentIntoTitleBar = true;
        SetTitleBar(AppTitleBar);
        PhotoGrid.ItemsSource = _photos;
        ((FrameworkElement)Content).PreviewKeyDown += OnWindowKey;
        ((FrameworkElement)Content).KeyDown += OnLibraryKey;
        // a tile takes the press for its own selection, so ask to hear of handled ones too
        PhotoGrid.AddHandler(UIElement.PointerPressedEvent, new PointerEventHandler(OnGridMiddlePress), true);
        BuildFilterControls();
        ParseArguments(Environment.GetCommandLineArgs().Skip(1).ToArray());
        RestoreWindow();
        // a picture of the content has no Mica behind it, so give it a plain background of the theme's own
        // the picture is of the content at the size asked for, which may be bigger than the screen the app is on
        if (_screenshot is not null && _windowSize is { } big && Content is Grid sized) { sized.Width = big.Width; sized.Height = big.Height; }
        if (_screenshot is not null && Content is Grid root)
            root.Background = (Microsoft.UI.Xaml.Media.Brush)Application.Current.Resources["ApplicationPageBackgroundThemeBrush"];
        // closing the window with an edit still waiting for its delay: save it first, then close for real
        var flushedOnClose = false;
        AppWindow.Closing += async (_, e) =>
        {
            if (_editor is null || flushedOnClose) return;
            e.Cancel = true;
            flushedOnClose = true;
            try { await _editor.FlushAsync(); } catch (Exception) { }
            Close();
        };
        Closed += (_, _) =>
        {
            RememberWindow();
            // off the UI thread and waited for: the process is about to end, and the copy back to a share must finish first
            var engine = _engine; var project = _project;
            Task.Run(async () =>
            {
                if (engine is not null) await engine.DisposeAsync();
                if (project is { Remote: not null }) ProjectSync.Push(project);
            }).Wait(TimeSpan.FromMinutes(5));
        };
        // an error dialog needs a loaded window, so start once the content is up
        ((FrameworkElement)Content).Loaded += (_, _) => _ = BeginAsync();
    }

    private void ParseArguments(string[] args)
    {
        for (var i = 0; i < args.Length; i++)
        {
            var next = i + 1 < args.Length ? args[i + 1] : null;
            switch (args[i])
            {
                case "--configdir" when next is not null: _configDir = next; _configGiven = true; break;
                case "--project" when next is not null: _projectPath = next; break;
                case "--snap-dir" when next is not null: WatchForSnaps(next); break;                             // for UI tests: pictures on request
                case "--welcome": _showWelcome = true; break;                                                       // for screenshots: the welcome screen
                case "--import-dir" when next is not null: _importDir = next; break;
                case "--screenshot" when next is not null: _screenshot = next; break;
                case "--screenshot-delay" when next is not null && double.TryParse(next, out var d): _screenshotDelay = d; break;
                case "--section" when next is not null: EditorView.InitialSection = next; break;                 // for screenshots: the panel to open
                case "--slideshow": _slideshow = true; break;
                case "--print-test" when next is not null: _printTest = next; break;
                case "--map" when next is not null: _mapAt = next; break;
                case "--open-first": _openFirst = true; break;     // for screenshots: show the first photo in the viewer
                case "--zoom": _zoomFirst = true; break;
                case "--window" when next is not null:          // for screenshots: `--window 1800x1100`, the window's size
                    var wh = next.ToLowerInvariant().Split('x');
                    if (wh.Length == 2 && int.TryParse(wh[0], out var ww) && int.TryParse(wh[1], out var wht)) _windowSize = new Windows.Graphics.SizeInt32(ww, wht);
                    break;
                case "--crop": _cropFirst = true; break;       // for screenshots: open the crop tool
                case "--set" when next is not null && next.Split('=') is [var k, var v] && double.TryParse(v, System.Globalization.NumberStyles.Float,
                    System.Globalization.CultureInfo.InvariantCulture, out var num): _sets.Add((k, num)); break;   // for screenshots: move a slider
                case "--cull" when next is not null: _cullKeys = next; break;                                    // for screenshots: keys typed on the first photo
                case "--filter-rating" when next is not null && int.TryParse(next, out var fr): _filterRating = fr; break;
                case "--filter-rejected": _filterRejected = true; break;
                case "--zoom-steps" when next is not null: _zoomSteps = double.Parse(next, System.Globalization.CultureInfo.InvariantCulture); break;   // for screenshots: wheel notches from the center
                case "--add-local" when next is not null: _addLocal = next; break;                              // for screenshots: add a "gradient", "radial" or "brush" adjustment with exposure +1.5, or a "spot"
                case "--lift-curve": _liftCurve = true; break;                                                    // for screenshots: lift the tone curve's middle
                case "--undo": _undoAfter = true; break;                                                          // for screenshots: undo the last step
                case "--preset" when next is not null: _presetName = next; break;                                  // for screenshots: apply a preset
            }
        }
    }

    private async Task StartAsync()
    {
        BusyBegin();
        try
        {
            _engine = await EngineClient.StartAsync(_configDir);
            WatchCards();
            _engine.Stopped += () => DispatcherQueue.TryEnqueue(() => _ = EngineStoppedAsync());
            _engine.Progress += (what, fraction) =>
            {
                if (what == "import_images") DispatcherQueue.TryEnqueue(() => CountText.Text = $"Importing… {(int)Math.Round(fraction * 100)}%");
                if (what == "download_ai_model") DispatcherQueue.TryEnqueue(() => DenoiseDownloading(fraction));
            };
            _engine.Tablet += change => DispatcherQueue.TryEnqueue(() => OnTablet(change));
            _engine.Changed += what => { if (what.Contains("external")) DispatcherQueue.TryEnqueue(ScheduleExternalReload); };   // another program changed the library
            _ = _engine.CallAsync("backup_library", new JsonObject { ["if_older_than_hours"] = 24, ["keep"] = 10 });   // a daily copy of the library database
            await RefreshAsync();
            _ = CheckMissingRollsAsync();
            await StartCompanionIfOnAsync();
            if (_screenshot is null && Environment.GetEnvironmentVariable("LIGHTHOUSE_NO_UPDATE_CHECK") is null)
                _ = CheckForUpdatesAsync(silent: true);   // offers the update when there is one; says nothing otherwise
            if (_importDir is not null) await ImportAsync(_importDir);
            await Task.Delay(2500);       // the roll's own list is still loading; a key typed now would land on a photo that is replaced
            if (_cullKeys is not null && _photos.Count > 0)
                foreach (var c in _cullKeys)
                    if (Culling.ActionFor(c) is { } action) await CullAsync([_photos[0]], action);
            if (_filterRating > 0 || _filterRejected)
            {
                _syncingFilter = true;
                RatingBox.SelectedIndex = _filterRating;
                RejectedSwitch.IsOn = _filterRejected;
                _syncingFilter = false;
                OnFilterChanged(this, new RoutedEventArgs());
                await Task.Delay(1500);
            }
            if (_mapAt is not null && _photos.Count > 0 && _engine is not null)
            {
                await Task.Delay(1500);
                var c = _mapAt.Split(',');
                await _engine.CallAsync("set_location", new JsonObject { ["imgids"] = new JsonArray(_photos[0].ImgId), ["latitude"] = double.Parse(c[0], System.Globalization.CultureInfo.InvariantCulture), ["longitude"] = double.Parse(c[1], System.Globalization.CultureInfo.InvariantCulture) });
                PhotoGrid.SelectedItems.Add(_photos[0]);
                var map = new MapWindow(_engine, () => SelectedPhotos().Select(p => p.ImgId).ToList(), _ => { });
                if (_screenshot is not null) await map.CaptureAsync(Path.ChangeExtension(_screenshot, ".map.png"), 15000);
            }
            if (_printTest is not null && _photos.Count > 0 && _engine is not null)
            {
                await Task.Delay(1500);
                var r = await _engine.CallAsync("export_images", PrintOptions.Arguments(_photos[0].ImgId, _printTest));
                File.WriteAllText(_printTest + ".txt", r.IsError ? "error " + r.Text : $"ok {new FileInfo(_printTest).Length}");
            }
            if (_slideshow && _photos.Count > 0)
            {
                await Task.Delay(1500);
                StartSlideshow(false);       // for testing: the slideshow over the whole library
                await Task.Delay(12000);
            }
            if (_openFirst && _photos.Count > 0)
            {
                await Task.Delay(1500);       // let the thumbnail arrive
                OpenEditor(_photos[0]);
                if (_zoomFirst) _editor?.SetZoom(true);
                await Task.Delay(1500);
                foreach (var (k, v) in _sets) _editor?.MoveSlider(k, v);
                if (_zoomSteps != 0) { _editor?.ZoomForScreenshot(_zoomSteps); await Task.Delay(3500); }
                if (_cropFirst) { _editor?.SetCropping(true); await Task.Delay(2500); }
                if (_addLocal == "brush") _editor?.AddBrushForScreenshot();
                else if (_addLocal == "spot") _editor?.AddSpotForScreenshot();
                else if (_addLocal is not null) _editor?.AddLocalForScreenshot(_addLocal == "radial");
                if (_liftCurve) _editor?.LiftCurveForScreenshot();
                if (_presetName is not null && _editor is not null) await _editor.ApplyPresetByNameAsync(_presetName);
                if (_undoAfter && _editor is not null) { await Task.Delay(2500); await _editor.UndoNowAsync(); }
            }
        }
        catch (EngineException e)
        {
            await ShowErrorAsync(e.Message);
        }
        catch (Exception e) when (_screenshot is not null)
        {
            File.WriteAllText(Path.ChangeExtension(_screenshot, ".err.txt"), e.ToString());     // a screenshot run has nobody to tell
        }
        finally
        {
            BusyEnd();
        }
        if (_screenshot is not null) _ = TakeScreenshotAsync(_screenshot, _screenshotDelay);
    }

    // -- screenshot ------------------------------------------------------
    /// <summary>Draw the window's content into a PNG and quit: UI can be checked without a screen capture.</summary>
    private async Task TakeScreenshotAsync(string path, double delay)
    {
        await Task.Delay(TimeSpan.FromSeconds(delay));
        try
        {
            var target = new RenderTargetBitmap();
            await target.RenderAsync(Content);
            var pixels = await target.GetPixelsAsync();
            var file = await StorageFile.GetFileFromPathAsync(await EnsureFileAsync(path));
            using var stream = await file.OpenAsync(FileAccessMode.ReadWrite);
            var encoder = await BitmapEncoder.CreateAsync(BitmapEncoder.PngEncoderId, stream);
            encoder.SetPixelData(BitmapPixelFormat.Bgra8, BitmapAlphaMode.Premultiplied,
                (uint)target.PixelWidth, (uint)target.PixelHeight, 96, 96, pixels.ToArray());
            await encoder.FlushAsync();
        }
        catch (Exception e)
        {
            File.WriteAllText(path + ".error.txt", e.ToString());
        }
        Application.Current.Exit();
    }

    private static Task<string> EnsureFileAsync(string path)
    {
        File.WriteAllBytes(path, []);
        return Task.FromResult(path);
    }

    // -- library ---------------------------------------------------------
    /// <summary>Reload the film rolls and select "All photos".</summary>
    private bool _rebuildingNav;

    /// <summary>The sidebar, read again. <paramref name="keepPlace"/>: stay on the folder or filter being looked at.</summary>
    private async Task RefreshAsync(bool keepPlace = false)
    {
        var here = (Nav.SelectedItem as NavigationViewItem)?.Tag;
        var rolls = (await _engine!.CallAsync("list_film_rolls")).Json as JsonArray ?? new JsonArray();
        Nav.MenuItems.Clear();
        var total = rolls.Sum(r => r?["images"]?.GetValue<int>() ?? 0);
        Nav.MenuItems.Add(RollItem("All photos", null, total));
        foreach (var info in RollInfo.Parse(rolls.ToJsonString()))
        {
            var item = RollItem(info.Name, info.Id, info.Images);
            AttachRollMenu(item, info);
            Nav.MenuItems.Add(item);
        }
        await AddViewItemsAsync();   // the quick filters go above the keywords, which can be a long list
        var tags = ((await _engine.CallAsync("list_tags")).Json as JsonArray ?? []).Where(t => (t?["count"]?.GetValue<int>() ?? 0) > 0).ToList();
        if (tags.Count > 0)
        {
            Nav.MenuItems.Add(new NavigationViewItemHeader { Content = "Collections and keywords" });
            foreach (var t in tags)
            {
                var name = t!["name"]!.GetValue<string>();
                var item = new NavigationViewItem
                {
                    Content = name.Replace("|", " \u203A "), Tag = name, Icon = new SymbolIcon(Symbol.Tag),
                    InfoBadge = new InfoBadge { Value = t["count"]!.GetValue<int>() },
                };
                if (!name.StartsWith("Lighthouse|", StringComparison.Ordinal)) AttachTagMenu(item, name);
                Nav.MenuItems.Add(item);
            }
        }
        var same = keepPlace ? Nav.MenuItems.OfType<NavigationViewItem>().FirstOrDefault(i => Equals(i.Tag, here)) : null;
        if (same is null) { Nav.SelectedItem = Nav.MenuItems[0]; return; }
        _rebuildingNav = true;
        Nav.SelectedItem = same;
        _rebuildingNav = false;
        await LoadPhotosAsync();
    }

    /// <summary>Rename or delete a keyword or collection from its sidebar row.</summary>
    private void AttachTagMenu(NavigationViewItem item, string tag)
    {
        var menu = new MenuFlyout();
        var rename = new MenuFlyoutItem { Text = "Rename…" };
        rename.Click += async (_, _) =>
        {
            // a collection is renamed without the prefix that marks it as one
            var prefix = tag.StartsWith(CollectionPrefix, StringComparison.Ordinal) ? CollectionPrefix : "";
            var typed = (await AskTextAsync("Rename", "A name already in use joins the two together.", tag[prefix.Length..], "Rename"))?.Trim().Trim('|');
            if (!string.IsNullOrEmpty(typed) && prefix + typed != tag) await ChangeTagAsync(tag, prefix + typed);
        };
        var delete = new MenuFlyoutItem { Text = "Delete…" };
        delete.Click += async (_, _) =>
        {
            var ask = new ContentDialog
            {
                Title = $"Delete “{tag.Replace(CollectionPrefix, "").Replace("|", " \u203A ")}”?",
                Content = "It is taken off every photo, with anything filed under it. The photos stay.",
                PrimaryButtonText = "Delete", CloseButtonText = "Cancel", XamlRoot = Content.XamlRoot,
            };
            if (await ask.ShowInTurnAsync() == ContentDialogResult.Primary) await ChangeTagAsync(tag, null);
        };
        menu.Items.Add(rename);
        menu.Items.Add(delete);
        item.ContextFlyout = menu;
    }

    private async Task ChangeTagAsync(string tag, string? to)
    {
        if (_engine is null) return;
        var args = new JsonObject { ["name"] = tag };
        if (to is not null) args["to"] = to;
        try
        {
            var r = await _engine.CallAsync("change_tag", args);
            if (r.IsError) ShowToast(r.Text, InfoBarSeverity.Error);
            if (_tag == tag) _tag = null;
            await RefreshAsync();
        }
        catch (EngineException e) { ShowToast(e.Message, InfoBarSeverity.Error); }
    }

    private static NavigationViewItem RollItem(string name, int? roll, int count) => new()
    {
        Content = name,
        Tag = roll,
        Icon = new SymbolIcon(roll is null ? Symbol.Pictures : Symbol.Folder),
        InfoBadge = new InfoBadge { Value = count },
    };

    private async void OnRollSelected(NavigationView sender, NavigationViewSelectionChangedEventArgs args)
    {
        if (_rebuildingNav || args.SelectedItem is not NavigationViewItem item) return;
        _roll = item.Tag as int?;
        _view = item.Tag as string is { } t && t.StartsWith("view:") ? t[5..] : null;
        _tag = _view is null ? item.Tag as string : null;
        TitleText.Text = item.Content as string ?? "Library";
        await LoadPhotosAsync();
    }

    /// <summary>List the current roll with the current filter, in the chosen order.</summary>
    private DispatcherTimer? _externalTimer;

    /// <summary>A burst of outside edits is one refresh, and the selection survives it.</summary>
    private void ScheduleExternalReload()
    {
        _externalTimer?.Stop();
        _externalTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(400) };
        _externalTimer.Tick += async (_, _) =>
        {
            _externalTimer?.Stop();
            var ids = SelectedPhotos().Select(p => p.ImgId).ToHashSet();
            await RefreshAsync(keepPlace: true);
            foreach (var p in _photos.Where(p => ids.Contains(p.ImgId) && !PhotoGrid.SelectedItems.Contains(p))) PhotoGrid.SelectedItems.Add(p);
        };
        _externalTimer.Start();
    }

    // pictures already shown, so that going back to a photo or a folder does not wait for them again
    private const int SeenThumbs = 800, SeenPictureCount = 40;
    private readonly Dictionary<int, Microsoft.UI.Xaml.Media.ImageSource> _seenThumbs = new();
    private readonly LinkedList<(int Id, byte[] Data)> _seenPictures = new();     // the most recent last

    /// <summary>The picture the viewer last showed for this photo, or null.</summary>
    public byte[]? SeenPicture(int imgId) => _seenPictures.FirstOrDefault(p => p.Id == imgId).Data;

    private void KeepPicture(EditorView? editor)
    {
        if (editor?.LastPicture is not { } data) return;
        ForgetPicture(editor.Photo.ImgId);
        _seenPictures.AddLast((editor.Photo.ImgId, data));
        while (_seenPictures.Count > SeenPictureCount) _seenPictures.RemoveFirst();
    }

    private void ForgetPicture(int imgId)
    {
        if (_seenPictures.FirstOrDefault(p => p.Id == imgId) is { Data: not null } old) _seenPictures.Remove(old);
    }

    private readonly HashSet<int> _openStacks = [];

    private async void OnStackBadge(object sender, RoutedEventArgs e)
    {
        if ((sender as FrameworkElement)?.Tag is not PhotoItem { Stack: > 0 } photo) return;
        if (!_openStacks.Remove(photo.Stack)) _openStacks.Add(photo.Stack);
        await LoadPhotosAsync();
    }

    /// <summary>Stack the photos, take their stacks apart, or stack the bursts among them (or among all in view).</summary>
    private async Task StackAsync(string how, IReadOnlyList<PhotoItem> picked)
    {
        if (_engine is null) return;
        if (how == "stack" && picked.Count < 2) { ShowToast("Select two or more photos to stack", InfoBarSeverity.Informational); return; }
        var photos = how == "bursts" && picked.Count < 2 ? _photos.ToList() : picked;
        var args = new JsonObject { ["imgids"] = new JsonArray(photos.Select(p => (JsonNode)JsonValue.Create(p.ImgId)!).ToArray()) };
        if (how == "unstack") args["remove"] = true;
        if (how == "bursts") args["burst_seconds"] = 2;
        try
        {
            var r = await _engine.CallAsync("stack_images", args);
            if (r.IsError) { ShowToast(r.Text, InfoBarSeverity.Error); return; }
            if (how == "bursts")
            {
                var n = r.Json?["stacks"]?.GetValue<int>() ?? 0;
                ShowToast(n > 0 ? $"Made {n} stack{(n == 1 ? "" : "s")}" : "No shots within 2 seconds of each other", InfoBarSeverity.Informational);
            }
            await LoadPhotosAsync();
        }
        catch (EngineException e) { ShowToast(e.Message, InfoBarSeverity.Error); }
    }

    private int _measuring;

    /// <summary>Add "sharpness" to each image, a few at a time so the engine stays free for thumbnails in between.</summary>
    private async Task MeasureSharpnessAsync(List<JsonNode> images)
    {
        var mine = ++_measuring;
        var byId = images.ToDictionary(i => i["imgid"]!.GetValue<int>());
        var ids = byId.Keys.ToList();
        for (var start = 0; start < ids.Count && mine == _measuring; start += 8)
        {
            if (ids.Count > 40 && start % 40 == 0) ShowToast($"Measuring sharpness: {start} of {ids.Count}", InfoBarSeverity.Informational);
            var r = await _engine!.CallAsync("score_sharpness",
                new() { ["imgids"] = new JsonArray(ids.Skip(start).Take(8).Select(i => (JsonNode)JsonValue.Create(i)!).ToArray()) });
            if (r.IsError || r.Json is not JsonArray rows) return;
            foreach (var row in rows) byId[row!["imgid"]!.GetValue<int>()]["sharpness"] = row["sharpness"]!.GetValue<double>();
        }
    }

    private async Task LoadPhotosAsync()
    {
        if (_engine is null) return;
        // an empty-looking library is not an empty one until the engine has answered
        var waiting = _photos.Count == 0;
        if (waiting) { EmptyState.Visibility = Visibility.Collapsed; BusyBegin(); }
        try
        {
            var view = ViewFilter();
            var result = await _engine.CallAsync("list_images", view.Query(_roll, _tag));
            // a big library is a big JSON document: parse and sort it off the UI thread, build the cells here
            var all = ((result.Json as JsonArray) ?? new JsonArray()).Where(i => i is not null).Select(i => i!).ToList();
            OfferFacet(CameraBox, "camera", view.Camera, all);
            OfferFacet(LensBox, "lens", view.Lens, all);
            OfferFacet(MonthBox, "month", view.Month, all);
            if (view.Sort == "sharp") await MeasureSharpnessAsync(all);
            var ordered = await Task.Run(() => view.Order(all).ToList());
            var total = ordered.Count;
            var counts = new Dictionary<int, int>();
            if (!_filter.Active) (ordered, counts) = Stacks.Collapse(ordered, _openStacks);   // a filter is after particular photos
            if (_seenThumbs.Count > SeenThumbs) _seenThumbs.Clear();
            foreach (var p in _photos) if (p.Thumbnail is { } t) _seenThumbs[p.ImgId] = t;
            // a photo already listed keeps its item, so an unchanged library costs nothing to read again
            var have = _photos.ToDictionary(p => p.ImgId);
            var items = ordered.Select((im, place) =>
            {
                var item = new PhotoItem(im);
                if (have.TryGetValue(item.ImgId, out var old) && old.Path == item.Path) { old.Refresh(item); item = old; }
                else if (_seenThumbs.TryGetValue(item.ImgId, out var seen)) item.Reuse(seen);
                item.Place = place;
                item.StackCount = counts.GetValueOrDefault(item.ImgId);
                return item;
            }).ToList();
            _photos.ReplaceAll((_editor is null ? items : ByDateTaken(items)).ToList());      // the grid is the filmstrip while editing
            if (_tabletWants is { } wanted) { _tabletWants = null; OpenForTablet(wanted); }
            foreach (var p in _photos)          // the tiles on screen stay, so ask about their pictures here
                if (PhotoGrid.ContainerFromItem(p) is not null) _ = p.LoadThumbnailAsync(_engine);
            CountText.Text = $"{total} photo{(total == 1 ? "" : "s")}" + (_filter.Active ? " (filtered)" : "");
            var narrowed = _filter.Active || _view is not null || _tag is not null;
            EmptyTitle.Text = narrowed ? "No photos match" : "No photos yet";
            EmptyText.Text = narrowed ? "Change or clear the filter." : "Import a folder of photos, or drop them here.";
            EmptyImport.Visibility = narrowed ? Visibility.Collapsed : Visibility.Visible;
            EmptyState.Visibility = _photos.Count == 0 ? Visibility.Visible : Visibility.Collapsed;
            PhotoGrid.Visibility = _photos.Count == 0 ? Visibility.Collapsed : Visibility.Visible;
            // the arrow keys belong to the photos from the start, and the menu button is not left with a focus frame
            if (!_focusedOnce && _editor is null && _photos.Count > 0)
            {
                _focusedOnce = true;
                DispatcherQueue.TryEnqueue(Microsoft.UI.Dispatching.DispatcherQueuePriority.Low, () => PhotoGrid.Focus(FocusState.Programmatic));
            }
            FilterButton.Label = _filter.Active ? "Filter •" : "Filter";
            _ = QueueLibraryThumbsAsync();
        }
        catch (EngineException e)
        {
            await ShowErrorAsync(e.Message);
        }
        finally
        {
            if (waiting) BusyEnd();
        }
    }

    /// <summary>Thumbnails load as items scroll into view, not all at once.</summary>
    private void OnContainerChanging(ListViewBase sender, ContainerContentChangingEventArgs args)
    {
        if (args.InRecycleQueue || _engine is null || args.Item is not PhotoItem photo) return;
        _ = photo.LoadThumbnailAsync(_engine);
        SizeTile(args.ItemContainer);
    }

    // -- filter ----------------------------------------------------------
    private void BuildFilterControls()
    {
        _syncingFilter = true;
        RatingBox.ItemsSource = new[] { "Any" }.Concat(Enumerable.Range(1, 5).Select(n => $"{n} star{(n == 1 ? "" : "s")} or more")).ToList();
        RatingBox.SelectedIndex = 0;
        ColorBox.ItemsSource = new[] { "Any" }.Concat(LibraryFilter.Colors.Select(c => char.ToUpper(c[0]) + c[1..])).ToList();
        ColorBox.SelectedIndex = 0;
        SortBox.ItemsSource = LibraryFilter.Sorts.Select(s => s.Title).ToList();
        SortBox.SelectedIndex = 0;
        _syncingFilter = false;
        ShowSavedFilters(null);
    }

    // -- saved filters: a filter kept by name ------------------------------
    private static JsonArray SavedFilters() => JsonNode.Parse(Prefs.GetString("savedFilters", "[]")) as JsonArray ?? [];

    private void ShowSavedFilters(string? chosen)
    {
        var names = SavedFilters().Select(f => f!["name"]!.GetValue<string>()).ToList();
        var was = _syncingFilter;
        _syncingFilter = true;
        SavedBox.ItemsSource = names;
        SavedBox.SelectedIndex = chosen is null ? -1 : names.IndexOf(chosen);
        _syncingFilter = was;
        SavedBox.Visibility = names.Count > 0 ? Visibility.Visible : Visibility.Collapsed;
        ForgetButton.Visibility = SavedBox.SelectedIndex >= 0 ? Visibility.Visible : Visibility.Collapsed;
    }

    private void KeepSavedFilters(IEnumerable<JsonNode> all) =>
        Prefs.Set("savedFilters", new JsonArray(all.OrderBy(f => f["name"]!.GetValue<string>(), StringComparer.OrdinalIgnoreCase)
                                                   .Select(f => f.DeepClone()).ToArray()).ToJsonString());

    private async void OnSaveFilter(object sender, RoutedEventArgs e)
    {
        var kept = _filter.Snapshot();
        FilterButton.Flyout.Hide();
        if (kept.Count == 0) { await ShowErrorAsync("Set a filter first, then save it."); return; }
        var name = await AskTextAsync("Save this filter", "Using an existing name replaces it.", "", "Save");
        if (string.IsNullOrWhiteSpace(name)) return;
        KeepSavedFilters(SavedFilters().Select(f => f!).Where(f => f["name"]!.GetValue<string>() != name)
                                       .Append(new JsonObject { ["name"] = name, ["filter"] = kept }));
        ShowSavedFilters(name);
    }

    private void OnForgetFilter(object sender, RoutedEventArgs e)
    {
        if (SavedBox.SelectedItem is not string name) return;
        KeepSavedFilters(SavedFilters().Select(f => f!).Where(f => f["name"]!.GetValue<string>() != name));
        ShowSavedFilters(null);
    }

    private async void OnSavedFilterChosen(object sender, SelectionChangedEventArgs e)
    {
        if (_syncingFilter || SavedBox.SelectedItem is not string name) return;
        if (SavedFilters().FirstOrDefault(f => f!["name"]!.GetValue<string>() == name)?["filter"] is not JsonObject f) return;
        string? Text(string key) => f[key]?.GetValue<string>();
        _syncingFilter = true;
        RatingBox.SelectedIndex = f["rating"]?.GetValue<int>() ?? 0;
        ColorBox.SelectedIndex = Text("color") is { } c ? Array.IndexOf(LibraryFilter.Colors, c) + 1 : 0;
        RejectedSwitch.IsOn = f["rejected"]?.GetValue<bool>() ?? false;
        UnratedSwitch.IsOn = false;
        SortBox.SelectedIndex = Math.Max(0, Array.FindIndex(LibraryFilter.Sorts, s => s.Id == (Text("sort") ?? "import")));
        SearchBox.Text = Text("text") ?? "";
        _syncingFilter = false;
        _filter = new LibraryFilter(Math.Max(0, RatingBox.SelectedIndex), Text("color"), RejectedSwitch.IsOn,
            Text("sort") ?? "import", false, SearchBox.Text, !DescendingSwitch.IsOn, Camera: Text("camera"), Lens: Text("lens"), Month: Text("month"));
        ForgetButton.Visibility = Visibility.Visible;
        await LoadPhotosAsync();          // the camera, lens and month menus are set from the filter as the list is read
    }

    /// <summary>Put the cameras, lenses or months of the photos at hand in a filter menu; shown once there is a choice.</summary>
    private void OfferFacet(ComboBox box, string field, string? want, List<JsonNode> images)
    {
        var found = LibraryFilter.Choices(images, field);
        if (want is not null && found.All(c => c.Value != want)) found.Add((want, 0));      // still in force: keep it clearable
        var titles = new[] { "Any" }.Concat(found.Select(c => $"{c.Value} ({c.Count})")).ToList();
        box.Visibility = found.Count > 1 || want is not null ? Visibility.Visible : Visibility.Collapsed;
        if (box.ItemsSource is List<string> now && now.SequenceEqual(titles))
        {
            var at = want is null ? 0 : found.FindIndex(c => c.Value == want) + 1;
            if (box.SelectedIndex == at) return;
            _syncingFilter = true;          // a saved filter set it: the menu follows
            box.SelectedIndex = at;
            _syncingFilter = false;
            return;
        }
        _syncingFilter = true;
        box.Tag = found.Select(c => c.Value).ToList();
        box.ItemsSource = titles;
        box.SelectedIndex = want is null ? 0 : found.FindIndex(c => c.Value == want) + 1;
        _syncingFilter = false;
    }

    private static string? Chosen(ComboBox box) =>
        box.SelectedIndex > 0 && box.Tag is List<string> values && box.SelectedIndex <= values.Count ? values[box.SelectedIndex - 1] : null;

    private async void OnFilterChanged(object sender, object e)
    {
        if (_syncingFilter) return;
        _filter = new LibraryFilter(
            Math.Max(0, RatingBox.SelectedIndex),
            ColorBox.SelectedIndex > 0 ? LibraryFilter.Colors[ColorBox.SelectedIndex - 1] : null,
            RejectedSwitch.IsOn,
            LibraryFilter.Sorts[Math.Max(0, SortBox.SelectedIndex)].Id,
            UnratedSwitch.IsOn, SearchBox.Text, !DescendingSwitch.IsOn,
            Camera: Chosen(CameraBox), Lens: Chosen(LensBox), Month: Chosen(MonthBox));
        await LoadPhotosAsync();
    }

    private void OnClearFilters(object sender, RoutedEventArgs e)
    {
        _syncingFilter = true;
        RatingBox.SelectedIndex = 0; ColorBox.SelectedIndex = 0; RejectedSwitch.IsOn = false; UnratedSwitch.IsOn = false; SortBox.SelectedIndex = 0; SearchBox.Text = ""; DescendingSwitch.IsOn = false;
        foreach (var box in new[] { CameraBox, LensBox, MonthBox }) if (box.Items.Count > 0) box.SelectedIndex = 0;
        _syncingFilter = false;
        OnFilterChanged(this, e);
    }

    // -- culling ---------------------------------------------------------
    private List<PhotoItem> SelectedPhotos() => PhotoGrid.SelectedItems.OfType<PhotoItem>().ToList();

    private JsonArray? _clipboard;
    private List<PhotoItem> _syncGroup = [];

    /// <summary>Auto sync: edits to any photo of the selection at this moment follow onto the others.</summary>
    private void OnAutoSync(object sender, RoutedEventArgs e)
    {
        if (!AutoSyncItem.IsChecked) { _syncGroup = []; ShowToast("Auto sync is off.", InfoBarSeverity.Informational); return; }
        var picked = SelectedPhotos();
        if (picked.Count < 2)
        {
            AutoSyncItem.IsChecked = false;
            ShowToast("Select two or more photos to sync.", InfoBarSeverity.Informational);
            return;
        }
        _syncGroup = picked;
        ShowToast($"Auto sync: edits to any of these {picked.Count} photos are applied to the others.", InfoBarSeverity.Success);
    }

    private int? _lastOpenedIndex;

    /// <summary>The photos around this one to make ready, in the direction the user is going: three ahead and one behind.</summary>
    public IReadOnlyList<int> NeighbourIds(PhotoItem photo)
    {
        var i = _photos.IndexOf(photo);
        if (i < 0) return [];
        var forward = _lastOpenedIndex is not { } was || i >= was;
        _lastOpenedIndex = i;
        var order = new List<int>();
        for (var d = 1; d <= 3; d++)
        {
            foreach (var j in d == 1 ? new[] { i + (forward ? d : -d), i + (forward ? -d : d) } : [i + (forward ? d : -d)])
                if (j >= 0 && j < _photos.Count) order.Add(_photos[j].ImgId);
        }
        return order;
    }

    public IReadOnlyList<int> SyncTargetsFor(PhotoItem photo) =>
        _syncGroup.Any(p => p.ImgId == photo.ImgId) ? _syncGroup.Where(p => p.ImgId != photo.ImgId).Select(p => p.ImgId).ToList() : [];

    public void PhotoSynced(int imgId)
    {
        if (_photos.FirstOrDefault(p => p.ImgId == imgId) is { } p) PhotoEdited(p);
    }

    private async void OnSurvey(object sender, RoutedEventArgs e) => await SurveyAsync();

    private async Task SurveyAsync()
    {
        if (_engine is null) return;
        if (SelectedPhotos() is not { Count: > 1 } picked) { ShowToast("Select two or more photos to survey.", InfoBarSeverity.Informational); return; }
        await new SurveyDialog(this, _engine, picked).ShowAsync(Content.XamlRoot);
    }

    private void OnMap(object sender, RoutedEventArgs e) => ShowMap();

    private void ShowMap()
    {
        if (_engine is null) return;
        _ = new MapWindow(_engine, () => SelectedPhotos().Select(p => p.ImgId).ToList(), ids =>
        {
            PhotoGrid.SelectedItems.Clear();
            foreach (var p in _photos.Where(p => ids.Contains(p.ImgId))) PhotoGrid.SelectedItems.Add(p);
        });
    }

    private void OnSlideshow(object sender, RoutedEventArgs e) => StartSlideshow(false);
    private void OnSlideshowShuffle(object sender, RoutedEventArgs e) => StartSlideshow(true);

    /// <summary>A full-screen slideshow of the selected photos, or of everything in view when fewer than two are selected.</summary>
    private void StartSlideshow(bool shuffle)
    {
        if (_engine is null) return;
        var photos = SelectedPhotos() is { Count: > 1 } picked ? picked : _photos.ToList();
        if (photos.Count == 0) { ShowToast("No photos to show.", InfoBarSeverity.Informational); return; }
        _ = new SlideshowWindow(_engine, photos, shuffle);
    }

    private async void OnCopySettings(object sender, RoutedEventArgs e) => await CopySettingsAsync();
    private async void OnPasteSettings(object sender, RoutedEventArgs e) => await PasteSettingsAsync();
    private async void OnResetEdits(object sender, RoutedEventArgs e) => await ResetEditsAsync();

    private async Task CopySettingsAsync()
    {
        if (_engine is null) return;
        if (SelectedPhotos() is not [var photo]) { ShowToast("Select the one photo to copy from.", InfoBarSeverity.Informational); return; }
        try
        {
            var res = await _engine.CallAsync("get_history", new JsonObject { ["imgid"] = photo.ImgId });
            _clipboard = Settings.StackFromHistory(res.Json);
            ShowToast(Settings.Describe(_clipboard.Count, photo.Name), InfoBarSeverity.Success);
        }
        catch (EngineException e) { ShowToast("Could not read the edits: " + e.Message, InfoBarSeverity.Error); }
    }

    private void BuildPasteOnlyMenu()
    {
        foreach (var sec in DevelopTable.Sections)
        {
            var item = new MenuFlyoutItem { Text = sec.Title };
            item.Click += async (_, _) => await PasteSettingsAsync(Settings.SectionOps(sec));
            PasteOnlyMenu.Items.Add(item);
        }
    }

    private async Task PasteSettingsAsync(ISet<string>? only = null)
    {
        BusyBegin();
        try { await PasteSettingsAsyncCore(only); }
        finally { BusyEnd(); }
    }

    private async Task PasteSettingsAsyncCore(ISet<string>? only)
    {
        if (_engine is null) return;
        if (_clipboard is not { Count: > 0 }) { ShowToast("Copy settings from a photo first.", InfoBarSeverity.Informational); return; }
        var stackToPaste = only is null ? _clipboard : Settings.Only(_clipboard, only);
        if (stackToPaste.Count == 0) { ShowToast("The copied settings have nothing in that group.", InfoBarSeverity.Informational); return; }
        var photos = SelectedPhotos();
        if (photos.Count == 0) { ShowToast("Select photos to paste onto.", InfoBarSeverity.Informational); return; }
        try
        {
            // a change still waiting in the editor is saved first, or it would be saved over what is pasted
            if (_editor is not null) await _editor.SaveNowAsync();
            var kept = await KeepEditsAsync(photos);
            foreach (var p in photos)
            {
                var r = await _engine.CallAsync("render", new JsonObject
                {
                    ["input"] = new JsonObject { ["imgid"] = p.ImgId }, ["width"] = 64, ["height"] = 64,
                    ["stack"] = stackToPaste.DeepClone(),
                });
                if (r.IsError) throw new EngineException(r.Text);
            }
            AfterEdit(photos);
            ToastUndo($"Pasted settings onto {photos.Count} photo{(photos.Count == 1 ? "" : "s")}.", kept);
        }
        catch (EngineException e) { ShowToast("Could not paste: " + e.Message, InfoBarSeverity.Error); }
    }

    /// <summary>Pick a backup, then replace the library with it and exit; the app is opened again afterwards.</summary>
    private async void OnRestoreLibrary(object sender, RoutedEventArgs e)
    {
        BusyBegin();
        try { await RestoreLibraryCore(sender, e); }
        finally { BusyEnd(); }
    }

    private async Task RestoreLibraryCore(object sender, RoutedEventArgs e)
    {
        if (_engine is null) return;
        try
        {
            var info = (await _engine.CallAsync("list_library_backups")).Json;
            var library = info?["library"]?.GetValue<string>() ?? "";
            if ((info?["backups"] as JsonArray)?.FirstOrDefault()?["path"]?.GetValue<string>() is not { } newest)
            {
                ShowToast("There are no backups yet; one is made each day Lighthouse starts.", InfoBarSeverity.Informational);
                return;
            }
            var picker = new FileOpenPicker { SuggestedStartLocation = PickerLocationId.DocumentsLibrary };
            picker.FileTypeFilter.Add(".db");
            InitializeWithWindow.Initialize(picker, WindowNative.GetWindowHandle(this));
            if ((await picker.PickSingleFileAsync())?.Path is not { } backup) return;
            var count = LibraryRestore.Check(backup);
            var ask = new ContentDialog
            {
                Title = "Restore this backup?", PrimaryButtonText = "Restore and exit", CloseButtonText = "Cancel", XamlRoot = Content.XamlRoot,
                Content = new TextBlock
                {
                    TextWrapping = TextWrapping.Wrap,
                    Text = $"The library will go back to how it was in this backup ({count} photos). Photos imported and edits made since then disappear from the catalog; the files themselves are not touched. The current library is kept beside the backups, and Lighthouse exits so you can open it again.",
                },
            };
            if (await ask.ShowInTurnAsync() != ContentDialogResult.Primary) return;
            await _engine.DisposeAsync();
            var kept = LibraryRestore.Restore(library, backup);
            await new ContentDialog
            {
                Title = "Library restored", CloseButtonText = "Close", XamlRoot = Content.XamlRoot,
                Content = new TextBlock { TextWrapping = TextWrapping.Wrap, Text = $"The library you had is kept as {kept}. Open Lighthouse again to use the restored one." },
            }.ShowInTurnAsync();
            Application.Current.Exit();
        }
        catch (Exception ex) when (ex is LibraryRestore.RestoreException or IOException or EngineException)
        {
            await ShowErrorAsync(ex.Message);
        }
    }

    private async void OnCheckLibrary(object sender, RoutedEventArgs e)
    {
        BusyBegin();
        try { await CheckLibraryCore(sender, e); }
        finally { BusyEnd(); }
    }

    private async Task CheckLibraryCore(object sender, RoutedEventArgs e)
    {
        if (_engine is null) return;
        try
        {
            var report = (await _engine.CallAsync("check_library")).Json;
            var missing = report?["missing"] as JsonArray ?? [];
            var database = report?["database"]?.GetValue<string>() ?? "unknown";
            if (database != "ok") { ShowToast("The library database reports a problem: " + database, InfoBarSeverity.Error); return; }
            if (missing.Count == 0)
            {
                ShowToast($"The library is healthy: {report?["images"]?.GetValue<int>() ?? 0} photos, none missing.", InfoBarSeverity.Success);
                return;
            }
            var roll = missing[0]!["film_roll"]!.GetValue<int>();
            var count = missing.Count(m => m!["film_roll"]!.GetValue<int>() == roll);
            var folder = System.IO.Path.GetDirectoryName(missing[0]!["path"]!.GetValue<string>());
            var dialog = new ContentDialog
            {
                Title = $"{missing.Count} photo{(missing.Count == 1 ? "" : "s")} missing",
                Content = $"{count} of them were in {folder}, which has moved or been deleted. If the folder moved, point Lighthouse at its new place.",
                PrimaryButtonText = "Find the folder…", CloseButtonText = "Close",
                DefaultButton = ContentDialogButton.Primary, XamlRoot = Content.XamlRoot,
            };
            if (await dialog.ShowInTurnAsync() != ContentDialogResult.Primary) return;
            var picker = new FolderPicker { SuggestedStartLocation = PickerLocationId.PicturesLibrary };
            picker.FileTypeFilter.Add("*");
            InitializeWithWindow.Initialize(picker, WindowNative.GetWindowHandle(this));
            if (await picker.PickSingleFolderAsync() is not { } moved) return;
            var res = await _engine.CallAsync("relink_film_roll", new JsonObject { ["film_roll"] = roll, ["folder"] = moved.Path });
            if (res.IsError) ShowToast(res.Text, InfoBarSeverity.Error);
            else { ShowToast("Relinked.", InfoBarSeverity.Success); await LoadPhotosAsync(); }
        }
        catch (EngineException ex) { ShowToast("Could not check the library: " + ex.Message, InfoBarSeverity.Error); }
    }

    private async Task ResetEditsAsync()
    {
        BusyBegin();
        try { await ResetEditsAsyncCore(); }
        finally { BusyEnd(); }
    }

    private async Task ResetEditsAsyncCore()
    {
        if (_engine is null) return;
        var photos = SelectedPhotos();
        if (photos.Count == 0) { ShowToast("Select photos first.", InfoBarSeverity.Informational); return; }
        try
        {
            if (_editor is not null) await _editor.SaveNowAsync();
            var kept = await KeepEditsAsync(photos);
            foreach (var p in photos)
                await _engine.CallAsync("reset_history", new JsonObject { ["imgid"] = p.ImgId });
            AfterEdit(photos);
            ToastUndo($"Reset the edits of {photos.Count} photo{(photos.Count == 1 ? "" : "s")}.", kept);
        }
        catch (EngineException e) { ShowToast("Could not reset: " + e.Message, InfoBarSeverity.Error); }
    }

    /// <summary>The library's keys work wherever the focus went: a click beside the photos or on the toolbar takes it from the grid.</summary>
    private void OnLibraryKey(object sender, KeyRoutedEventArgs e)
    {
        if (e.Handled || _editor is not null || Welcome.Visibility == Visibility.Visible || e.Key == VirtualKey.Enter) return;
        var focus = FocusManager.GetFocusedElement(Content.XamlRoot) as DependencyObject;
        if (focus is TextBox or NumberBox or ComboBox) return;
        for (var o = focus; o is not null; o = Microsoft.UI.Xaml.Media.VisualTreeHelper.GetParent(o))
            if (o == PhotoGrid) return;               // it has had its turn
        OnGridKey(sender, e);
    }

    private async void OnGridKey(object sender, KeyRoutedEventArgs e)
    {
        if (_editor is not null) return;
        var ctrl = Microsoft.UI.Input.InputKeyboardSource.GetKeyStateForCurrentThread(VirtualKey.Control).HasFlag(Windows.UI.Core.CoreVirtualKeyStates.Down);
        var shift = Microsoft.UI.Input.InputKeyboardSource.GetKeyStateForCurrentThread(VirtualKey.Shift).HasFlag(Windows.UI.Core.CoreVirtualKeyStates.Down);
        if (ctrl && shift && e.Key == VirtualKey.A)
        {
            e.Handled = true;
            PhotoGrid.SelectedItems.Clear();
            return;
        }
        if (!ctrl && e.Key == VirtualKey.Delete)
        {
            e.Handled = true;
            await RemoveSelectedAsync();
            return;
        }
        if (ctrl && !shift && e.Key == VirtualKey.A)
        {
            e.Handled = true;
            PhotoGrid.SelectAll();
            return;
        }
        if (ctrl && shift && e.Key == VirtualKey.I)
        {
            e.Handled = true;
            OnImport(this, new RoutedEventArgs());
            return;
        }
        if (ctrl && !shift && e.Key == VirtualKey.I)
        {
            e.Handled = true;
            InvertSelection();
            return;
        }
        if (ctrl && !shift && e.Key == VirtualKey.Z)
        {
            e.Handled = true;
            await UndoCullAsync();
            return;
        }
        if (ctrl && !shift && e.Key == VirtualKey.K)
        {
            e.Handled = true;
            await EditInfoAsync();
            return;
        }
        if (ctrl && !shift && e.Key == (VirtualKey)222)   // the apostrophe key
        {
            e.Handled = true;
            await MakeVirtualCopyAsync();
            return;
        }
        if (!ctrl && !shift && e.Key == VirtualKey.B)
        {
            e.Handled = true;
            await CollectAsync(QuickCollection);
            return;
        }
        if (!ctrl && !shift && e.Key == VirtualKey.N)
        {
            e.Handled = true;
            await SurveyAsync();
            return;
        }
        if (ctrl && !shift && e.Key is (VirtualKey)219 or (VirtualKey)221)
        {
            e.Handled = true;
            await TransformAsync(e.Key == (VirtualKey)219 ? "rotate_left" : "rotate_right");
            return;
        }
        if (ctrl && !shift && e.Key == VirtualKey.E)
        {
            e.Handled = true;
            if (SelectedPhotos() is { Count: > 0 } chosen) await ExportAsync(chosen);
            else ShowToast("Select the photos to export first.", InfoBarSeverity.Informational);
            return;
        }
        if (ctrl && shift && e.Key is VirtualKey.S or VirtualKey.E)
        {
            e.Handled = true;
            if (e.Key == VirtualKey.S) await SyncSettingsAsync(); else await ExportAgainAsync();
            return;
        }
        if (ctrl && !shift && e.Key == VirtualKey.V && Microsoft.UI.Input.InputKeyboardSource.GetKeyStateForCurrentThread(VirtualKey.Menu).HasFlag(Windows.UI.Core.CoreVirtualKeyStates.Down))
        {
            e.Handled = true;
            await ApplyPreviousAsync();
            return;
        }
        if (!ctrl && !shift && e.Key == VirtualKey.L)
        {
            e.Handled = true;
            LightsOut();
            return;
        }
        if (ctrl && shift && e.Key is VirtualKey.C or VirtualKey.V)
        {
            e.Handled = true;
            if (e.Key == VirtualKey.C) await CopySettingsAsync(); else await PasteSettingsAsync();
            return;
        }
        var c = e.Key switch
        {
            >= VirtualKey.Number0 and <= VirtualKey.Number9 => (char)('0' + (e.Key - VirtualKey.Number0)),
            >= VirtualKey.NumberPad0 and <= VirtualKey.NumberPad9 => (char)('0' + (e.Key - VirtualKey.NumberPad0)),
            VirtualKey.X => 'x',
            VirtualKey.P => 'p',
            _ => '\0',
        };
        if (c != '\0' && Culling.ActionFor(c) is { } action && SelectedPhotos() is { Count: > 0 } picked)
        {
            e.Handled = true;
            await CullAsync(picked, action);
            AdvanceAfter(picked);
        }
        else if (e.Key == VirtualKey.Enter && SelectedPhotos() is [var one, ..])
        {
            e.Handled = true;
            OpenEditor(one);
        }
    }

    /// <summary>A middle click flags the photo under the pointer (or takes the flag off), in the grid and the filmstrip.</summary>
    private void OnGridMiddlePress(object sender, PointerRoutedEventArgs e)
    {
        if (!e.GetCurrentPoint(PhotoGrid).Properties.IsMiddleButtonPressed) return;
        for (var o = e.OriginalSource as DependencyObject; o is not null && o != PhotoGrid; o = Microsoft.UI.Xaml.Media.VisualTreeHelper.GetParent(o))
        {
            if (((o as GridViewItem)?.Content ?? (o as FrameworkElement)?.DataContext) is not PhotoItem photo) continue;
            e.Handled = true;
            _ = CullAsync([photo], new CullAction.Flag());
            return;
        }
    }

    /// <summary>Do what a rating key says to these photos: show it at once, then tell the engine.</summary>
    public async Task CullAsync(IReadOnlyList<PhotoItem> photos, CullAction action)
    {
        if (_engine is null || photos.Count == 0) return;
        var (calls, after) = Culling.Plan(photos.Select(p => p.State).ToList(), action);
        var before = photos.ToDictionary(p => p.ImgId, p => p.State);
        _cullUndo.Add(photos.ToDictionary(p => p, p => p.State));
        if (_cullUndo.Count > 50) _cullUndo.RemoveAt(0);
        foreach (var p in photos) p.Apply(after[p.ImgId]);
        // the list may hold another object for the same photo (the editor keeps its own across a reload)
        foreach (var q in _photos)
            if (after.TryGetValue(q.ImgId, out var state) && !photos.Contains(q)) q.Apply(state);
        if (_filter.Unrated && action is CullAction.Rating or CullAction.Reject)
            CullAdvance(photos.Where(p => after[p.ImgId].Rating != 0 || after[p.ImgId].Rejected).ToList());
        try
        {
            foreach (var call in calls)
                if ((await _engine.CallAsync(call.Tool, call.Arguments)).IsError) throw new EngineException("the engine refused");
        }
        catch (EngineException e)
        {
            foreach (var p in photos) p.Apply(before[p.ImgId]);     // not saved: show what is really there
            ShowToast("Could not change the rating: " + e.Message, InfoBarSeverity.Error);
        }
        RefreshViewCounts();
    }

    /// <summary>The steps of Ctrl+Z in the grid: a Dictionary of PhotoItem to the PhotoState it had, or a KeptEdits.</summary>
    private readonly List<object> _cullUndo = [];

    /// <summary>What several photos' edits were before a change to all of them.</summary>
    private sealed record KeptEdits(IReadOnlyList<PhotoItem> Photos, JsonArray Edits)
    {
        /// <summary>What the change left, so that taking it back does not also take back what was done afterwards.</summary>
        public Task<Dictionary<int, string>>? Marks { get; set; }
    }

    private async Task<Dictionary<int, string>> HistoryMarksAsync(IReadOnlyList<PhotoItem> photos)
    {
        var r = await _engine!.CallAsync("history_marks",
            new JsonObject { ["imgids"] = new JsonArray(photos.Select(p => (JsonNode)p.ImgId).ToArray()) });
        return !r.IsError && r.Json is JsonArray marks
            ? marks.ToDictionary(m => m!["imgid"]!.GetValue<int>(), m => m!["mark"]!.GetValue<string>())
            : [];
    }

    /// <summary>Ask the engine to remember the edits of photos about to be changed. For ToastUndo, once they are.</summary>
    private async Task<KeptEdits?> KeepEditsAsync(IReadOnlyList<PhotoItem> photos)
    {
        var r = await _engine!.CallAsync("keep_history",
            new JsonObject { ["imgids"] = new JsonArray(photos.Select(p => (JsonNode)p.ImgId).ToArray()) });
        return !r.IsError && r.Json is JsonArray edits ? new KeptEdits(photos.ToList(), edits) : null;
    }

    /// <summary>Say what was done to several photos at once, with a button that takes it back; Ctrl+Z in the grid does too.</summary>
    private void ToastUndo(string message, KeptEdits? kept)
    {
        ShowToast(message, InfoBarSeverity.Success);
        if (kept is null) return;
        kept.Marks = HistoryMarksAsync(kept.Photos);
        _cullUndo.Add(kept);
        if (_cullUndo.Count > 50) _cullUndo.RemoveAt(0);
        var undo = new Button { Content = "Undo" };
        undo.Click += async (_, _) => { Toast.IsOpen = false; await PutBackAsync(kept); };
        Toast.ActionButton = undo;
        KeepToastLonger();
    }

    /// <summary>For a message with a button: time to read it and reach for it.</summary>
    private void KeepToastLonger()
    {
        _toastTimer!.Stop();
        _toastTimer.Interval = TimeSpan.FromSeconds(10);
        _toastTimer.Start();
    }

    /// <summary>Give the photos the edits they had before.</summary>
    private async Task PutBackAsync(KeptEdits kept)
    {
        if (_engine is null || !_cullUndo.Remove(kept)) return;         // Ctrl+Z was quicker
        if (_editor is not null) await _editor.SaveNowAsync();
        BusyBegin();
        var photos = kept.Photos;
        try
        {
            var then = kept.Marks is null ? [] : await kept.Marks;
            var now = await HistoryMarksAsync(kept.Photos);
            var since = now.Where(m => then.TryGetValue(m.Key, out var was) && was != m.Value).Select(m => m.Key).ToHashSet();
            photos = kept.Photos.Where(p => !since.Contains(p.ImgId)).ToList();
            var left = since.Count == 0 ? "" : $"{since.Count} edited since {(since.Count == 1 ? "was left as it is" : "were left as they are")}";
            foreach (var edits in kept.Edits.Where(e => !since.Contains(e!["imgid"]!.GetValue<int>())))
                if ((await _engine.CallAsync("reset_history", (JsonObject)edits!.DeepClone())) is { IsError: true } r) throw new EngineException(r.Text);
            ShowToast(photos.Count == 0 ? $"Nothing undone: {left}."
                : $"Undid the change to {photos.Count} photo{(photos.Count == 1 ? "" : "s")}{(left == "" ? "" : "; " + left)}.", InfoBarSeverity.Success);
        }
        catch (EngineException e) { ShowToast("Could not undo: " + e.Message, InfoBarSeverity.Error); }
        finally { BusyEnd(); }
        // the list may hold other objects for the same photos since a reload
        var shown = _photos.GroupBy(p => p.ImgId).ToDictionary(g => g.Key, g => g.First());
        AfterEdit(photos.Select(p => shown.GetValueOrDefault(p.ImgId, p)).ToList());
    }

    /// <summary>Ctrl+Z in the grid: put back the stars, flag, reject and labels the last change replaced.</summary>
    private async Task UndoCullAsync()
    {
        if (_engine is null) return;
        if (_cullUndo.Count == 0) { ShowToast("Nothing to undo.", InfoBarSeverity.Informational); return; }
        if (_cullUndo[^1] is KeptEdits kept) { await PutBackAsync(kept); return; }
        var entry = (Dictionary<PhotoItem, PhotoState>)_cullUndo[^1];
        _cullUndo.RemoveAt(_cullUndo.Count - 1);
        var calls = Culling.UndoCalls(entry.Select(kv => (kv.Value, kv.Key.State)));
        foreach (var (p, was) in entry) p.Apply(was);
        try
        {
            foreach (var call in calls)
                if ((await _engine.CallAsync(call.Tool, call.Arguments)).IsError) throw new EngineException("the engine refused");
        }
        catch (EngineException e) { ShowToast("Could not undo: " + e.Message, InfoBarSeverity.Error); }
        RefreshViewCounts();
    }

    /// <summary>Ctrl+I: what was selected is not, and the rest is.</summary>
    private void InvertSelection()
    {
        var was = SelectedPhotos().ToHashSet();
        PhotoGrid.SelectedItems.Clear();
        foreach (var p in _photos.Where(p => !was.Contains(p))) PhotoGrid.SelectedItems.Add(p);
    }

    private async void OnInvertSelection(object sender, RoutedEventArgs e) => InvertSelection();
    private async void OnUndoCull(object sender, RoutedEventArgs e) => await UndoCullAsync();

    /// <summary>The keys of the library and the editor, in one window.</summary>
    private async void OnShortcuts(object sender, RoutedEventArgs e)
    {
        var body = new StackPanel { Spacing = 14, Width = 440 };
        foreach (var (heading, rows) in Shortcuts)
        {
            body.Children.Add(new TextBlock { Text = heading, FontWeight = Microsoft.UI.Text.FontWeights.SemiBold });
            foreach (var (keys, what) in rows)
            {
                var grid = new Grid();
                grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
                grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
                grid.Children.Add(new TextBlock { Text = what, TextWrapping = TextWrapping.Wrap });
                var k = new TextBlock { Text = keys, Opacity = 0.7, FontFamily = new Microsoft.UI.Xaml.Media.FontFamily("Consolas") };
                Grid.SetColumn(k, 1);
                grid.Children.Add(k);
                body.Children.Add(grid);
            }
        }
        await new ContentDialog { Title = "Keyboard shortcuts", XamlRoot = Content.XamlRoot, CloseButtonText = "Done",
            Content = new ScrollViewer { Content = body, MaxHeight = 480 } }.ShowInTurnAsync();
    }

    private static readonly (string, (string, string)[])[] Shortcuts =
    [
        ("Rating and culling", [("0 to 5", "Set the stars"), ("X", "Reject"), ("P", "Flag as a pick"), ("6  7  8  9", "Red, yellow, green, blue label"), ("Caps Lock", "Go to the next photo after marking"), ("Ctrl+Z", "Undo the last change to the marks or to several photos")]),
        ("Library", [("Ctrl+A", "Select all"), ("Ctrl+Shift+A", "Select none"), ("Tab", "Hide or show the sidebar"), ("F11", "Full screen"), ("F1 or Ctrl+?", "This list"), ("Ctrl+I", "Invert the selection"), ("Delete", "Remove, or move to the Recycle Bin"), ("B", "Add to the Quick Collection"), ("N", "Compare the selected photos side by side"), ("Ctrl+Shift+C / V", "Copy / paste settings"), ("Enter", "Open the photo"), ("Ctrl+[ / Ctrl+]", "Rotate left / right"), ("Ctrl+Shift+S", "Sync settings to the selection"), ("Ctrl+E", "Export"), ("Ctrl+Shift+E", "Export again"), ("L", "Lights out")]),
        ("Editor", [("Esc", "Back to the library"), ("Arrow keys", "Previous / next photo"), ("Mouse wheel", "Zoom in and out"), ("Ctrl+Z / Ctrl+Y", "Undo / redo"), ("Z", "Fit or 100%"), ("C or R", "Crop"), ("X while cropping", "Turn the crop"), ("O while cropping", "Change the guides"), ("Ctrl+Alt+V", "Previous photo's settings"), ("Home / End", "First / last photo"), ("W", "White balance eyedropper"), ("\\", "Before"), ("Y", "Compare before and after"), ("J", "Show clipping"), ("I", "Photo information"), ("Ctrl+U", "Auto tone"), ("Tab or F8", "Hide or show the edit panel")]),
    ];

    /// <summary>Cull mode: decided photos leave the list; an editor open on one moves to the next undecided photo.</summary>
    private void CullAdvance(List<PhotoItem> decided)
    {
        if (decided.Count == 0) return;
        var opened = _editor?.Photo;
        PhotoItem? next = null;
        if (opened is not null && decided.Contains(opened))
        {
            var start = _photos.IndexOf(opened);
            next = _photos.Skip(start + 1).FirstOrDefault(p => !decided.Contains(p));
        }
        foreach (var p in decided) _photos.Remove(p);
        CountText.Text = $"{_photos.Count} photo{(_photos.Count == 1 ? "" : "s")} (filtered)";
        if (opened is not null && decided.Contains(opened))
        {
            CloseEditor();
            if (next is not null) OpenEditor(next);
            else ShowToast("Nothing left to cull.", InfoBarSeverity.Informational);
        }
    }

    // -- the viewer ------------------------------------------------------
    private void OnGridDoubleTap(object sender, DoubleTappedRoutedEventArgs e)
    {
        if (_editor is not null) return;          // the first of the two clicks opened it
        if (e.OriginalSource is FrameworkElement { DataContext: PhotoItem photo }) OpenEditor(photo);
        else if (SelectedPhotos() is [var one, ..]) OpenEditor(one);
    }

    /// <summary>In the editor's filmstrip a plain click opens the photo; with Ctrl or Shift it picks several, for a merge.</summary>
    private void OnGridTap(object sender, TappedRoutedEventArgs e)
    {
        if (_editor is null || Down(Windows.System.VirtualKey.Control) || Down(Windows.System.VirtualKey.Shift)) return;
        for (var o = e.OriginalSource as DependencyObject; o is not null && o != PhotoGrid; o = Microsoft.UI.Xaml.Media.VisualTreeHelper.GetParent(o))
        {
            if (o is Button) return;              // the stack badge
            if (o is not GridViewItem { Content: PhotoItem photo }) continue;
            if (photo.ImgId != _editor.Photo.ImgId) OpenEditor(photo);
            return;
        }
        static bool Down(Windows.System.VirtualKey key) =>
            Microsoft.UI.Input.InputKeyboardSource.GetKeyStateForCurrentThread(key).HasFlag(Windows.UI.Core.CoreVirtualKeyStates.Down);
    }

    /// <summary>What a tablet is doing: its sliders, or the photo it works on. The tablet shows no picture, so a photo
    /// picked or changed there is brought up here.</summary>
    private void OnTablet(JsonObject change)
    {
        if (change["imgid"]?.GetValue<int>() is not { } id) return;
        if (change["open"] is not null && _editor?.Photo.ImgId != id && !OpenForTablet(id) && _tabletWants != id)
        {
            _tabletWants = id;          // it is in another folder, or filtered away: show everything
            _roll = null; _tag = null; _view = null;
            TitleText.Text = "All photos";
            _rebuildingNav = true;
            if (Nav.MenuItems.Count > 0) Nav.SelectedItem = Nav.MenuItems[0];
            _rebuildingNav = false;
            OnClearFilters(this, new RoutedEventArgs());          // lists the photos, then opens the one wanted
        }
        if (_editor?.Photo.ImgId == id) _editor.FromTablet(change);
    }

    private int? _tabletWants;

    private bool OpenForTablet(int id)
    {
        if (_photos.FirstOrDefault(p => p.ImgId == id) is not { } photo) return false;
        OpenEditor(photo, tell: false);
        return true;
    }

    private void OpenEditor(PhotoItem photo, bool tell = true)
    {
        if (_engine is null) return;
        if (tell) _engine.Live(new JsonObject { ["imgid"] = photo.ImgId, ["open"] = true });     // a tablet goes to the same photo
        RememberOpened(photo);
        var stepping = _editor is not null;       // another photo in the open editor: the filmstrip stays as it is
        if (stepping) { _editor!.ForgetMask(); _editor.StopPrefetch(); KeepPicture(_editor); }
        _editor = new EditorView(this, _engine, photo);
        EditorHost.Content = _editor;
        EditorHost.Visibility = Visibility.Visible;
        FitPane();
        EditorRow.Height = new GridLength(1, GridUnitType.Star);   // one view: the photo above, the grid as a strip below
        if (!stepping)
        {
            FitStrip();
            StripGrip.Visibility = Visibility.Visible;
            SetFilmstrip(true);
        }
        PageHeader.Visibility = Visibility.Collapsed;      // the editor has its own toolbar; the room goes to the photo
        // the strip marks the photo on screen, however it was reached; several picked for a merge stay picked
        if (!PhotoGrid.SelectedItems.Contains(photo))
        {
            PhotoGrid.SelectedItems.Clear();
            PhotoGrid.SelectedItems.Add(photo);
        }
        PhotoGrid.ScrollIntoView(photo);
        _editor.Focus(FocusState.Programmatic);
    }

    /// <summary>While editing, the grid is one row of thumbnails that scrolls sideways; otherwise it wraps and scrolls down.</summary>
    private void SetFilmstrip(bool on)
    {
        _stripTiles = on;
        // the filmstrip runs from the oldest picture to the newest; the grid has the order chosen for it
        OrderPhotos((on ? ByDateTaken(_photos) : _photos.OrderBy(p => p.Place)).ToList());
        PhotoGrid.Padding = on ? new Thickness(11, 6, 11, 10) : new Thickness(20, 4, 20, 16);   // the strip lines up with the photo panel above it
        foreach (var photo in _photos)
            if (PhotoGrid.ContainerFromItem(photo) is GridViewItem c) SizeTile(c);
        ScrollViewer.SetHorizontalScrollBarVisibility(PhotoGrid, on ? ScrollBarVisibility.Auto : ScrollBarVisibility.Disabled);
        ScrollViewer.SetHorizontalScrollMode(PhotoGrid, on ? ScrollMode.Enabled : ScrollMode.Disabled);
        ScrollViewer.SetVerticalScrollBarVisibility(PhotoGrid, on ? ScrollBarVisibility.Disabled : ScrollBarVisibility.Auto);
        ScrollViewer.SetVerticalScrollMode(PhotoGrid, on ? ScrollMode.Disabled : ScrollMode.Enabled);
        if (PhotoGrid.ItemsPanelRoot is ItemsWrapGrid wrap)
        {
            wrap.Orientation = on ? Orientation.Vertical : Orientation.Horizontal;   // vertical fills a column first, so one row
            wrap.MaximumRowsOrColumns = on ? 1 : -1;
        }
    }

    private bool _focusedOnce;

    private static IEnumerable<PhotoItem> ByDateTaken(IEnumerable<PhotoItem> photos) =>
        LibraryFilter.Filmstrip(photos, p => p.Taken, p => p.Name, p => p.ImgId);

    /// <summary>Put the photos in another order, keeping the selection.</summary>
    private void OrderPhotos(List<PhotoItem> ordered)
    {
        if (ordered.SequenceEqual(_photos)) return;
        var picked = PhotoGrid.SelectedItems.Cast<PhotoItem>().ToList();
        _photos.ReplaceAll(ordered);
        foreach (var p in picked)
            if (!PhotoGrid.SelectedItems.Contains(p)) PhotoGrid.SelectedItems.Add(p);
    }

    /// <summary>The mouse wheel moves the filmstrip sideways.</summary>
    private void OnFilmstripWheel(object sender, PointerRoutedEventArgs e)
    {
        if (_editor is null) return;
        var scroller = FindScroller(PhotoGrid);
        if (scroller is null) return;
        var delta = e.GetCurrentPoint(PhotoGrid).Properties.MouseWheelDelta;
        scroller.ChangeView(scroller.HorizontalOffset - delta, null, null);
        e.Handled = true;
    }

    private static ScrollViewer? FindScroller(DependencyObject parent)
    {
        for (var i = 0; i < Microsoft.UI.Xaml.Media.VisualTreeHelper.GetChildrenCount(parent); i++)
        {
            var child = Microsoft.UI.Xaml.Media.VisualTreeHelper.GetChild(parent, i);
            if (child is ScrollViewer sv) return sv;
            if (FindScroller(child) is { } found) return found;
        }
        return null;
    }

    public void CloseEditor()
    {
        _editor?.ForgetMask();
        _editor?.StopPrefetch();
        KeepPicture(_editor);
        EditorHost.Visibility = Visibility.Collapsed;
        EditorHost.Content = null;
        EditorRow.Height = new GridLength(0);
        GridRow.Height = new GridLength(1, GridUnitType.Star);
        StripGrip.Visibility = Visibility.Collapsed;
        SetFilmstrip(false);
        if (_view == "edited") _ = LoadPhotosAsync();           // a photo reset while open no longer belongs here
        PageHeader.Visibility = Visibility.Visible;
        _editor = null;
        FitPane();
        PhotoGrid.Focus(FocusState.Programmatic);
    }

    public void OpenNeighbor(PhotoItem photo, int delta)
    {
        var i = _photos.IndexOf(photo) + delta;
        if (i < 0 || i >= _photos.Count) return;
        OpenEditor(_photos[i]);
    }

    // the whole library's thumbnails are made ahead of time, one at a time and only while nothing else is wanted, so
    // that scrolling anywhere finds them ready
    private readonly LinkedList<int> _thumbTodo = new();
    private readonly HashSet<int> _thumbsDone = [];
    private bool _thumbBuilding;
    private DateTime _lastEdit = DateTime.MinValue;

    private async Task QueueLibraryThumbsAsync()
    {
        if (_engine is not { } engine) return;
        var waiting = _thumbTodo.ToHashSet();
        foreach (var p in _photos)
            if (!_thumbsDone.Contains(p.ImgId) && !waiting.Contains(p.ImgId)) _thumbTodo.AddLast(p.ImgId);
        await BuildThumbsAsync();
    }

    private async Task BuildThumbsAsync()
    {
        if (_thumbBuilding) return;
        _thumbBuilding = true;
        try
        {
            while (_engine is { } engine && _thumbTodo.First is { } next)
            {
                if (DateTime.UtcNow - _lastEdit < TimeSpan.FromSeconds(2)) { await Task.Delay(400); continue; }
                _thumbTodo.RemoveFirst();
                _thumbsDone.Add(next.Value);        // one that cannot be made is not tried over and over
                try { await engine.CallAsync("thumbnail", new JsonObject { ["imgid"] = next.Value, ["size"] = PhotoItem.ThumbSize, ["build"] = true }); }
                catch (EngineException) { _thumbsDone.Remove(next.Value); break; }     // the engine stopped: the next listing asks again
            }
        }
        finally { _thumbBuilding = false; }
    }

    /// <summary>An edit was saved: the cached thumbnail is out of date.</summary>
    public void PhotoEdited(PhotoItem photo, bool ownPicture = false)
    {
        // the viewer saving what it is showing leaves its kept picture right; any other edit makes it old
        if (!ownPicture) ForgetPicture(photo.ImgId);
        photo.Invalidate();
        if (_engine is not null) _ = photo.LoadThumbnailAsync(_engine);
        _lastEdit = DateTime.UtcNow;
        _thumbsDone.Remove(photo.ImgId);
        _thumbTodo.Remove(photo.ImgId);
        _thumbTodo.AddFirst(photo.ImgId);
        _ = BuildThumbsAsync();
        RefreshViewCounts();
    }

    // -- import and export -----------------------------------------------
    private async void OnImport(object sender, RoutedEventArgs e)
    {
        var folder = await PickFolderAsync();
        if (folder is not null) await ImportAsync(folder);
    }

    /// <summary>Import just these pictures, chosen one by one.</summary>
    private async void OnImportPictures(object sender, RoutedEventArgs e)
    {
        var picker = new Windows.Storage.Pickers.FileOpenPicker { SuggestedStartLocation = PickerLocationId.PicturesLibrary };
        picker.FileTypeFilter.Add("*");
        InitializeWithWindow.Initialize(picker, WindowNative.GetWindowHandle(this));
        var files = await picker.PickMultipleFilesAsync();
        if (files is null || files.Count == 0) return;
        await ImportAsync(new JsonObject { ["paths"] = new JsonArray(files.Select(f => (JsonNode)f.Path).ToArray()) });
    }

    private async Task<string?> PickFolderAsync()
    {
        var picker = new FolderPicker { SuggestedStartLocation = PickerLocationId.PicturesLibrary };
        picker.FileTypeFilter.Add("*");
        InitializeWithWindow.Initialize(picker, WindowNative.GetWindowHandle(this));
        return (await picker.PickSingleFolderAsync())?.Path;
    }

    private Task ImportAsync(string folder) => ImportAsync(new JsonObject { ["folder"] = folder, ["recursive"] = true });

    /// <summary>Import what the arguments of import_images name, then say in a sentence what came in.</summary>
    private async Task ImportAsync(JsonObject what)
    {
        if (_engine is null) return;
        BusyBegin();
        CountText.Text = "Importing…";
        try
        {
            var r = await _engine.CallAsync("import_images", what);
            await RefreshAsync();
            if (r.IsError) await ShowErrorAsync(r.Text);
            else ShowToast(Ingest.ImportWords(r.Json), InfoBarSeverity.Informational);
        }
        catch (EngineException e) { await ShowErrorAsync(e.Message); }
        finally { BusyEnd(); }
    }

    private async void OnIngest(object sender, RoutedEventArgs e) => await IngestAsync(null);

    /// <summary>Import with options; <paramref name="cardFolder"/> is the card that was just inserted, if that is how it started.</summary>
    private async Task IngestAsync(string? cardFolder)
    {
        if (_engine is null) return;
        string source = cardFolder ?? "", destination = "", backup = "";
        var presets = new List<string> { "None" };
        try
        {
            var r = await _engine.CallAsync("list_styles", new() { ["limit"] = 2000 });
            presets.AddRange(Preset.ParseList(r.Json?["styles"]).Select(p => p.Name));
        }
        catch (EngineException) { }
        var panel = new StackPanel { Spacing = 10, Width = 440 };
        // what it is, what is chosen, and the button to choose: in the same columns on every row
        Grid Row(string title, TextBlock value, Button button)
        {
            value.TextTrimming = TextTrimming.CharacterEllipsis;
            value.HorizontalTextAlignment = TextAlignment.Right;
            value.Foreground = (Microsoft.UI.Xaml.Media.Brush)Application.Current.Resources["TextFillColorSecondaryBrush"];
            var label = new TextBlock { Text = title };
            label.VerticalAlignment = value.VerticalAlignment = VerticalAlignment.Center;
            button.HorizontalAlignment = HorizontalAlignment.Stretch;
            var row = new Grid { ColumnSpacing = 10 };
            row.ColumnDefinitions.Add(new() { Width = GridLength.Auto });
            row.ColumnDefinitions.Add(new() { Width = new GridLength(1, GridUnitType.Star) });
            row.ColumnDefinitions.Add(new() { Width = new GridLength(92) });
            Grid.SetColumn(value, 1);
            Grid.SetColumn(button, 2);
            row.Children.Add(label); row.Children.Add(value); row.Children.Add(button);
            return row;
        }
        TextBlock FolderRow(string title, Action<string> set)
        {
            var text = new TextBlock { Text = "None" };
            var button = new Button { Content = "Choose…" };
            Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(button, title + ": choose a folder");
            button.Click += async (_, _) => { if (await PickFolderAsync() is { } f) { set(f); text.Text = f; } };
            panel.Children.Add(Row(title, text, button));
            return text;
        }
        // the preset row goes first, so the folder rows below are added after it
        var saved = new IngestPresets(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "Lighthouse", "ingest-presets.json"));
        var presetNames = new List<string> { "None" };
        presetNames.AddRange(saved.Items().Select(p => p.Name));
        var presetBox = new ComboBox { Header = "Preset", ItemsSource = presetNames, SelectedIndex = 0, HorizontalAlignment = HorizontalAlignment.Stretch };
        var nameBox = new TextBox { PlaceholderText = "Name to save as", Width = 150, VerticalAlignment = VerticalAlignment.Bottom };
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(nameBox, "Name to save the preset as");
        var saveButton = new Button { Content = "Save" };
        var deleteButton = new Button { Content = "Delete", IsEnabled = false };
        var presetRow = new Grid { ColumnSpacing = 8 };
        presetRow.ColumnDefinitions.Add(new() { Width = new GridLength(1, GridUnitType.Star) });
        for (var i = 0; i < 3; i++) presetRow.ColumnDefinitions.Add(new() { Width = GridLength.Auto });
        presetRow.Children.Add(presetBox);
        Grid.SetColumn(nameBox, 1); presetRow.Children.Add(nameBox);
        Grid.SetColumn(saveButton, 2); presetRow.Children.Add(saveButton);
        Grid.SetColumn(deleteButton, 3); presetRow.Children.Add(deleteButton);
        saveButton.VerticalAlignment = deleteButton.VerticalAlignment = VerticalAlignment.Bottom;
        panel.Children.Add(presetRow);
        // the photos themselves, to tick the ones wanted; shown inside this window, as only one dialog can be open
        var choose = new Button { Content = "Choose…" };
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(choose, "Photos: choose");
        var chosenText = new TextBlock { Text = "Everything new" };
        var cards = new GridView { SelectionMode = ListViewSelectionMode.Multiple, Height = 300, Visibility = Visibility.Collapsed };
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(cards, "Photos to import");
        var listing = 0;      // the latest listing; an older one stops reading pictures
        void Forget() { listing++; cards.Items.Clear(); cards.Visibility = Visibility.Collapsed; chosenText.Text = "Everything new"; }
        cards.SelectionChanged += (_, _) => chosenText.Text = $"{cards.SelectedItems.Count} chosen";
        var sourceText = FolderRow("Copy from", f => { source = f; Forget(); });
        choose.Click += async (_, _) =>
        {
            if (source.Length == 0) { chosenText.Text = "Choose where to copy from first"; return; }
            Forget();
            var mine = listing;
            chosenText.Text = "Reading…";
            try
            {
                var r = await _engine.CallAsync("source_files", new() { ["folder"] = source, ["recursive"] = true });
                if (r.IsError || mine != listing) { chosenText.Text = r.IsError ? r.Text : chosenText.Text; return; }
                var pictures = new List<(string Path, Image Picture)>();
                var fresh = new List<FrameworkElement>();
                foreach (var f in r.Json as JsonArray ?? [])
                {
                    var path = f!["path"]!.GetValue<string>();
                    var here = f["in_library"]?.GetValue<bool>() == true;
                    var picture = new Image { Width = 120, Height = 90, Stretch = Microsoft.UI.Xaml.Media.Stretch.Uniform, Opacity = here ? 0.45 : 1 };
                    var item = new StackPanel { Width = 128, Spacing = 2, Tag = path };
                    item.Children.Add(picture);
                    item.Children.Add(new TextBlock { Text = Path.GetFileName(path) + (here ? " (in library)" : ""), FontSize = 11, TextTrimming = TextTrimming.CharacterEllipsis });
                    Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(item, Path.GetFileName(path) + (here ? ", already in library" : ""));
                    cards.Items.Add(item);
                    if (!here) fresh.Add(item);
                    pictures.Add((path, picture));
                }
                cards.Visibility = Visibility.Visible;
                foreach (var item in fresh) cards.SelectedItems.Add(item);
                chosenText.Text = $"{cards.SelectedItems.Count} chosen";
                foreach (var (path, picture) in pictures)
                {
                    if (mine != listing) return;
                    var shot = await _engine.CallAsync("source_thumbnail", new() { ["path"] = path, ["size"] = 200 });
                    if (shot.IsError || shot.ImageBytes is not { } bytes) continue;
                    var bmp = new Microsoft.UI.Xaml.Media.Imaging.BitmapImage();
                    using var stream = new Windows.Storage.Streams.InMemoryRandomAccessStream();
                    await stream.WriteAsync(System.Runtime.InteropServices.WindowsRuntime.WindowsRuntimeBufferExtensions.AsBuffer(bytes));
                    stream.Seek(0);
                    await bmp.SetSourceAsync(stream);
                    picture.Source = bmp;
                }
            }
            catch (EngineException ex) { chosenText.Text = ex.Message; }
        };
        panel.Children.Add(Row("Photos", chosenText, choose));
        panel.Children.Add(cards);
        if (cardFolder is not null) sourceText.Text = cardFolder;
        var destinationText = FolderRow("Copy to", f => destination = f);
        var backupText = FolderRow("Second copy (optional)", f => backup = f);
        var rename = new TextBox { Header = "Rename as ({name} {ext} {seq} {date} {year} {month} {day})", Text = Ingest.DefaultRename };
        var keywords = new TextBox { Header = "Keywords (comma separated)" };
        var style = new ComboBox { Header = "Develop preset", HorizontalAlignment = HorizontalAlignment.Stretch, ItemsSource = presets, SelectedIndex = 0 };
        // never part of a preset: removing originals is asked for each time
        var move = new CheckBox { Content = "Move instead of copy (each original is removed once its copy is checked)" };
        foreach (var c in new UIElement[] { move, rename, keywords, style }) panel.Children.Add(c);
        string StyleName() => style.SelectedIndex > 0 ? presets[style.SelectedIndex] : "";
        void ApplyPreset(IngestPreset p)
        {
            destination = p.Destination; backup = p.Backup;
            destinationText.Text = destination.Length > 0 ? destination : "None";
            backupText.Text = backup.Length > 0 ? backup : "None";
            rename.Text = p.Rename.Length > 0 ? p.Rename : Ingest.DefaultRename;
            keywords.Text = p.Keywords;
            style.SelectedIndex = Math.Max(presets.IndexOf(p.Style), 0);
        }
        presetBox.SelectionChanged += (_, _) =>
        {
            deleteButton.IsEnabled = presetBox.SelectedIndex > 0;
            nameBox.Text = presetBox.SelectedIndex > 0 ? presetNames[presetBox.SelectedIndex] : "";
            if (presetBox.SelectedIndex > 0 && saved.Get(presetNames[presetBox.SelectedIndex]) is { } p) ApplyPreset(p);
        };
        IngestPreset Current(string name) => new(name, destination, rename.Text, backup, StyleName(), keywords.Text);
        saveButton.Click += (_, _) =>
        {
            // WinUI shows one dialog at a time, so the name is typed in the row instead of asked for
            var name = nameBox.Text.Trim();
            if (name.Length == 0 && presetBox.SelectedIndex > 0) name = presetNames[presetBox.SelectedIndex];
            if (name.Length == 0) { nameBox.Focus(FocusState.Programmatic); return; }
            saved.Save(Current(name));
            presetNames.Clear(); presetNames.Add("None"); presetNames.AddRange(saved.Items().Select(p => p.Name));
            presetBox.ItemsSource = null; presetBox.ItemsSource = presetNames;
            presetBox.SelectedIndex = presetNames.IndexOf(name);
        };
        deleteButton.Click += (_, _) =>
        {
            if (presetBox.SelectedIndex <= 0) return;
            saved.Remove(presetNames[presetBox.SelectedIndex]);
            presetNames.Clear(); presetNames.Add("None"); presetNames.AddRange(saved.Items().Select(p => p.Name));
            presetBox.ItemsSource = null; presetBox.ItemsSource = presetNames;
            presetBox.SelectedIndex = 0;
        };
        if (saved.Last() is { Length: > 0 } last && presetNames.IndexOf(last) is > 0 and var lastAt) presetBox.SelectedIndex = lastAt;
        var dialog = new ContentDialog
        {
            Title = "Import with options", Content = new ScrollViewer { Content = panel }, PrimaryButtonText = "Import", CloseButtonText = "Cancel",
            DefaultButton = ContentDialogButton.Primary, XamlRoot = Content.XamlRoot,
        };
        var answer = await dialog.ShowInTurnAsync();
        var picked = cards.Visibility == Visibility.Visible
            ? cards.SelectedItems.OfType<FrameworkElement>().Select(i => (string)i.Tag).ToList() : null;
        listing++;
        if (answer != ContentDialogResult.Primary) return;
        if (picked is { Count: 0 }) { ShowToast("No photos were ticked.", InfoBarSeverity.Informational); return; }
        if (source.Length == 0 || destination.Length == 0) { ShowToast("Choose where to copy from and to.", InfoBarSeverity.Informational); return; }
        saved.Remember(presetBox.SelectedIndex > 0 ? presetNames[presetBox.SelectedIndex] : "");
        var args = Ingest.Arguments(source, destination, rename.Text, backup, StyleName(), keywords.Text, picked, move.IsChecked == true);
        BusyBegin();
        try
        {
            var res = await _engine.CallAsync("ingest_images", args);
            if (res.IsError) await ShowErrorAsync(res.Text); else ShowToast(Ingest.Summary(res.Json), InfoBarSeverity.Success);
            await RefreshAsync();
        }
        catch (EngineException ex) { await ShowErrorAsync(ex.Message); }
        finally { BusyEnd(); }
    }

    private async void OnExportSelection(object sender, RoutedEventArgs e)
    {
        var picked = SelectedPhotos();
        if (picked.Count == 0) { ShowToast("Select the photos to export first.", InfoBarSeverity.Informational); return; }
        await ExportAsync(picked);
    }

    public async Task ExportAsync(IReadOnlyList<PhotoItem> photos)
    {
        if (_engine is null) return;
        var format = new ComboBox { Header = "Format", HorizontalAlignment = HorizontalAlignment.Stretch,
                                    ItemsSource = ExportOptions.Formats.Select(f => f.Title).ToList(), SelectedIndex = 0 };
        var quality = new NumberBox { Header = "Quality", Minimum = 1, Maximum = 100, Value = 92,
                                      SpinButtonPlacementMode = NumberBoxSpinButtonPlacementMode.Compact };
        var size = new ComboBox { Header = "Longest side", HorizontalAlignment = HorizontalAlignment.Stretch,
                                  ItemsSource = ExportOptions.Sizes.Select(s => s.Title).ToList(), SelectedIndex = 0 };
        // pictures for the documentation show the shared folder, not the name of whoever takes them
        var folder = Path.Combine(Environment.GetFolderPath(_snapTimer is null ? Environment.SpecialFolder.MyPictures
                                                                               : Environment.SpecialFolder.CommonPictures), "Lighthouse Exports");
        var folderText = new TextBlock { Text = folder, TextTrimming = TextTrimming.CharacterEllipsis, VerticalAlignment = VerticalAlignment.Center };
        var choose = new Button { Content = "Choose…" };
        choose.Click += async (_, _) => { if (await PickFolderAsync() is { } f) { folder = f; folderText.Text = f; } };
        var hdr = new CheckBox { Content = "HDR: highlights brighter than white, for HDR screens", Visibility = Visibility.Collapsed };
        bool Hdr() => hdr.IsChecked == true && ExportOptions.CanBeHdr(ExportOptions.Formats[Math.Max(0, format.SelectedIndex)].Id);
        format.SelectionChanged += (_, _) =>
        {
            quality.Visibility = ExportOptions.Formats[format.SelectedIndex].Lossy ? Visibility.Visible : Visibility.Collapsed;
            hdr.Visibility = ExportOptions.CanBeHdr(ExportOptions.Formats[format.SelectedIndex].Id) ? Visibility.Visible : Visibility.Collapsed;
        };
        var folderRow = new Grid { ColumnSpacing = 8 };
        folderRow.ColumnDefinitions.Add(new() { Width = new GridLength(1, GridUnitType.Star) });
        folderRow.ColumnDefinitions.Add(new() { Width = GridLength.Auto });
        folderRow.Children.Add(folderText);
        Grid.SetColumn(choose, 1);
        folderRow.Children.Add(choose);
        var panel = new StackPanel { Spacing = 12, Width = 380 };
        panel.Children.Add(new TextBlock { Text = $"{photos.Count} photo{(photos.Count == 1 ? "" : "s")} will be exported with {(photos.Count == 1 ? "its" : "their")} edits.",
                                           TextWrapping = TextWrapping.Wrap });
        var place = new CheckBox { Content = "Remove location", IsChecked = Prefs.GetBool("export.nolocation") };
        var strip = new CheckBox { Content = "Remove all information: location, camera, dates, keywords", IsChecked = Prefs.GetBool("export.private") };
        var more = JsonNode.Parse(Prefs.GetString("export.more", "{}")) as JsonObject ?? new JsonObject();
        string Kept(string key) => more[key]?.ToString() ?? "";
        hdr.IsChecked = more["hdr"] is not null;
        var extra = new StackPanel { Spacing = 12 };
        var names = new TextBox { Header = "File names", PlaceholderText = "{date}_{seq}", Text = Kept("name_template") };
        ComboBox Choice(string header, (string Title, string Value)[] choices, string key)
        {
            var box = new ComboBox { Header = header, HorizontalAlignment = HorizontalAlignment.Stretch,
                                     ItemsSource = choices.Select(c => c.Title).ToList(),
                                     SelectedIndex = Math.Max(0, Array.FindIndex(choices, c => c.Value == Kept(key))) };
            return box;
        }
        var space = Choice("Color space", ExportOptions.ColorSpaces, "color_space");
        var sharpen = Choice("Sharpen for", ExportOptions.SharpenFor, "sharpen_for");
        var mark = new TextBox { Header = "Watermark text", Text = Kept("watermark") };
        var position = Choice("Watermark position", ExportOptions.Positions, "watermark_position");
        var limit = new NumberBox { Header = "Size limit in KB (0: none)", Minimum = 0, Value = double.TryParse(Kept("max_kb"), out var kb) ? kb : 0 };
        foreach (var c in new UIElement[] { names, space, sharpen, mark, position, limit }) extra.Children.Add(c);
        var expander = new Expander { Header = "More options", Content = extra, HorizontalAlignment = HorizontalAlignment.Stretch,
                                      HorizontalContentAlignment = HorizontalAlignment.Stretch };
        // settings kept under a name, so "for the web" is one choice the next time
        var saved = JsonNode.Parse(Prefs.GetString("export.saved", "{}")) as JsonObject ?? new JsonObject();
        var pick = new ComboBox { Header = "Saved settings", PlaceholderText = "Choose…", HorizontalAlignment = HorizontalAlignment.Stretch };
        var keep = new Button { Content = "Save…", VerticalAlignment = VerticalAlignment.Bottom };
        var forget = new Button { Content = "Forget", VerticalAlignment = VerticalAlignment.Bottom, IsEnabled = false };
        void Fill(string? chosen)
        {
            pick.ItemsSource = saved.Select(kv => kv.Key).Order().ToList();
            pick.SelectedItem = chosen;
        }
        void Store() => Prefs.Set("export.saved", saved.ToJsonString());
        pick.SelectionChanged += (_, _) =>
        {
            forget.IsEnabled = pick.SelectedItem is not null;
            if (pick.SelectedItem is not string name || saved[name] is not JsonObject o) return;
            string Text(string key) => o[key]?.ToString() ?? "";
            int At((string Title, string Value)[] list, string key) => Math.Max(0, Array.FindIndex(list, c => c.Value == Text(key)));
            format.SelectedIndex = Math.Max(0, Array.FindIndex(ExportOptions.Formats, x => x.Id == Text("format")));
            quality.Value = double.TryParse(Text("quality"), out var q) ? q : 92;
            size.SelectedIndex = Math.Max(0, Array.FindIndex(ExportOptions.Sizes, x => x.LongEdge.ToString() == Text("size")));
            if (Path.IsPathRooted(Text("folder"))) { folder = Text("folder"); folderText.Text = folder; }
            place.IsChecked = (bool?)o["no_location"] == true;
            strip.IsChecked = (bool?)o["private"] == true;
            names.Text = Text("name_template");
            space.SelectedIndex = At(ExportOptions.ColorSpaces, "color_space");
            sharpen.SelectedIndex = At(ExportOptions.SharpenFor, "sharpen_for");
            mark.Text = Text("watermark");
            position.SelectedIndex = At(ExportOptions.Positions, "watermark_position");
            limit.Value = double.TryParse(Text("max_kb"), out var kept) ? kept : 0;
            hdr.IsChecked = o["hdr"] is not null;
        };
        var nameBox = new TextBox { PlaceholderText = "Name, such as Web or Print", Width = 220 };
        var nameOk = new Button { Content = "Save" };
        var naming = new StackPanel { Spacing = 8, Children = { nameBox, nameOk } };
        keep.Flyout = new Flyout { Content = naming };
        nameOk.Click += (_, _) =>
        {
            var name = nameBox.Text.Trim();
            if (name.Length == 0) return;
            var o = ExportOptions.More(names.Text.Trim(), ExportOptions.ColorSpaces[Math.Max(0, space.SelectedIndex)].Value,
                ExportOptions.SharpenFor[Math.Max(0, sharpen.SelectedIndex)].Value, mark.Text.Trim(),
                ExportOptions.Positions[Math.Max(0, position.SelectedIndex)].Value, double.IsNaN(limit.Value) ? 0 : (int)limit.Value, Hdr());
            o["format"] = ExportOptions.Formats[Math.Max(0, format.SelectedIndex)].Id;
            o["quality"] = double.IsNaN(quality.Value) ? 92 : (int)quality.Value;
            o["size"] = ExportOptions.Sizes[Math.Max(0, size.SelectedIndex)].LongEdge;
            o["folder"] = folder;
            o["no_location"] = place.IsChecked == true;
            o["private"] = strip.IsChecked == true;
            saved[name] = o;
            Store();
            Fill(name);
            keep.Flyout.Hide();
        };
        forget.Click += (_, _) => { if (pick.SelectedItem is string name) { saved.Remove(name); Store(); Fill(null); } };
        Fill(null);
        var savedRow = new Grid { ColumnSpacing = 8 };
        savedRow.ColumnDefinitions.Add(new() { Width = new GridLength(1, GridUnitType.Star) });
        savedRow.ColumnDefinitions.Add(new() { Width = GridLength.Auto });
        savedRow.ColumnDefinitions.Add(new() { Width = GridLength.Auto });
        savedRow.Children.Add(pick);
        Grid.SetColumn(keep, 1);
        savedRow.Children.Add(keep);
        Grid.SetColumn(forget, 2);
        savedRow.Children.Add(forget);
        foreach (var c in new UIElement[] { savedRow, format, quality, hdr, size, folderRow, place, strip, expander }) panel.Children.Add(c);
        var dialog = new ContentDialog
        {
            Title = "Export", Content = new ScrollViewer { Content = panel }, PrimaryButtonText = "Export", CloseButtonText = "Cancel",
            DefaultButton = ContentDialogButton.Primary, XamlRoot = Content.XamlRoot,
        };
        if (await dialog.ShowInTurnAsync() != ContentDialogResult.Primary) return;
        var f = ExportOptions.Formats[Math.Max(0, format.SelectedIndex)];
        // one photo per request, so a preview or a list asked for in between is answered after the photo
        // being exported, not after the whole batch; the window stays usable throughout
        var (quality_, size_) = ((int)quality.Value, ExportOptions.Sizes[Math.Max(0, size.SelectedIndex)].LongEdge);
        Prefs.Set("export.folder", folder);
        Prefs.Set("export.private", strip.IsChecked == true);
        Prefs.Set("export.nolocation", place.IsChecked == true);
        Prefs.Set("export.more", ExportOptions.More(names.Text.Trim(), ExportOptions.ColorSpaces[Math.Max(0, space.SelectedIndex)].Value,
            ExportOptions.SharpenFor[Math.Max(0, sharpen.SelectedIndex)].Value, mark.Text.Trim(),
            ExportOptions.Positions[Math.Max(0, position.SelectedIndex)].Value, double.IsNaN(limit.Value) ? 0 : (int)limit.Value, Hdr()).ToJsonString());
        Prefs.Set("export.format", f.Id);
        Prefs.Set("export.quality", quality_.ToString());
        Prefs.Set("export.size", size_.ToString());
        await RunExportAsync(photos, folder, f.Id, f.Lossy ? quality_ : null, size_);
    }

    private async Task RunExportAsync(IReadOnlyList<PhotoItem> photos, string folder, string format, int? quality, int longEdge)
    {
        if (_engine is null) return;
        var ids = photos.Select(p => p.ImgId).ToList();
        var run = new ExportRun(ids.Count, folder);
        _exports.Add(run);
        ShowExports();
        // read once: another export started while this one runs saves its own choices over these
        var strip = Prefs.GetBool("export.private");
        var noLocation = Prefs.GetBool("export.nolocation");
        var more = Prefs.GetString("export.more", "{}");
        for (var i = 0; i < ids.Count && !run.Over; i++)
        {
            var args = ExportOptions.Arguments(new[] { ids[i] }, folder, format, quality, longEdge);
            if (strip) args["strip_metadata"] = true;
            else if (noLocation) args["remove_location"] = true;
            ExportOptions.Add(args, JsonNode.Parse(more) as JsonObject);
            args["sequence"] = i + 1;
            try
            {
                var res = await _engine.CallAsync("export_images", args);
                if (!res.IsError && res.Json?["ok"]?.GetValue<bool>() == true) run.Exported();
                else run.WentWrong(res.Text);
            }
            catch (EngineException e) { run.WentWrong(e.Message); }
            ShowExports();
        }
        _exports.Remove(run);
        ShowExports();
        var (said, anyDone) = run.Summary();
        ShowToast(said, !anyDone && run.Failed > 0 ? InfoBarSeverity.Error : run.Failed > 0 ? InfoBarSeverity.Warning : InfoBarSeverity.Success);
        if (!anyDone) return;
        var show = new Button { Content = "Show folder" };
        show.Click += (_, _) =>
        {
            Toast.IsOpen = false;
            try { System.Diagnostics.Process.Start("explorer.exe", $"\"{folder}\""); }
            catch (Exception) { /* nothing to show */ }
        };
        Toast.ActionButton = show;
        KeepToastLonger();
    }

    /// <summary>The exports on their way, for the bar at the bottom of the window.</summary>
    private readonly List<ExportRun> _exports = [];

    private void ShowExports()
    {
        ExportBar.Visibility = _exports.Count > 0 ? Visibility.Visible : Visibility.Collapsed;
        if (_exports.Count == 0 || _exports.Any(r => r.Cancelled)) return;
        (ExportText.Text, ExportProgress.Value) = ExportRun.Progress(_exports);
        ExportStop.IsEnabled = true;
    }

    /// <summary>Stop after the photo being exported; the ones already exported stay.</summary>
    private void OnStopExport(object sender, RoutedEventArgs e)
    {
        foreach (var run in _exports) run.Cancelled = true;
        ExportText.Text = "Stopping…";
        ExportStop.IsEnabled = false;
    }

    // -- Lightroom -------------------------------------------------------
    private async void OnLrCatalog(object sender, RoutedEventArgs e)
    {
        var picker = new FileOpenPicker();
        picker.FileTypeFilter.Add(".lrcat");
        InitializeWithWindow.Initialize(picker, WindowNative.GetWindowHandle(this));
        if ((await picker.PickSingleFileAsync())?.Path is { } path)
            await ImportLightroomAsync(() => Lightroom.FromCatalog(path), path);
    }

    private async void OnLrPreset(object sender, RoutedEventArgs e)
    {
        if (_engine is null) return;
        var photos = SelectedPhotos();
        if (photos.Count == 0) { ShowToast("Select the photos to apply the preset to.", InfoBarSeverity.Informational); return; }
        var picker = new FileOpenPicker();
        picker.FileTypeFilter.Add(".xmp");
        picker.FileTypeFilter.Add(".lrtemplate");
        InitializeWithWindow.Initialize(picker, WindowNative.GetWindowHandle(this));
        if ((await picker.PickSingleFileAsync())?.Path is not { } path) return;
        try
        {
            var (name, crs) = Lightroom.ParsePreset(await File.ReadAllTextAsync(path), path);
            var (values, unmapped) = Lightroom.ToValues(crs, keepNeutral: true);
            var curves = Lightroom.CurveStack(crs);
            if (values.Count == 0 && curves.Count == 0) { ShowToast("That preset changes nothing Lighthouse has a slider for.", InfoBarSeverity.Informational); return; }
            var kept = await KeepEditsAsync(photos);
            foreach (var p in photos)
            {
                // each photo keeps what the preset does not mention, so each is read first
                var h = await _engine.CallAsync("get_history", new JsonObject { ["imgid"] = p.ImgId });
                if (h.IsError || h.Json is not JsonArray history) throw new EngineException(h.Text);
                var stack = new JsonArray();
                foreach (var c in curves) stack.Add(c.DeepClone());
                foreach (var step in Lightroom.PresetStack(history, values)) stack.Add(step!.DeepClone());
                var r = await _engine.CallAsync("render", new JsonObject
                {
                    ["input"] = new JsonObject { ["imgid"] = p.ImgId }, ["width"] = 64, ["height"] = 64, ["stack"] = stack,
                });
                if (r.IsError) throw new EngineException(r.Text);
                PhotoEdited(p);
            }
            ToastUndo($"Applied {(name.Length > 0 ? name : System.IO.Path.GetFileName(path))} to {photos.Count} photo{(photos.Count == 1 ? "" : "s")}"
                      + (unmapped.Count > 0 ? $" ({unmapped.Count} setting{(unmapped.Count == 1 ? " has" : "s have")} no slider here)." : "."), kept);
        }
        catch (Exception ex) when (ex is EngineException or IOException) { ShowToast("Could not apply the preset: " + ex.Message, InfoBarSeverity.Error); }
    }

    private async void OnLrFolder(object sender, RoutedEventArgs e)
    {
        if (await PickFolderAsync() is { } folder) await ImportLightroomAsync(() => Lightroom.FromFolder(folder));
    }

    private async Task ImportLightroomAsync(Func<IEnumerable<Lightroom.Entry>> read, string? catalog = null)
    {
        if (_engine is null) return;
        BusyBegin();
        var log = new StringBuilder();
        try
        {
            var source = await Task.Run(() => read().ToList());
            var done = await Lightroom.ApplyAsync(_engine, source, log: line => log.AppendLine(line));
            if (catalog is not null)
            {
                var (collections, smart) = await Task.Run(() => Lightroom.Collections(catalog));
                var (tagged, _) = await Lightroom.ApplyCollectionsAsync(_engine, collections, line => log.AppendLine(line));
                if (tagged > 0) done["collections tagged"] = tagged;
                if (smart.Count > 0) log.AppendLine("smart collections are saved searches and were not copied: " + string.Join(", ", smart));
                await RefreshAsync();
            }
            var summary = string.Join(", ", done.Where(kv => kv.Value > 0).Select(kv => $"{kv.Value} {kv.Key}"));
            await LoadPhotosAsync();
            foreach (var p in _photos) PhotoEdited(p);
            var dialog = new ContentDialog
            {
                Title = "Lightroom import", CloseButtonText = "OK", XamlRoot = Content.XamlRoot,
                Content = new ScrollViewer { MaxHeight = 320, Content = new TextBlock
                {
                    Text = (summary.Length > 0 ? summary : "Nothing to import") + (log.Length > 0 ? "\n\n" + log : ""),
                    IsTextSelectionEnabled = true, TextWrapping = TextWrapping.Wrap } },
            };
            await dialog.ShowInTurnAsync();
        }
        catch (Exception e) when (e is EngineException or IOException or Microsoft.Data.Sqlite.SqliteException)
        {
            await ShowErrorAsync("Could not read the Lightroom data: " + e.Message);
        }
        finally { BusyEnd(); }
    }

    // -- messages --------------------------------------------------------
    private Microsoft.UI.Dispatching.DispatcherQueueTimer? _toastTimer;

    internal void ShowToast(string message, InfoBarSeverity severity)
    {
        Toast.ActionButton = null;      // the card toast's Import button belongs to that toast only
        Toast.Message = message;
        Toast.Severity = severity;
        Toast.IsOpen = true;
        if (_toastTimer is null)
        {
            _toastTimer = DispatcherQueue.CreateTimer();        // kept: a timer nobody holds can be collected before it fires
            _toastTimer.Interval = TimeSpan.FromSeconds(5);
            _toastTimer.IsRepeating = false;
            _toastTimer.Tick += (_, _) => Toast.IsOpen = false;
        }
        _toastTimer.Stop();
        _toastTimer.Interval = TimeSpan.FromSeconds(5);     // one with a button stays longer
        _toastTimer.Start();
    }

    // -- camera cards: a removable drive that appears with a DCIM folder of pictures is offered for import
    private HashSet<string> _seenDrives = [];
    private Microsoft.UI.Dispatching.DispatcherQueueTimer? _cardTimer;

    private static HashSet<string> RemovableDrives() =>
        DriveInfo.GetDrives().Where(d => d.DriveType == DriveType.Removable && d.IsReady).Select(d => d.RootDirectory.FullName).ToHashSet();

    private void WatchCards()
    {
        if (_cardTimer is not null) return;
        _ = Task.Run(() => { try { return RemovableDrives(); } catch (IOException) { return []; } }).ContinueWith(t => _seenDrives = t.Result);
        _cardTimer = DispatcherQueue.CreateTimer();
        _cardTimer.Interval = TimeSpan.FromSeconds(4);
        _cardTimer.Tick += async (_, _) =>
        {
            var now = await Task.Run(() => { try { return RemovableDrives(); } catch (IOException) { return []; } });
            var fresh = now.Except(_seenDrives).ToList();
            _seenDrives = now;
            foreach (var root in fresh)
            {
                var found = await Task.Run(() => Cards.Source(root));
                if (found is not { } card) continue;
                string label;
                try { label = new DriveInfo(root).VolumeLabel; } catch (IOException) { label = ""; }
                Toast.Message = Cards.Message(string.IsNullOrEmpty(label) ? root : label, card.Count);
                Toast.Severity = InfoBarSeverity.Informational;
                var import = new Button { Content = "Import…" };
                import.Click += async (_, _) => { Toast.IsOpen = false; await IngestAsync(card.Folder); };
                Toast.ActionButton = import;
                Toast.IsOpen = true;
            }
        };
        _cardTimer.Start();
    }

    // -- the busy ring: a count, so two jobs at once keep it up until both are done
    private int _busyJobs;

    private void BusyBegin() { _busyJobs++; Busy.IsActive = true; }

    private void BusyEnd()
    {
        _busyJobs = Math.Max(0, _busyJobs - 1);
        if (_busyJobs == 0) Busy.IsActive = false;
    }

    private bool _engineGone;
    private readonly List<DateTime> _deaths = [];

    /// <summary>The engine crashed: start a new one on the same project and open the photo that was open, with a note saying so.
    /// Not when it keeps happening (three times in ten minutes), or the same crash would go round for ever: then one error says
    /// so once (every later action would otherwise add its own) with the details.</summary>
    private async Task EngineStoppedAsync()
    {
        if (_engineGone) return;
        var dead = _engine;
        var now = DateTime.UtcNow;
        _deaths.RemoveAll(t => now - t > TimeSpan.FromMinutes(10));
        _deaths.Add(now);
        var why = (dead?.DeathReason ?? "").Split('\n').FirstOrDefault()?.TrimEnd('.') is { Length: > 0 } w ? w : "no reason given";
        if (_deaths.Count <= 3 && Environment.GetEnvironmentVariable("LIGHTHOUSE_NO_AUTO_RESTART") is null && await TryRestartEngineAsync(dead, why)) return;
        _engineGone = true;
        var details = string.IsNullOrWhiteSpace(dead?.DeathReason) ? "" : "\n\n" + dead!.DeathReason;
        await ShowErrorAsync("Lighthouse's engine stopped. Ratings and edits made before this are saved in your library (an edit from the last second may not be). Close Lighthouse and open it again to carry on." + details);
    }

    private async Task<bool> TryRestartEngineAsync(EngineClient? dead, string why)
    {
        var resume = _editor?.Photo.ImgId;
        try
        {
            if (_editor is not null) CloseEditor();
            if (dead is not null) await dead.DisposeAsync();
            _engine = null;
            await StartAsync();
            if (_engine is null) return false;
            await LoadPhotosAsync();
            if (resume is { } id && _photos.FirstOrDefault(p => p.ImgId == id) is { } again) OpenEditor(again);
            ShowToast($"The engine stopped ({why}) and was started again. Your ratings and edits are saved; the details are in engine-crash.log in the project's folder.", InfoBarSeverity.Warning);
            return true;
        }
        catch (Exception) { return false; }
    }

    private async Task ShowErrorAsync(string message)
    {
        if (_engineGone && message.Contains("engine", StringComparison.OrdinalIgnoreCase) && !message.StartsWith("Lighthouse's engine stopped")) return;
        var dialog = new ContentDialog
        {
            Title = "Lighthouse",
            Content = message,
            CloseButtonText = "OK",
            XamlRoot = Content.XamlRoot,
        };
        await dialog.ShowInTurnAsync();
    }
}
