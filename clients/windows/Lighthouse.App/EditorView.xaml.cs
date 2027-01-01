using System.Text.Json.Nodes;
using System.Runtime.InteropServices.WindowsRuntime;
using Lighthouse.Core;
using Microsoft.UI;
using Microsoft.UI.Input;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Controls.Primitives;
using Microsoft.UI.Xaml.Input;
using Microsoft.UI.Xaml.Media;
using Microsoft.UI.Xaml.Media.Imaging;
using Microsoft.UI.Xaml.Shapes;
using Windows.Graphics.Imaging;
using Windows.Storage.Streams;
using Windows.System;
using Windows.UI;

namespace Lighthouse;

/// <summary>The single-photo viewer with the develop panels; the logic is in EditorSession.</summary>
public sealed partial class EditorView : UserControl
{
    private const int HistogramWidth = 384;     // the picture is shrunk to this before it is counted
    private const double ClipShown = 0.001;     // clip markers light up above this fraction of the pixels

    private readonly MainWindow _host;
    private readonly EngineClient _engine;
    private readonly EditorSession _session;
    private readonly Dictionary<string, (Slider Slider, TextBlock Value, DevParam Param)> _sliders = [];
    private readonly Dictionary<string, TextBlock> _dots = [];
    private bool _applying;
    private bool _recenter;
    private bool _panning;
    private Windows.Foundation.Point _panFrom;
    private (double H, double V) _panOffset;
    private List<Preset>? _presets;
    private Histogram? _hist;
    private int _histSeq;
    private int _pixelWidth, _pixelHeight;
    private LocalAdjustment? _maskLocal;          // the adjustment whose mask is drawn on the picture
    private LocalAdjustment? _erasingFor;         // the drawn mask the brush is taking parts out of
    private LocalAdjustment.Part? _shownPart;       // the shape combined with the selected mask that is drawn instead
    private (LocalAdjustment Mask, string Op)? _combineInto;     // what the next selection is combined with
    private bool Erasing => _erasingFor is not null && ReferenceEquals(_erasingFor, _maskLocal);
    private string? _maskGrab;

    public EditorView(MainWindow host, EngineClient engine, PhotoItem photo)
    {
        InitializeComponent();
        TurnsWithWheel(CropAngle);
        // on the picture's container, so that it works with the crop, mask or spot tool lying over the photo
        Stage.AddHandler(PointerPressedEvent, new PointerEventHandler(OnMiddlePress), true);
        // a click on the photo gives the keys back; the scroller takes the focus for itself on release, so this comes after
        Stage.AddHandler(PointerReleasedEvent, new PointerEventHandler((_, _) => DispatcherQueue.TryEnqueue(Microsoft.UI.Dispatching.DispatcherQueuePriority.Low, () =>
        {
            if (XamlRoot is not null && FocusManager.GetFocusedElement(XamlRoot) is not (TextBox or Slider)) Focus(FocusState.Programmatic);
        })), true);
        _host = host;
        _engine = engine;
        Photo = photo;
        _session = new EditorSession(engine, photo.ImgId);
        BuildPanel();
        BuildAspectMenu();
        if (photo.Thumbnail is { } thumb) Picture.Source = thumb;     // until the preview arrives

        if (host.SeenPicture(photo.ImgId) is { } last) { _lastPng = last; _ = ShowAsync(); _ = UpdateHistogramAsync(last); }     // back again: no waiting
        _session.PreviewReady += OnPreview;
        _session.PartInView = PartInView;
        _session.PartReady += OnPart;
        _session.PartGone += OnPartGone;
        _session.MetaReady += meta => { RememberSize(meta); InfoText.Text = string.Join("\n", PhotoInfo.Lines(meta)); ShotText.Text = PhotoInfo.Shot(meta) is { Length: > 0 } shot ? shot : _photoLong > 0 ? PhotoSize(meta) : ""; OnInfoClick(this, new RoutedEventArgs()); };
        _session.InterimReady += async png =>
        {
            // until a render arrives; the picture the engine kept, or the camera's own preview, is sharper than the grid's thumbnail
            if (_lastPng is not null) return;
            _ = UpdateHistogramAsync(png);
            var bmp = await MakeBitmapAsync(png, false);
            if (_lastPng is null) Picture.Source = bmp;
        };
        _session.ValuesReset += OnValuesReset;
        _session.LiveMoved += OnLiveMoved;
        _session.AmountOffered += on =>
        {
            if (on) AmountSlider.Value = 100;
            AmountBar.Visibility = on ? Visibility.Visible : Visibility.Collapsed;
        };
        _session.ExtrasRestored += () =>
        {
            RebuildLocals();
            DrawCurve();
        };
        StatusText.RegisterPropertyChangedCallback(TextBlock.TextProperty, (_, _) => ShowStatus());
        _statusFade.Tick += (_, _) => { _statusFade.Stop(); StatusText.Text = ""; };
        Unloaded += (_, _) => _statusFade.Stop();
        // a finished preview takes back what the session said, not a hint the photo is waiting on
        _session.MaskMoved += OnMaskMoved;
        _session.Status += t =>
        {
            if (t.Length == 0 && StatusText.Text != _sessionSaid) return;
            StatusText.Text = _sessionSaid = t;
        };
        _session.UndoChanged += () => { UndoButton.IsEnabled = _session.CanUndo; RedoButton.IsEnabled = _session.CanRedo; UpdateToolDots(); };
        _session.Busy += () => { _previewBusy = true; UpdateSpinner(); };
        _session.Idle += () => { _previewBusy = false; UpdateSpinner(); };
        _session.Edited += () => host.PhotoEdited(photo, ownPicture: true);
        _session.SyncTargets = () => host.SyncTargetsFor(photo);
        _session.SyncedTo = host.PhotoSynced;
        photo.PropertyChanged += (_, _) => ShowRating();
        ShowRating();
        AddHandler(KeyDownEvent, new KeyEventHandler(OnKeyDown), true);
        Loaded += (_, _) => { Focus(FocusState.Programmatic); _ = _session.ShowInterimAsync(() => _lastPng is null); _ = _session.LoadAsync(); _ = ShowMergeButtonAsync(); _ = PrefetchNeighboursAsync(); };
    }

    public PhotoItem Photo { get; }

    // the tool buttons drop to a second row when they do not fit beside the others, rather than off the window
    private void OnHeaderSize(object sender, SizeChangedEventArgs e)
    {
        var fits = ToolBarPanel.ActualWidth + RightBar.ActualWidth + 40 <= Header.ActualWidth;
        Grid.SetColumnSpan(LeftScroll, fits ? 1 : 3);
        Grid.SetRow(RightBar, fits ? 0 : 1);
        Grid.SetColumn(RightBar, fits ? 2 : 0);
        Grid.SetColumnSpan(RightBar, fits ? 1 : 3);
        RightBar.HorizontalAlignment = HorizontalAlignment.Right;
        // the status line goes down with them, else it lies over the buttons
        Grid.SetRow(StatusText, fits ? 0 : 1);
        Grid.SetColumn(StatusText, fits ? 1 : 0);
        Grid.SetColumnSpan(StatusText, fits ? 1 : 3);
        StatusText.MaxWidth = fits ? double.PositiveInfinity : Math.Max(Header.ActualWidth - RightBar.ActualWidth - 36, 0);
        StatusText.HorizontalAlignment = fits ? HorizontalAlignment.Stretch : HorizontalAlignment.Left;
    }

    public Task SaveNowAsync() => _session.FlushCommitAsync();

    private double _photoLong, _photoShort;         // the photo's own pixels

    private static string PhotoSize(System.Text.Json.Nodes.JsonNode? meta) => $"{meta?["dimensions"]?["width"]} × {meta?["dimensions"]?["height"]}";

    private void RememberSize(System.Text.Json.Nodes.JsonNode? meta)
    {
        try
        {
            var dim = meta?["dimensions"];
            double w = dim?["width"]?.GetValue<double>() ?? 0, h = dim?["height"]?.GetValue<double>() ?? 0;
            (_photoLong, _photoShort) = (Math.Max(w, h), Math.Min(w, h));
            _uprightWide = null;
        }
        catch (Exception ex) when (ex is InvalidOperationException or FormatException) { /* no size to show */ }
        ShowCropSize();
    }

    /// <summary>The whole picture as the crop tool shows it: turned upright, and trimmed by the angle.</summary>
    private (double Width, double Height)? FramePixels()
    {
        if (UprightSize is not { } s) return null;
        return CropGuides.Trimmed(s.Width, s.Height, _session.Values.GetValueOrDefault("ashift.rotation"));
    }

    private void ShowCropSize()
    {
        var f = _session.CropFrameNow;
        CropSizeText.Text = FramePixels() is { } s ? $"{Math.Round(s.Width * f.Width)} \u00d7 {Math.Round(s.Height * f.Height)}" : "";
    }

    private string _guide = Prefs.GetString("cropGuide", "thirds");

    private void NextGuide()
    {
        _guide = CropGuides.Names[(Array.IndexOf(CropGuides.Names, _guide) + 1) % CropGuides.Names.Length];
        Prefs.Set("cropGuide", _guide);
        StatusText.Text = "Crop guide: " + _guide;
        DrawCrop();
    }

    private async void OnAutoLevel(object sender, RoutedEventArgs e)
    {
        try
        {
            if (await _session.DetectLevelAsync() is { } turn && _session.CropActive)
            {
                LevelButton.IsChecked = false;
                CropAngle.Value = Math.Clamp(CropAngle.Value + turn, -45, 45);
                StatusText.Text = "";
            }
            else StatusText.Text = "No clear horizon or upright line; use Level and draw one";
        }
        catch (EngineException ex) { StatusText.Text = ex.Message; }
    }

    private List<(string Name, string Path)>? _proofs;

    private async void OnProofOpening(object? sender, object e)
    {
        if (_proofs is null)
        {
            // the menu fills as soon as the engine answers
            try { _proofs = await _session.ProofProfilesAsync(); }
            catch (EngineException ex) { StatusText.Text = ex.Message; return; }
        }
        ProofMenu.Items.Clear();
        var warn = new ToggleMenuFlyoutItem { Text = "Gray out colors it cannot print", IsChecked = _session.ProofWarn };
        warn.Click += (_, _) => { _session.ProofWarn = warn.IsChecked; _session.Redraw(); };
        ProofMenu.Items.Add(warn);
        ProofMenu.Items.Add(new MenuFlyoutItem
        {
            Text = "Screen profile: " + (ScreenColor.Profile.Length > 0 ? System.IO.Path.GetFileName(ScreenColor.Profile) : "sRGB"),
            IsEnabled = false,
        });
        ProofMenu.Items.Add(new MenuFlyoutSeparator());
        foreach (var (name, path) in _proofs.Prepend(("Off", "")))
        {
            var item = new RadioMenuFlyoutItem { Text = name, GroupName = "proof", IsChecked = _session.ProofProfile == path };
            item.Click += (_, _) =>
            {
                _session.ProofProfile = path;
                ProofButton.Content = path.Length > 0 ? "Proofing" : "Proof";
                _session.Redraw();
            };
            ProofMenu.Items.Add(item);
        }
    }

    private async void OnPerspective(object sender, RoutedEventArgs e)
    {
        var how = (string)((FrameworkElement)sender).Tag;
        try
        {
            var found = how == "none" ? (0.0, 0.0, 0.0) : await _session.AutoPerspectiveAsync(how == "full");
            if (!_session.CropActive) return;
            if (found is not var (rotation, vertical, horizontal)) { StatusText.Text = "Not enough straight lines to correct the perspective"; return; }
            StatusText.Text = "";
            _session.SetGeometry(rotation, vertical, horizontal);
            CropAngle.Value = Math.Clamp(rotation, -45, 45);
        }
        catch (EngineException ex) { StatusText.Text = ex.Message; }
    }

    private void OnNextGuide(object sender, RoutedEventArgs e) => NextGuide();

    private void TurnCrop()
    {
        if (FramePixels() is not { } size) return;
        _session.BeginCropEdit();
        if (_cropAspect is { } a) _cropAspect = 1 / a;
        _session.SetCropFrame(CropGuides.Turned(_session.CropFrameNow, size.Width, size.Height));
        _session.CropEditEnded();
        DrawCrop();
    }

    private async void OnTransform(object sender, RoutedEventArgs e)
    {
        EndCompare();
        if (sender is FrameworkElement { Tag: string op }) await _host.TransformAsync(op, [Photo]);
    }

    private async void OnPrevious(object sender, RoutedEventArgs e) => await _host.ApplyPreviousAsync();

    private async void OnSync(object sender, RoutedEventArgs e) => await _host.SyncSettingsAsync();

    private async void OnHistogramTapped(object sender, TappedRoutedEventArgs e)
    {
        ClipButton.IsChecked = ClipButton.IsChecked != true;
        await ShowAsync();
    }

    private void OnInfoClick(object sender, RoutedEventArgs e) =>
        InfoOverlay.Visibility = InfoButton.IsChecked == true && InfoText.Text.Length > 0 ? Visibility.Visible : Visibility.Collapsed;

    private readonly CancellationTokenSource _prefetch = new();

    /// <summary>The next few photos in the direction being flipped are made ready on the engine's disk, one at a time, once the
    /// photo in the viewer has had a moment to itself; they open as a file read.</summary>
    private async Task PrefetchNeighboursAsync()
    {
        try
        {
            foreach (var id in _host.NeighbourIds(Photo))
            {
                await Task.Delay(700, _prefetch.Token);
                while (_previewBusy) await Task.Delay(300, _prefetch.Token);
                await _engine.CallAsync("view", new JsonObject { ["imgid"] = id, ["size"] = EditorSession.ViewSize, ["no_image"] = true });
            }
        }
        catch (Exception e) when (e is OperationCanceledException or EngineException) { }
    }

    /// <summary>The viewer is going away: stop making ready the neighbours.</summary>
    public void StopPrefetch() => _prefetch.Cancel();

    /// <summary>A photo made by a merge has its settings behind a button, to change them and make the merge again.</summary>
    private async Task ShowMergeButtonAsync()
    {
        try
        {
            var r = await _engine.CallAsync("get_merge", new System.Text.Json.Nodes.JsonObject { ["imgid"] = Photo.ImgId });
            if (!r.IsError) MergeSettingsButton.Visibility = Visibility.Visible;
        }
        catch (EngineException) { /* the engine stopped: the window says so */ }
    }

    /// <summary>Move a slider as a hand would (for screenshots and tests of the real UI path).</summary>
    public void MoveSlider(string key, double value)
    {
        if (_sliders.TryGetValue(key, out var s)) s.Slider.Value = value;
    }

    /// <summary>Add a local adjustment with exposure +1.5 and show it (for screenshots).</summary>
    public void ZoomForScreenshot(double steps) => ZoomBy(steps, Scroller.ActualWidth / 2, Scroller.ActualHeight / 2);

    public void AddLocalForScreenshot(bool ellipse)
    {
        if (LocalAdjustment.New(ellipse, _session.Locals) is not { } a) return;
        a.Values["exposure.exposure"] = 1.5;
        ShowTool("Masks");
        _session.Locals.Add(a);
        ShowMask(a);
        RebuildLocals();
        _session.LocalsChanged();
    }

    /// <summary>Paint a brush stroke across the upper part with exposure +1.5 and show it (for screenshots).</summary>
    public void AddBrushForScreenshot()
    {
        if (LocalAdjustment.New(false, _session.Locals, true) is not { } a) return;
        a.Values["exposure.exposure"] = 1.5;
        for (var i = 0; i <= 20; i++) a.Points.Add((0.15 + 0.7 * i / 20, 0.2 + 0.05 * Math.Sin(i / 3.0)));
        ShowTool("Masks");
        _session.Locals.Add(a);
        ShowMask(a);
        RebuildLocals();
        _session.LocalsChanged();
    }

    /// <summary>Clone the upper middle over the lower middle and show the spot (for screenshots).</summary>
    public void AddSpotForScreenshot()
    {
        _session.Spots.Spots.Add(new Spot { TX = 0.5, TY = 0.8, SX = 0.5, SY = 0.15, Radius = 0.18, Algo = "clone" });
        DrawMask();
        _session.LocalsChanged();
    }

    /// <summary>Lift the tone curve's middle and show it (for screenshots).</summary>
    public void LiftCurveForScreenshot()
    {
        _session.Curve.Add(0.5, 0.75);
        CurveEdited();
    }

    /// <summary>One command of the test driver, see MainWindow.Drive.cs.</summary>
    public async Task DoForScreenshotAsync(string[] words)
    {
        double Number(int i) => double.Parse(words[i], System.Globalization.CultureInfo.InvariantCulture);
        switch (words[0])
        {
            case "set": MoveSlider(words[1], Number(2)); break;
            case "mset" when _maskLocal is { } a:
                a.Values[words[1]] = Number(2);
                RebuildLocals();
                _session.LocalsChanged();
                break;
            case "add" when words[1] == "brush": AddBrushForScreenshot(); break;
            case "add" when words[1] == "spot": AddSpotForScreenshot(); break;
            case "add" when words[1] == "luminance": AddRange("luminance"); break;
            case "add": AddLocalForScreenshot(words[1] == "radial"); break;
            case "crop":
                SetCropping(true);
                var shape = words[1].Split(':');
                ChooseShape(words[1], double.Parse(shape[0]) / double.Parse(shape[1]));
                break;
            case "curve":
                _session.Curve.Add(0.25, 0.18);
                _session.Curve.Add(0.75, 0.84);
                CurveEdited();
                break;
            case "reset": await _session.ResetAllAsync(); break;
            case "clipping": ClipButton.IsChecked = ClipButton.IsChecked != true; await ShowAsync(); break;
            case "pick" when _pickingSubject: await PickSubject(Number(1), Number(2)); break;
        }
    }

    public Task UndoNowAsync() => _session.UndoAsync();

    /// <summary>Apply the first preset whose title contains the text (for screenshots).</summary>
    public async Task ApplyPresetByNameAsync(string text)
    {
        var r = await _engine.CallAsync("list_styles", new() { ["limit"] = 2000 });
        var found = Preset.Matching(Preset.ParseList(r.IsError ? null : r.Json?["styles"]), text);
        if (found.Count > 0) await Working(async () => { await _session.ApplyPresetAsync(found[0]); return 0; });
        else StatusText.Text = "no preset matches " + text;
    }

    private void ShowRating() => RatingText.Text = Photo.Stars;

    private static long _lastStep;
    /// <summary>One photo per key press; a held key flips through them, a little slower than the key repeats so renders do not pile up.</summary>
    private async Task StepPhotoAsync(int delta)
    {
        var now = Environment.TickCount64;
        if (now - _lastStep < 140) return;
        _lastStep = now;
        await _session.FlushCommitAsync();
        _host.OpenNeighbor(Photo, delta);
    }

    // -- panel ----------------------------------------------------------
    /// <summary>Click a color on the photo to be shown only that color's sliders.</summary>
    private StackPanel MixerPicker(List<(string Color, FrameworkElement Row)> rows)
    {
        var line = new StackPanel { Orientation = Orientation.Horizontal, Spacing = 8 };
        var pick = new Button { Content = "Pick a color on the photo" };
        ToolTipService.SetToolTip(pick, "Shows only the sliders of the color you click");
        var every = new Button { Content = "All colors", Visibility = Visibility.Collapsed };
        void Show(string? name)
        {
            foreach (var (color, row) in rows) row.Visibility = name is null || color == name ? Visibility.Visible : Visibility.Collapsed;
            every.Visibility = name is null ? Visibility.Collapsed : Visibility.Visible;
        }
        pick.Click += (_, _) =>
        {
            StopPicking();
            _pickRange = (r, g, b) =>
            {
                var name = MixerColor.Of(r, g, b);
                if (name is null) StatusText.Text = "That spot is gray; click something with color";
                Show(name);
            };
            StatusText.Text = "Click a spot on the photo";
        };
        every.Click += (_, _) => Show(null);
        line.Children.Add(pick);
        line.Children.Add(every);
        return line;
    }

    /// <summary>A menu of light sources; choosing one sets Temp and Tint for it.</summary>
    private ComboBox WhiteBalancePresets()
    {
        (string Name, int Kelvin, int Tint)[] presets = [("As shot", 0, 0), ("Daylight", 5500, 0), ("Cloudy", 6500, 0),
            ("Shade", 7500, 0), ("Tungsten", 2850, 0), ("Fluorescent", 3800, 20), ("Flash", 5500, 0)];
        var box = new ComboBox { PlaceholderText = "Preset\u2026", ItemsSource = presets.Select(p => p.Name).ToList(),
                                 HorizontalAlignment = HorizontalAlignment.Stretch };
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(box, "White balance preset");
        box.SelectionChanged += async (_, _) =>
        {
            if (box.SelectedIndex < 0 || _session is null) return;
            var chosen = presets[box.SelectedIndex];
            box.SelectedIndex = -1;      // the sliders say where things stand; the menu only sets them
            await _session.WhiteBalancePresetAsync(chosen.Kelvin, chosen.Tint);
        };
        return box;
    }

    /// <summary>The develop panel that starts open (the screenshot options pick another).</summary>
    public static string InitialSection { get; set; } = "basic";

    private void BuildPanel()
    {
        foreach (var section in DevelopTable.Sections)
        {
            var inner = new StackPanel { Spacing = 6, Margin = PopoutSections.ContainsKey(section.Id) ? new Thickness(0, 4, 0, 6) : new Thickness(8, 4, 8, 6) };
            var mixer = section.Id == "hsl" ? new List<(string Color, FrameworkElement Row)>() : null;
            if (mixer is not null) inner.Children.Add(MixerPicker(mixer));
            foreach (var group in section.Groups)
            {
                if (group.Title is not null)
                    inner.Children.Add(new TextBlock
                    {
                        Text = group.Title, Style = (Style)Application.Current.Resources["BodyStrongTextBlockStyle"],
                        Foreground = (Brush)Application.Current.Resources["TextFillColorSecondaryBrush"],
                    });
                if (group.Title == "White balance")
                {
                    var line = new Grid { ColumnSpacing = 6 };
                    line.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
                    line.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
                    Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(WbButton, "White balance eyedropper");
                    ToolTipService.SetToolTip(WbButton, "White balance eyedropper (W): click something that should be gray or white");
                    WbButton.Click += OnPickWhiteBalance;
                    Grid.SetColumn(WbButton, 1);
                    line.Children.Add(WhiteBalancePresets());
                    line.Children.Add(WbButton);
                    inner.Children.Add(line);
                }
                if (group.Title == "Noise reduction" && DenoiseRun.IsRaw(Photo.Path))
                {
                    var ai = new Button { Content = "AI Denoise…" };
                    ToolTipService.SetToolTip(ai, "Make a clean copy of a grainy photo. Best for photos taken in low light");
                    ai.Click += async (_, _) => await _host.AskDenoiseAsync([Photo]);
                    inner.Children.Add(ai);
                }
                foreach (var p in group.Params)
                {
                    var control = SliderRow(p);
                    inner.Children.Add(control);
                    mixer?.Add((p.Label, (FrameworkElement)control));
                }
            }
            var dot = new TextBlock
            {
                Text = "●", Visibility = Visibility.Collapsed, VerticalAlignment = VerticalAlignment.Center,
                Foreground = (Brush)Application.Current.Resources["AccentFillColorDefaultBrush"],
            };
            ToolTipService.SetToolTip(dot, "This section has edits");
            _dots[section.Id] = dot;
            if (PopoutSections.TryGetValue(section.Id, out var popTitle)) { _tools.Add((popTitle, inner)); continue; }
            var header = new StackPanel { Orientation = Orientation.Horizontal, Spacing = 8 };
            header.Children.Add(new TextBlock { Text = section.Title, Style = (Style)Application.Current.Resources["SubtitleTextBlockStyle"], FontSize = 16 });
            header.Children.Add(dot);
            var reset = new Button { Content = new FontIcon { Glyph = "\uE7A7", FontSize = 12 }, Padding = new Thickness(6, 2, 6, 2), Background = new SolidColorBrush(Colors.Transparent), BorderThickness = new Thickness(0) };
            Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(reset, "Reset " + section.Title);
            ToolTipService.SetToolTip(reset, $"Put every {section.Title} setting back to its default");
            var sec = section;
            reset.Click += (_, _) => _session.ApplyValues(sec.Params.ToDictionary(p => p.Key, p => p.Neutral));
            header.Children.Add(reset);
            var expander = new Expander
            {
                Header = header, Content = inner, IsExpanded = section.Id == InitialSection,
                HorizontalAlignment = HorizontalAlignment.Stretch, HorizontalContentAlignment = HorizontalAlignment.Stretch,
            }.AsCard();
            AddSectionChoices(expander, header, section.Id, section.Title);
            Sections.Children.Add(expander);
        }
        BuildCurvePanel();
        BuildLocalPanel();
        BuildSpotPanel();
        BuildToolButtons();
    }

    // -- the tools under the histogram --------------------------------------
    /// <summary>Develop sections that open as a tool in the place of the side panel instead of sitting in it.</summary>
    private static readonly Dictionary<string, string> PopoutSections = new() { ["hsl"] = "Color mixer", ["grading"] = "Color grading" };
    private readonly List<(string Title, UIElement Content)> _tools = [];
    private readonly List<ToolButton> _toolButtons = [];
    private readonly ToolButton CropButton = new("Crop", "Crop and straighten", "C");
    private readonly ToggleButton WbButton = new() { Content = new FontIcon { Glyph = "\uEF3C", FontSize = 16 } };
    private readonly ToggleButton ClipButton = new();       // not shown: a click on the histogram and J turn it on

    private void AddTool(string title, StackPanel inner) => _tools.Add((title, inner));

    private void BuildToolButtons()
    {
        CropButton.Click += OnCropClick;
        var order = new[] { ("Heal", "Heal"), ("Masks", "Masks"), ("Curve", "Tone curve"), ("Color", "Color mixer"), ("Grading", "Color grading") };
        void Add(ToolButton b)
        {
            Grid.SetColumn(b, ToolStrip.ColumnDefinitions.Count);
            ToolStrip.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            ToolStrip.Children.Add(b);
        }
        Add(CropButton);
        foreach (var (name, title) in order)
        {
            if (!_tools.Any(t => t.Title == title)) continue;
            var b = new ToolButton(name, title);
            b.Click += (_, _) => ShowTool(b.IsChecked == true ? title : null);
            _toolButtons.Add(b);
            Add(b);
        }
        // for screenshots: `--section curve|local|spots|hsl|grading` opens that tool
        var start = InitialSection switch { "curve" => "Tone curve", "local" => "Masks", "spots" => "Heal", "hsl" => "Color mixer", "grading" => "Color grading", _ => null };
        if (start is not null && _toolButtons.Any(b => (string?)b.Tag == start)) ShowTool(start);
    }

    private string? _tool;
    private ExtrasMark? _maskMark;      // what Cancel in Masking goes back to

    /// <summary>Show one tool in the place of the edit sliders, so that nothing covers the photo; null brings the sliders back.</summary>
    private void ShowTool(string? title)
    {
        if (_tool != title) StopPicking();
        if (title == "Masks" && _tool != title) _maskMark = _session.MarkExtras();
        _tool = title;
        foreach (var b in _toolButtons) b.IsChecked = (string?)b.Tag == title;
        ToolScroll.Content = null;
        ToolPane.Visibility = title is null ? Visibility.Collapsed : Visibility.Visible;
        Panel.Visibility = title is null ? Visibility.Visible : Visibility.Collapsed;
        ToolCancel.Visibility = title == "Masks" ? Visibility.Visible : Visibility.Collapsed;
        if (_spotTool is not null) _spotTool.IsChecked = title == "Heal";       // opened to place spots: ready for the first click
        if (_removeTool is not null) _removeTool.IsChecked = false;
        if (title is not null)
        {
            if (_session.CropActive) SetCropping(false);
            if (PanelButton.IsChecked != true) TogglePanel();
            ToolTitle.Text = title;
            ToolScroll.Content = _tools.First(t => t.Title == title).Content;
        }
        DrawMask();
    }

    private void OnToolClose(object sender, RoutedEventArgs e) => ShowTool(null);

    private void OnToolCancel(object sender, RoutedEventArgs e)
    {
        if (_maskMark is { } mark) _session.CancelTo(mark);
        ShowTool(null);
    }

    // -- tone curve ------------------------------------------------------
    private Canvas? _curveCanvas;
    private int? _curveGrab;
    private ComboBox _curveChannel = null!;
    private const double CurveSize = 264;

    private void BuildCurvePanel()
    {
        var inner = new StackPanel { Spacing = 8, Margin = new Thickness(0, 8, 0, 10) };
        _curveCanvas = new Canvas
        {
            Width = CurveSize, Height = CurveSize, HorizontalAlignment = HorizontalAlignment.Center,
            Background = new SolidColorBrush(Colors.Transparent), IsTabStop = true,
        };
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(_curveCanvas, "Tone curve");
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetHelpText(_curveCanvas,
            "Drag a point to move it, click to add one, double-click a point to remove it, arrow keys nudge the selected point");
        _curveCanvas.PointerPressed += (_, e) =>
        {
            var (x, y) = CurvePoint(e);
            var c = _session.Curve;
            _curveGrab = c.Nearest(x, y);
            if (_curveGrab is null)
            {
                _curveGrab = c.Add(x, y);
                if (_curveGrab is not null) CurveEdited();
            }
            _curveCanvas.CapturePointer(e.Pointer);
            _curveCanvas.Focus(FocusState.Pointer);
            DrawCurve();
        };
        _curveCanvas.PointerMoved += (_, e) =>
        {
            if (_curveGrab is not { } g || !e.GetCurrentPoint(_curveCanvas).Properties.IsLeftButtonPressed) return;
            var (x, y) = CurvePoint(e);
            _session.Curve.Move(g, x, y);
            CurveEdited();
        };
        _curveCanvas.PointerReleased += (_, e) => _curveCanvas.ReleasePointerCapture(e.Pointer);
        _curveCanvas.DoubleTapped += (_, e) =>
        {
            var p = e.GetPosition(_curveCanvas);
            if (_session.Curve.Nearest(p.X / CurveSize, 1 - p.Y / CurveSize) is { } i)
            {
                _session.Curve.Remove(i);
                _curveGrab = null;
                CurveEdited();
            }
        };
        _curveCanvas.KeyDown += (_, e) =>
        {
            if (_curveGrab is not { } g) return;
            var n = _session.Curve.Nodes[g];
            const double step = 0.01;
            var (dx, dy) = e.Key switch
            {
                VirtualKey.Left => (-step, 0.0), VirtualKey.Right => (step, 0.0),
                VirtualKey.Up => (0.0, step), VirtualKey.Down => (0.0, -step), _ => (0.0, 0.0),
            };
            if (dx == 0 && dy == 0) return;
            _session.Curve.Move(g, n.X + dx, n.Y + dy);
            e.Handled = true;
            CurveEdited();
        };
        _curveChannel = new ComboBox();
        foreach (var n in new[] { "RGB", "Red", "Green", "Blue" }) _curveChannel.Items.Add(n);
        _curveChannel.SelectedIndex = 0;
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(_curveChannel, "Curve channel");
        _curveChannel.SelectionChanged += (_, _) =>
        {
            if (_curveChannel.SelectedIndex < 0) return;
            _session.Channel = _curveChannel.SelectedIndex;
            _curveGrab = null;
            DrawCurve();
        };
        var reset = new Button { Content = "Reset curve" };
        reset.Click += (_, _) => { _session.Curve.Reset(); _curveGrab = null; CurveEdited(); };
        var row = new StackPanel { Orientation = Orientation.Horizontal, Spacing = 8 };
        row.Children.Add(_curveChannel);
        // the end points sit on the edge of the canvas: room around it for the whole of them
        inner.Children.Add(new Border
        {
            Child = _curveCanvas, Padding = new Thickness(8), CornerRadius = new CornerRadius(8), HorizontalAlignment = HorizontalAlignment.Center,
            Background = new SolidColorBrush(Color.FromArgb(255, 33, 33, 36)),
        });
        row.Children.Add(reset);
        inner.Children.Add(row);
        AddTool("Tone curve", inner);
        DrawCurve();
    }

    private (double X, double Y) CurvePoint(PointerRoutedEventArgs e)
    {
        var p = e.GetCurrentPoint(_curveCanvas).Position;
        return (p.X / CurveSize, 1 - p.Y / CurveSize);
    }

    private void CurveEdited()
    {
        DrawCurve();
        _session.CurveChanged();
    }

    private void DrawCurve()
    {
        UpdateToolDots();
        if (_curveCanvas is null) return;
        _curveCanvas.Children.Clear();
        var white = new SolidColorBrush(_session.Channel switch
        {
            1 => Color.FromArgb(255, 255, 90, 90), 2 => Color.FromArgb(255, 100, 230, 100), 3 => Color.FromArgb(255, 115, 150, 255),
            _ => Colors.White,
        });
        if (_hist is { } hist)
        {
            var shown = new[] { (1, hist.Red, Color.FromArgb(70, 242, 51, 51)), (2, hist.Green, Color.FromArgb(70, 51, 204, 77)), (3, hist.Blue, Color.FromArgb(70, 64, 102, 255)) }
                .Where(c => _session.Channel is 0 || _session.Channel == c.Item1).ToList();
            double peak = shown.Max(c => c.Item2[1..255].Max());
            if (peak <= 0) peak = hist.MaxCount;
            foreach (var (_, counts, color) in shown)
            {
                var points = new PointCollection { new Windows.Foundation.Point(0, CurveSize) };
                for (var i = 0; i < 256; i++)
                    points.Add(new Windows.Foundation.Point(i * CurveSize / 255, CurveSize - Math.Min(1.0, counts[i] / peak) * (CurveSize - 4)));
                points.Add(new Windows.Foundation.Point(CurveSize, CurveSize));
                _curveCanvas.Children.Add(new Polygon { Points = points, Fill = new SolidColorBrush(color), IsHitTestVisible = false });
            }
        }
        var grid = new SolidColorBrush(Color.FromArgb(32, 255, 255, 255));
        for (var i = 1; i < 4; i++)
        {
            var at = CurveSize * i / 4;
            _curveCanvas.Children.Add(new Microsoft.UI.Xaml.Shapes.Line { X1 = at, Y1 = 0, X2 = at, Y2 = CurveSize, Stroke = grid, StrokeThickness = 1 });
            _curveCanvas.Children.Add(new Microsoft.UI.Xaml.Shapes.Line { X1 = 0, Y1 = at, X2 = CurveSize, Y2 = at, Stroke = grid, StrokeThickness = 1 });
        }
        _curveCanvas.Children.Add(new Microsoft.UI.Xaml.Shapes.Line
        {
            X1 = 0, Y1 = CurveSize, X2 = CurveSize, Y2 = 0, Stroke = new SolidColorBrush(Color.FromArgb(70, 255, 255, 255)), StrokeThickness = 1,
        });
        var line = new Polyline { Stroke = white, StrokeThickness = 2 };
        foreach (var (x, y) in _session.Curve.Sample()) line.Points.Add(new Windows.Foundation.Point(x * CurveSize, (1 - y) * CurveSize));
        _curveCanvas.Children.Add(line);
        for (var i = 0; i < _session.Curve.Nodes.Count; i++)
        {
            var (x, y) = _session.Curve.Nodes[i];
            var r = i == _curveGrab ? 7 : 5;
            var dot = new Microsoft.UI.Xaml.Shapes.Ellipse
            {
                Width = 2 * r, Height = 2 * r, Fill = (Brush)Application.Current.Resources["AccentFillColorDefaultBrush"],
                Stroke = white, StrokeThickness = 1.5, IsHitTestVisible = false,
            };
            Canvas.SetLeft(dot, x * CurveSize - r);
            Canvas.SetTop(dot, (1 - y) * CurveSize - r);
            _curveCanvas.Children.Add(dot);
        }
    }

    // -- local adjustments -----------------------------------------------
    private StackPanel? _localCards;

    private void BuildLocalPanel()
    {
        var inner = new StackPanel { Spacing = 10, Margin = new Thickness(0, 8, 0, 10) };
        void Group(string title, params (string Text, string Name, string Tip, Func<Task> Act)[] buttons)
        {
            inner.Children.Add(new TextBlock { Text = title, Style = (Style)Application.Current.Resources["CaptionTextBlockStyle"],
                                               Foreground = (Brush)Application.Current.Resources["TextFillColorSecondaryBrush"] });
            var grid = new Grid { ColumnSpacing = 6, Margin = new Thickness(0, -6, 0, 0) };
            for (var i = 0; i < buttons.Length; i++)
            {
                grid.ColumnDefinitions.Add(new ColumnDefinition());
                var (text, name, tip, act) = buttons[i];
                var b = new Button { Content = text, HorizontalAlignment = HorizontalAlignment.Stretch, Padding = new Thickness(4, 5, 4, 6) };
                Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(b, name);
                ToolTipService.SetToolTip(b, tip);
                b.Click += async (_, _) => await act();
                Grid.SetColumn(b, i);
                grid.Children.Add(b);
            }
            inner.Children.Add(grid);
        }
        static Func<Task> Now(Action act) => () => { act(); return Task.CompletedTask; };
        Group("Find for me",
            ("Subject", "Select subject", "Click the subject and Lighthouse outlines it (runs on this computer)", () => StartSubject()),
            ("Sky", "Select sky", "Lighthouse finds the sky and outlines it (runs on this computer)", () => StartSubject("sky")),
            ("Background", "Select background", "Click the subject; the adjustment applies to everything else", () => StartSubject("background")));
        Group("Draw",
            ("Linear", "Add linear gradient", "Add a mask: linear gradient", Now(() => AddLocal(false))),
            ("Radial", "Add radial", "Add a mask: radial", Now(() => AddLocal(true))),
            ("Brush", "Add brush", "Add a mask: brush", Now(() => AddLocal(false, true))));
        Group("By range",
            ("Luminance", "Add luminance range", "Add a mask: a range of brightness", Now(() => AddRange("luminance"))),
            ("Color", "Add color range", "Add a mask: a range of colors", Now(() => AddRange("color"))));
        _localCards = new StackPanel { Spacing = 10 };
        inner.Children.Add(_localCards);
        AddTool("Masks", inner);
    }

    private int _localsShown;

    private void RebuildLocals()
    {
        if (_localCards is null) return;
        _localCards.Children.Clear();
        foreach (var a in _session.Locals.Where(a => !a.Removed)) _localCards.Children.Add(LocalCard(a));
        // a new mask is added below the others, often past the edge of the panel: bring its sliders into view
        if (_localCards.IsLoaded && _localCards.Children.Count > _localsShown && _localCards.Children[^1] is FrameworkElement added)
            added.Loaded += (_, _) => added.StartBringIntoView(new BringIntoViewOptions { VerticalAlignmentRatio = 0, AnimationDesired = true });
        _localsShown = _localCards.Children.Count;
        if (_maskLocal is null || !_session.Locals.Contains(_maskLocal) || _maskLocal.Removed)
            _maskLocal = _session.Locals.FirstOrDefault(a => !a.Removed);
        DrawMask();
    }

    // -- select subject -----------------------------------------------------
    private bool _pickingSubject;
    private string _sessionSaid = "";
    private readonly DispatcherTimer _statusFade = new() { Interval = TimeSpan.FromSeconds(8) };

    private bool Picking => _pickingSubject || _pickRange is not null || WbButton.IsChecked == true;

    /// <summary>The line over the photo: a hint stays until the photo is clicked, work until it is done, news for a while.</summary>
    private void ShowStatus()
    {
        var text = StatusText.Text;
        StatusPill.Visibility = text.Length > 0 ? Visibility.Visible : Visibility.Collapsed;
        StatusCancel.Visibility = Picking ? Visibility.Visible : Visibility.Collapsed;
        _statusFade.Stop();
        if (text.Length > 0 && !Picking && !text.EndsWith('\u2026')) _statusFade.Start();
    }

    private void OnStatusCancel(object sender, RoutedEventArgs e) => StopPicking();

    /// <summary>Forget a click on the photo that a button asked for: another tool, another mask or Esc calls it off. True when there was one.</summary>
    private bool StopPicking()
    {
        if (!Picking) return false;
        _pickingSubject = false;
        HoverOff();
        _pickRange = null;
        WbButton.IsChecked = false;
        _combineInto = null;
        StatusText.Text = "";
        return true;
    }

    private (double X, double Y) _pickedAt;
    private Action<byte, byte, byte>? _pickRange;      // the next click on the photo gives a range its color

    private async Task PickRange(double fx, double fy)
    {
        var take = _pickRange;
        _pickRange = null;
        _pickedAt = (fx, fy);
        if (take is null || await PhotoPixelsAsync(640) is not { } px) return;
        int x = Math.Clamp((int)(fx * px.Width), 1, px.Width - 2), y = Math.Clamp((int)(fy * px.Height), 1, px.Height - 2);
        var sum = new int[3];
        for (var dy = -1; dy <= 1; dy++)
            for (var dx = -1; dx <= 1; dx++)
                for (var c = 0; c < 3; c++) sum[c] += px.Rgb[3 * ((y + dy) * px.Width + x + dx) + c];
        StatusText.Text = "";
        take((byte)(sum[0] / 9), (byte)(sum[1] / 9), (byte)(sum[2] / 9));
    }
    private bool _subjectBusy;
    // "subject", "sky" (found from the picture, no click) or "background" (the subject's outline, inverted)
    private string _subjectMode = "subject";

    private async Task StartSubject(string mode = "subject", (LocalAdjustment, string)? into = null, Dictionary<string, double>? values = null)
    {
        if (_subjectBusy) return;
        _subjectMode = mode;
        _combineInto = into;
        _subjectValues = values;
        _subjectBusy = true;
        try
        {
            if (mode == "depth")        // a model of its own: nothing else needs to be there
            {
                if (await DepthModelReady()) ArmSubject();
                return;
            }
            var r = await _engine.CallAsync("list_ai_models");
            if (r.IsError) { StatusText.Text = "Subject selection is not available in this engine"; return; }
            if (LocalAdjustment.MaskModel(JsonNode.Parse(r.Text)) is not { } m) { StatusText.Text = "This engine has no subject selection model"; return; }
            if (!m.Downloaded)
            {
                var ask = new ContentDialog
                {
                    Title = "Download the subject selection model?", XamlRoot = XamlRoot, PrimaryButtonText = "Download", CloseButtonText = "Not now",
                    DefaultButton = ContentDialogButton.Primary,
                    Content = new TextBlock
                    {
                        TextWrapping = TextWrapping.Wrap,
                        Text = "Lighthouse finds the subject on this computer; nothing about your photos is sent anywhere. It needs model files (about 500 MB) downloaded once, from GitHub and Hugging Face.",
                    },
                };
                if (await ask.ShowInTurnAsync() != ContentDialogResult.Primary) return;
                StatusText.Text = "Downloading the model\u2026 this takes a minute";
                var d = await Working(() => _engine.CallAsync("download_ai_model", new JsonObject { ["model"] = m.Id }));
                if (d.IsError) { StatusText.Text = "Could not download the model: " + d.Text; return; }
            }
            if (mode == "sky") { _subjectBusy = false; await PickSubject(0.5, 0); return; }     // the engine finds the sky itself
            ArmSubject();
        }
        finally { _subjectBusy = false; }
    }

    private void ArmSubject()
    {
        // the slow part looks at the whole photo: it starts now, not with the click
        if (_subjectMode != "depth") _ = _engine.CallAsync("segment", new JsonObject { ["imgid"] = Photo.ImgId, ["prepare"] = true });
        WbButton.IsChecked = false;
        _pickRange = null;
        _pickingSubject = true;
        StatusText.Text = _subjectMode switch
        {
            "subject" => "Click the subject",
            "depth" => "Click what should stay sharp",
            _ => "Click the subject to keep out of the selection",
        };
    }

    /// <summary>Whether the depth model is here, offering to download it when it is not.</summary>
    private async Task<bool> DepthModelReady()
    {
        var r = await _engine.CallAsync("segment", new JsonObject { ["imgid"] = Photo.ImgId, ["target"] = "depth", ["prepare"] = true });
        if (r.IsError) { StatusText.Text = "Depth blur is not available in this engine"; return false; }
        if (JsonNode.Parse(r.Text)?["ready"]?.GetValue<bool>() == true) return true;
        var ask = new ContentDialog
        {
            Title = "Download the depth model?", XamlRoot = XamlRoot, PrimaryButtonText = "Download", CloseButtonText = "Not now",
            DefaultButton = ContentDialogButton.Primary,
            Content = new TextBlock
            {
                TextWrapping = TextWrapping.Wrap,
                Text = "Lighthouse works out how far away things are on this computer; nothing about your photos is sent anywhere. It needs a model (99 MB) downloaded once, from Hugging Face.",
            },
        };
        if (await ask.ShowInTurnAsync() != ContentDialogResult.Primary) return false;
        StatusText.Text = "Downloading the model\u2026 this takes a minute";
        var d = await Working(() => _engine.CallAsync("download_ai_model", new JsonObject { ["model"] = "lighthouse-depth" }));
        if (d.IsError) StatusText.Text = "Could not download the model: " + d.Text;
        return !d.IsError;
    }

    private Dictionary<string, double>? _subjectValues;      // what an adaptive preset gives the new mask

    // what a click would select, shown as the pointer moves
    private JsonArray? _hoverNodes;
    private Windows.Foundation.Point? _hoverAt;     // fractions of the image
    private bool _hoverAsking;

    private void HoverSubject(Windows.Foundation.Point view)
    {
        if (!_pickingSubject || _subjectMode == "depth" || _pixelWidth <= 0) return;
        var r = MaskRect();
        var inside = view.X >= r.X && view.X <= r.X + r.W && view.Y >= r.Y && view.Y <= r.Y + r.H;
        _hoverAt = inside ? new((view.X - r.X) / r.W, (view.Y - r.Y) / r.H) : null;
        if (!inside) { if (_hoverNodes is not null) { _hoverNodes = null; DrawMask(); } return; }
        if (!_hoverAsking) _ = AskHover();
    }

    private async Task AskHover()
    {
        _hoverAsking = true;
        try
        {
            while (_pickingSubject && _hoverAt is { } at)
            {
                await Task.Delay(80);       // a moment's rest before asking what is under the pointer
                if (!_pickingSubject || _hoverAt is not { } now) break;
                var r = await _engine.CallAsync("segment", new JsonObject
                {
                    ["imgid"] = Photo.ImgId, ["target"] = "hover",
                    ["points"] = new JsonArray(new JsonObject { ["x"] = now.X, ["y"] = now.Y }),
                });
                if (!_pickingSubject || _hoverAt is null) break;
                var found = r.IsError ? null : JsonNode.Parse(r.Text);
                // most of the frame is not a thing someone is pointing at
                _hoverNodes = found?["area"]?.GetValue<double>() < 0.5 ? found?["shape"]?["nodes"]?.DeepClone() as JsonArray : null;
                DrawMask();
                if (_hoverAt == now) break;     // else the pointer moved on while the engine looked
            }
        }
        finally { _hoverAsking = false; }
    }

    private void HoverOff()
    {
        _hoverAt = null;
        if (_hoverNodes is null) return;
        _hoverNodes = null;
        DrawMask();
    }

    private void DrawHover()
    {
        if (!_pickingSubject || _hoverNodes is not { Count: >= 3 } nodes || _pixelWidth <= 0) return;
        var r = MaskRect();
        Windows.Foundation.Point At(JsonNode? n, int i) => new(r.X + n![i]!.GetValue<double>() * r.W, r.Y + n[i + 1]!.GetValue<double>() * r.H);
        var figure = new PathFigure { StartPoint = At(nodes[0], 0), IsClosed = true };
        for (var i = 0; i < nodes.Count; i++)
        {
            var next = nodes[(i + 1) % nodes.Count];
            figure.Segments.Add(new BezierSegment { Point1 = At(nodes[i], 4), Point2 = At(next, 2), Point3 = At(next, 0) });
        }
        var shape = new PathGeometry();
        shape.Figures.Add(figure);
        MaskCanvas.Children.Add(new Microsoft.UI.Xaml.Shapes.Path
        {
            Data = shape, StrokeThickness = 1.5, Stroke = new SolidColorBrush(Microsoft.UI.Colors.White),
            Fill = new SolidColorBrush(Windows.UI.Color.FromArgb(64, 255, 51, 51)),
        });
    }

    private async Task PickSubject(double fx, double fy)
    {
        _pickingSubject = false;
        HoverOff();
        var mode = _subjectMode;
        StatusText.Text = mode switch { "sky" => "Finding the sky\u2026", "depth" => "Measuring the depth\u2026", _ => "Finding the subject\u2026" };
        var args = new JsonObject { ["imgid"] = Photo.ImgId };
        if (mode == "sky") args["target"] = "sky";
        else args["points"] = new JsonArray(new JsonObject { ["x"] = fx, ["y"] = fy });
        if (mode == "depth") args["target"] = "depth";
        var r = await Working(() => _engine.CallAsync("segment", args));
        if (r.IsError) { StatusText.Text = (mode == "depth" ? "Could not blur by depth: " : $"Could not select the {mode}: ") + r.Text; return; }
        var found = JsonNode.Parse(r.Text);
        var shape = found?["matte"]?.GetValue<string>() is { } matte ? new JsonObject { ["type"] = "raster", ["matte"] = matte } : found?["shape"];
        if (_combineInto is { } target && _session.Locals.Contains(target.Mask) && !target.Mask.Removed)
        {
            _combineInto = null;
            StatusText.Text = "";
            if (LocalAdjustment.Subject(shape, []) is { } part) CombineMask(target.Mask, target.Op, part);
            return;
        }
        if (LocalAdjustment.Subject(shape, _session.Locals) is not { } a)
        { StatusText.Text = "All six local adjustments are used; remove one first"; return; }
        a.Invert = mode == "background";
        foreach (var (key, v) in _subjectValues ?? []) a.Set(key, v);
        LocalAdjustment.Put(_session.Locals, a);
        // depth blur: what is farther still gets a stronger blur of its own
        if (found?["far"]?.GetValue<string>() is { } far
            && LocalAdjustment.Subject(new JsonObject { ["type"] = "raster", ["matte"] = far }, _session.Locals) is { } b)
        {
            b.Set("blurs.radius", LocalAdjustment.DepthFarRadius);
            LocalAdjustment.Put(_session.Locals, b);
        }
        ShowMask(a);
        StatusText.Text = "";
        RebuildLocals();
        _session.LocalsChanged();
    }

    /// <summary>The picture on screen as a small RGB copy, for choosing where AI Remove copies from; null when it is not shown yet.</summary>
    private async Task<AiRemove.Pixels?> PhotoPixelsAsync(int longEdge = 320)
    {
        if (_lastPng is null) return null;
        try
        {
            using var stream = new Windows.Storage.Streams.InMemoryRandomAccessStream();
            await stream.WriteAsync(_lastPng.AsBuffer());
            stream.Seek(0);
            var decoder = await Windows.Graphics.Imaging.BitmapDecoder.CreateAsync(stream);
            var k = Math.Min(1.0, (double)longEdge / Math.Max(decoder.PixelWidth, decoder.PixelHeight));
            var w = Math.Max((int)(decoder.PixelWidth * k), 1);
            var h = Math.Max((int)(decoder.PixelHeight * k), 1);
            var data = await decoder.GetPixelDataAsync(Windows.Graphics.Imaging.BitmapPixelFormat.Bgra8, Windows.Graphics.Imaging.BitmapAlphaMode.Ignore,
                new Windows.Graphics.Imaging.BitmapTransform { ScaledWidth = (uint)w, ScaledHeight = (uint)h, InterpolationMode = Windows.Graphics.Imaging.BitmapInterpolationMode.Linear },
                Windows.Graphics.Imaging.ExifOrientationMode.IgnoreExifOrientation, Windows.Graphics.Imaging.ColorManagementMode.DoNotColorManage);
            var bgra = data.DetachPixelData();
            var rgb = new byte[w * h * 3];
            for (var i = 0; i < w * h; i++) { rgb[3 * i] = bgra[4 * i + 2]; rgb[3 * i + 1] = bgra[4 * i + 1]; rgb[3 * i + 2] = bgra[4 * i]; }
            return new AiRemove.Pixels(w, h, rgb);
        }
        catch (Exception) { return null; }       // without the picture the source is simply beside the object
    }

    // -- paint to remove ------------------------------------------------
    private Microsoft.UI.Xaml.Controls.Primitives.ToggleButton? _removeTool;
    private LocalAdjustment? _removalBrush;         // paints the stroke that is turned into heal spots, in place of a mask

    private LocalAdjustment? Removal
    {
        get
        {
            if (_removeTool?.IsChecked != true || _tool != "Heal" || _session.CropActive) return null;
            _removalBrush ??= new LocalAdjustment(0, false, brush: true) { Hardness = 0.8 };
            _removalBrush.BrushSize = _session.Spots.Radius;          // the spot size is the brush's
            return _removalBrush;
        }
    }

    /// <summary>The stroke was let go: heal over what it covered. One undo step; the spots stay editable.</summary>
    private async Task RemovePaintedAsync(LocalAdjustment brush)
    {
        var strokes = brush.Strokes();
        if (strokes.Count == 0) return;
        var radius = brush.StrokeBrush(0).Size;
        _removalBrush = null;
        if (_removeAi?.IsChecked == true) { DrawMask(); await FillPaintedAsync(strokes, radius); return; }
        var pixels = await PhotoPixelsAsync();
        var found = AiRemove.PlanPainted(strokes, radius, _pixelHeight > 0 ? (double)_pixelWidth / _pixelHeight : 1.5, pixels);
        if (found.Count == 0 || found.Count > SpotSet.MaxSpots - _session.Spots.Spots.Count)
        {
            StatusText.Text = found.Count == 0 ? "That is too much to remove at once; paint a smaller area" : "There are too many spots; remove some first";
            DrawMask();
            return;
        }
        _session.Spots.Spots.AddRange(found);
        _session.Spots.Selected = -1;
        StatusText.Text = "";
        ShowSpot();
        DrawMask();
        _session.LocalsChanged();
    }

    private CheckBox? _removeAi;
    private bool _filling;

    private async Task FillPaintedAsync(List<List<(double X, double Y)>> strokes, double radius)
    {
        if (_filling) { StatusText.Text = "Still filling in the last one"; return; }
        _filling = true;
        var session = _session;
        try
        {
            JsonArray Lines() => new(strokes.Select(l => (JsonNode)new JsonArray(l.Select(q => (JsonNode)new JsonArray(q.X, q.Y)).ToArray())).ToArray());
            StatusText.Text = "Filling in what you painted\u2026";
            var error = await Working(() => session.FillAsync(Lines(), radius));
            if (error?.Contains("not downloaded") == true)
            {
                var ask = new ContentDialog
                {
                    Title = "Download the fill model?", XamlRoot = XamlRoot, PrimaryButtonText = "Download", CloseButtonText = "Not now",
                    DefaultButton = ContentDialogButton.Primary,
                    Content = new TextBlock
                    {
                        TextWrapping = TextWrapping.Wrap,
                        Text = "Lighthouse fills in what you remove on this computer; nothing about your photos is sent anywhere. It needs a model (208 MB) downloaded once, from Hugging Face.",
                    },
                };
                if (await ask.ShowInTurnAsync() != ContentDialogResult.Primary) { StatusText.Text = ""; return; }
                StatusText.Text = "Downloading the model\u2026 this takes a minute";
                var d = await Working(() => _engine.CallAsync("download_ai_model", new JsonObject { ["model"] = "lighthouse-inpaint" }));
                if (d.IsError) { StatusText.Text = "Could not download the model: " + d.Text; return; }
                StatusText.Text = "Filling in what you painted\u2026";
                error = await Working(() => session.FillAsync(Lines(), radius));
            }
            StatusText.Text = error is null ? "" : "Could not fill that in: " + error;
            DrawMask();
        }
        finally { _filling = false; }
    }

    private void AddRange(string type)
    {
        if (LocalAdjustment.New(false, _session.Locals) is not { } a) return;
        a.Range = LocalAdjustment.RangeSpec.New(type);
        LocalAdjustment.Put(_session.Locals, a);
        RebuildLocals();
        _session.LocalsChanged();
    }

    private void AddLocal(bool ellipse, bool brush = false)
    {
        EndCompare();
        StopPicking();
        if (LocalAdjustment.New(ellipse, _session.Locals, brush) is not { } a) return;
        LocalAdjustment.Put(_session.Locals, a);
        ShowMask(a);
        RebuildLocals();
        _session.LocalsChanged();
    }

    // -- spot removal -----------------------------------------------------
    private Microsoft.UI.Xaml.Controls.Primitives.ToggleButton? _spotTool;
    private TextBlock? _spotCount;
    private (int Index, bool Source, Spot Start, double X, double Y)? _spotGrab;
    private Slider? _spotSize;
    private Button? _spotRemove, _spotClear;
    private readonly Dictionary<string, RadioButton> _spotAlgos = [];
    private bool _spotSync;             // the panel is being set to show the selected spot

    private bool PlacingSpots => _spotTool?.IsChecked == true;

    private void BuildSpotPanel()
    {
        var inner = new StackPanel { Spacing = 10, Margin = new Thickness(0, 8, 0, 10) };
        _spotTool = new Microsoft.UI.Xaml.Controls.Primitives.ToggleButton { Content = "Place spots on the photo", HorizontalAlignment = HorizontalAlignment.Stretch };
        ToolTipService.SetToolTip(_spotTool, "Click a blemish to remove it. Drag a spot to move it, or its dashed circle to choose what it copies");
        _spotTool.Click += (_, _) => { if (_spotTool.IsChecked == true && _removeTool is not null) _removeTool.IsChecked = false; EndCompare(); DrawMask(); };
        inner.Children.Add(_spotTool);
        var modes = new StackPanel { Orientation = Orientation.Horizontal, Spacing = 8 };
        foreach (var (algo, text) in new[] { ("heal", "Heal"), ("clone", "Clone") })
        {
            var rb = new RadioButton { Content = text, GroupName = "spotAlgo", IsChecked = algo == "heal" };
            _spotAlgos[algo] = rb;
            rb.Checked += (_, _) => { if (!_spotSync && _session.Spots.Change(algo: algo)) _session.LocalsChanged(); };
            modes.Children.Add(rb);
        }
        inner.Children.Add(modes);
        var eye = new Button { Content = "Fix red or pet eye", HorizontalAlignment = HorizontalAlignment.Stretch };
        ToolTipService.SetToolTip(eye, "Click the glowing pupil. Spot size sets how big an area is fixed");
        eye.Click += (_, _) =>
        {
            EndCompare();
            _spotTool.IsChecked = false;
            StopPicking();
            _pickRange = (r, g, b) =>
            {
                if (LocalAdjustment.Eye(_session.Locals, _pickedAt.X, _pickedAt.Y, _session.Spots.Radius * 1.2, r, g, b) is not { } a)
                {
                    StatusText.Text = "All the masks are in use; remove one in Masks first";
                    return;
                }
                LocalAdjustment.Put(_session.Locals, a);
                _maskLocal = a;
                RebuildLocals();
                _session.LocalsChanged();
                StatusText.Text = "Eye fixed. It is in Masks, to adjust or remove";
            };
            StatusText.Text = "Click a spot on the photo";
        };
        inner.Children.Add(eye);
        var dust = new CheckBox { Content = "Make dust easy to see" };
        ToolTipService.SetToolTip(dust, "Shows edges only, white on black, so faint sensor spots stand out");
        dust.Click += (_, _) => { _session.ShowDust = dust.IsChecked == true; _session.Redraw(); };
        inner.Children.Add(dust);
        var find = new Button { Content = "Find dust", HorizontalAlignment = HorizontalAlignment.Stretch };
        ToolTipService.SetToolTip(find, "Look for sensor dust on skies and other smooth areas and heal it");
        find.Click += async (_, _) =>
        {
            find.IsEnabled = false;
            StatusText.Text = "Looking for dust…";
            try
            {
                var (n, error) = await _session.FindDustAsync();
                StatusText.Text = error ?? (n > 0 ? $"{n} dust spot{(n == 1 ? "" : "s")} healed" : "No dust found");
                if (n > 0) DrawMask();
            }
            catch (EngineException ex) { StatusText.Text = ex.Message; }
            find.IsEnabled = true;
        };
        inner.Children.Add(find);
        _removeTool = new Microsoft.UI.Xaml.Controls.Primitives.ToggleButton { Content = "Paint to remove", HorizontalAlignment = HorizontalAlignment.Stretch };
        ToolTipService.SetToolTip(_removeTool, "Paint over an object and it is healed away when you let go. Spot size is the brush size");
        _removeTool.Click += (_, _) => { if (_removeTool.IsChecked == true) { _spotTool.IsChecked = false; EndCompare(); } _removalBrush = null; DrawMask(); };
        inner.Children.Add(_removeTool);
        _removeAi = new CheckBox { Content = "Fill with AI" };
        ToolTipService.SetToolTip(_removeAi, "What you paint is filled in with new detail, made on this computer. For things that cannot be covered by copying another part of the photo");
        inner.Children.Add(_removeAi);
        var size = (StackPanel)LocalRow("Spot size", 1, 20, 1, SpotSet.DefaultRadius * 100, v => _session.Spots.Change(radius: v / 100), 0, "%");
        _spotSize = (Slider)size.Children[1];
        inner.Children.Add(size);
        _spotCount = new TextBlock { Foreground = (Brush)Application.Current.Resources["TextFillColorSecondaryBrush"] };
        inner.Children.Add(_spotCount);
        _spotRemove = new Button { Content = "Remove this spot", HorizontalAlignment = HorizontalAlignment.Stretch, IsEnabled = false };
        ToolTipService.SetToolTip(_spotRemove, "Remove the orange spot (Delete)");
        _spotRemove.Click += (_, _) => RemoveSpot();
        inner.Children.Add(_spotRemove);
        var clear = _spotClear = new Button { Content = "Remove all spots", HorizontalAlignment = HorizontalAlignment.Stretch };
        clear.Click += (_, _) => { _session.Spots.Spots.Clear(); DrawMask(); _session.LocalsChanged(); };
        inner.Children.Add(clear);
        AddTool("Heal", inner);
    }

    private void RemoveSpot()
    {
        if (!_session.Spots.RemoveSelected()) return;
        DrawMask();
        _session.LocalsChanged();
    }

    /// <summary>Size and kind show the selected spot's own.</summary>
    private void ShowSpot()
    {
        if (_spotCount is not null)       // also while painting to remove, when the circles are not drawn
            _spotCount.Text = _session.Spots.Spots.Count == 0 ? "No spots yet." : $"{_session.Spots.Spots.Count} spot{(_session.Spots.Spots.Count == 1 ? "" : "s")}";
        if (_spotRemove is not null) _spotRemove.IsEnabled = _session.Spots.Current is not null;
        if (_spotClear is not null) _spotClear.IsEnabled = _session.Spots.Spots.Count > 0;
        if (_session.Spots.Current is not { } s) return;
        _spotSync = true;
        if (_spotSize is not null) _spotSize.Value = s.Radius * 100;
        if (_spotAlgos.TryGetValue(s.Algo, out var rb)) rb.IsChecked = true;
        _spotSync = false;
    }

    private void DrawSpots(MaskGeometry.Rect r)
    {
        var unit = Math.Min(r.W, r.H);
        var white = new SolidColorBrush(Colors.White);
        var shade = new SolidColorBrush(Color.FromArgb(140, 0, 0, 0));
        var orange = new SolidColorBrush(Color.FromArgb(255, 255, 128, 38));
        foreach (var sp in _session.Spots.Spots)
        {
            var chosen = ReferenceEquals(sp, _session.Spots.Current);
            double tx = r.X + sp.TX * r.W, ty = r.Y + sp.TY * r.H, sx = r.X + sp.SX * r.W, sy = r.Y + sp.SY * r.H;
            var rad = Math.Max(sp.Radius * unit, 3);
            MaskCanvas.Children.Add(new Microsoft.UI.Xaml.Shapes.Line { X1 = tx, Y1 = ty, X2 = sx, Y2 = sy, Stroke = white, StrokeThickness = 1, Opacity = 0.6 });
            foreach (var (cx, cy, dashed) in new[] { (tx, ty, false), (sx, sy, true) })
            {
                var back = new Microsoft.UI.Xaml.Shapes.Ellipse { Width = rad * 2, Height = rad * 2, Stroke = shade, StrokeThickness = 4 };
                var ring = new Microsoft.UI.Xaml.Shapes.Ellipse { Width = rad * 2, Height = rad * 2, Stroke = chosen && !dashed ? orange : white, StrokeThickness = chosen && !dashed ? 2.5 : 1.5 };
                if (dashed) ring.StrokeDashArray = [4, 3];
                foreach (var el in new[] { back, ring })
                {
                    Canvas.SetLeft(el, cx - rad);
                    Canvas.SetTop(el, cy - rad);
                    MaskCanvas.Children.Add(el);
                }
            }
        }
        ShowSpot();
    }

    private bool _peeking, _maskSliderHeld;      // the red is away while a slider is moved, to show what the slider does
    private DispatcherTimer? _peek;

    /// <summary>Take the red off the photo until no slider has moved for a moment and none is held.</summary>
    private void PeekMask()
    {
        if (_peek is null)
        {
            _peek = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(700) };
            _peek.Tick += (_, _) => { if (_maskSliderHeld) return; _peek.Stop(); _peeking = false; DrawMask(); };
        }
        _peek.Stop();
        _peek.Start();
        if (_peeking) return;
        _peeking = true;
        DrawMask();
    }

    private UIElement LocalRow(string label, double lo, double hi, double step, double value, Action<double> set,
                               int decimals = 0, string unit = "", string? key = null, bool hidesRed = false)
    {
        var shown = new TextBlock { HorizontalAlignment = HorizontalAlignment.Right,
                                    Foreground = (Brush)Application.Current.Resources["TextFillColorSecondaryBrush"] };
        string Text(double v) => v.ToString("F" + decimals, System.Globalization.CultureInfo.InvariantCulture) + unit;
        shown.Text = Text(value);
        var head = new Grid();
        head.Children.Add(new TextBlock { Text = label });
        head.Children.Add(shown);
        var slider = new Slider { Minimum = lo, Maximum = hi, StepFrequency = step, Value = value, IsThumbToolTipEnabled = false };
        ShowColors(slider, key, Math.Max(lo, 0));
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(slider, label);
        slider.ValueChanged += (_, e) => { shown.Text = Text(e.NewValue); if (_spotSync) return; set(e.NewValue); _session.LocalsChanged(); if (hidesRed) PeekMask(); DrawMask(); };
        if (hidesRed)
        {
            slider.AddHandler(PointerPressedEvent, new PointerEventHandler((_, _) => _maskSliderHeld = true), true);
            slider.AddHandler(PointerReleasedEvent, new PointerEventHandler((_, _) => _maskSliderHeld = false), true);
            slider.AddHandler(PointerCaptureLostEvent, new PointerEventHandler((_, _) => _maskSliderHeld = false), true);
            slider.Unloaded += (_, _) => _maskSliderHeld = false;
        }
        var row = new StackPanel { Spacing = 2 };
        row.Children.Add(head);
        row.Children.Add(slider);
        return row;
    }

    private UIElement LocalCard(LocalAdjustment a)
    {
        var card = new StackPanel { Spacing = 10, Padding = new Thickness(10) };
        card.AddHandler(UIElement.PointerPressedEvent, new PointerEventHandler((_, _) => { if (!ReferenceEquals(_maskLocal, a)) ShowMask(a); }), true);   // the card you touch is the mask drawn
        var title = a.Title;
        var head = new Grid();
        head.Children.Add(new TextBlock { Text = title, Style = (Style)Application.Current.Resources["BodyStrongTextBlockStyle"], VerticalAlignment = VerticalAlignment.Center });
        var remove = new Button { Content = new SymbolIcon(Symbol.Delete) };
        ToolTipService.SetToolTip(remove, "Remove this adjustment");
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(remove, "Remove " + title);
        remove.Click += (_, _) => { a.Removed = true; RebuildLocals(); _session.LocalsChanged(); };
        var twin = new Button { Content = new SymbolIcon(Symbol.Copy), IsEnabled = _session.Locals.Count(x => !x.Removed) < LocalAdjustment.MaxCount };
        ToolTipService.SetToolTip(twin, "Duplicate this mask and its sliders");
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(twin, "Duplicate " + title);
        twin.Click += (_, _) =>
        {
            if (a.Duplicate(_session.Locals) is not { } made) return;
            LocalAdjustment.Put(_session.Locals, made);
            ShowMask(made);
            RebuildLocals();
            _session.LocalsChanged();
        };
        head.Children.Add(new StackPanel { Orientation = Orientation.Horizontal, Spacing = 6, HorizontalAlignment = HorizontalAlignment.Right,
                                           Children = { twin, remove } });
        card.Children.Add(head);
        if (a.Range is not null)
        {
            RangeRows(card, a, () => a.Range!, r => a.Range = r);
        }
        else if (a.Raster)
        {
            card.Children.Add(new TextBlock
            {
                Text = "What was selected, down to the pixel. Red on the photo, except while you move a slider. Invert adjusts everything else.",
                TextWrapping = TextWrapping.Wrap, Foreground = (Brush)Application.Current.Resources["TextFillColorSecondaryBrush"],
            });
        }
        else if (a.Path)
        {
            card.Children.Add(new TextBlock
            {
                Text = "The outline of the subject you clicked. Mask strength softens it; Invert adjusts everything else.",
                TextWrapping = TextWrapping.Wrap, Foreground = (Brush)Application.Current.Resources["TextFillColorSecondaryBrush"],
            });
        }
        else if (a.Brush)
        {
            card.Children.Add(new TextBlock
            {
                Text = a.Points.Count == 0 ? "Paint on the photo with the mouse. Hold Alt to take away from the mask." : "Each press paints a new stroke. Hold Alt to take away from the mask.",
                TextWrapping = TextWrapping.Wrap, Foreground = (Brush)Application.Current.Resources["TextFillColorSecondaryBrush"],
            });
            card.Children.Add(LocalRow("Brush size", 1, 50, 1, a.BrushSize * 100, v => a.BrushSize = v / 100, 0, "%"));
            card.Children.Add(LocalRow("Hardness", 0, 100, 1, a.Hardness * 100, v => a.Hardness = v / 100, 0, "%"));
            card.Children.Add(LocalRow("Flow", 0, 100, 1, a.Flow * 100, v => a.Flow = v / 100, 0, "%"));
            var strengthen = new CheckBox { Content = "Strengthen mask by overlapping", IsChecked = a.Strengthen };
            ToolTipService.SetToolTip(strengthen, "Strokes that overlap add up; off, the strongest one counts");
            strengthen.Click += (_, _) => { a.Strengthen = strengthen.IsChecked == true; _session.LocalsChanged(); };
            card.Children.Add(strengthen);
            var clear = new Button { Content = "Clear the strokes" };
            clear.Click += (_, _) => { a.ClearStrokes(); RebuildLocals(); _session.LocalsChanged(); };
            card.Children.Add(clear);
        }
        // the adjustments come before the numbers of the shape, which is mostly set on the photo itself; a brush and a range
        // have to be described first
        void Heading(string text) => card.Children.Add(new TextBlock { Text = text, Style = (Style)Application.Current.Resources["BodyStrongTextBlockStyle"],
                                                                       Foreground = (Brush)Application.Current.Resources["TextFillColorSecondaryBrush"] });
        if (MaskGeometry.Unplaced(a))
            card.Children.Add(new TextBlock { Text = "Drag across the photo to place it.", TextWrapping = TextWrapping.Wrap,
                                              Foreground = (Brush)Application.Current.Resources["TextFillColorSecondaryBrush"] });
        if (a.Brush || a.Range is not null) Heading("Adjust");
        foreach (var p in LocalAdjustment.Sliders.Where(p => !LocalAdjustment.Partners.Contains(p.Key)))
            card.Children.Add(LocalRow(LocalAdjustment.Labels[p.Key], p.Lo, p.Hi, p.Step, a.Value(p.Key),
                                       v => a.Set(p.Key, v), p.Decimals, p.Unit, p.Key, hidesRed: true));
        Heading("Mask");
        if (!a.Brush && !a.Path && !a.Raster && a.Range is null)
        {
            card.Children.Add(LocalRow(a.Ellipse ? "Center across" : "Position across", 0, 100, 1, a.X * 100, v => a.X = v / 100, 0, "%"));
            card.Children.Add(LocalRow(a.Ellipse ? "Center down" : "Position down", 0, 100, 1, a.Y * 100, v => a.Y = v / 100, 0, "%"));
        }
        if (a.Ellipse)
        {
            card.Children.Add(LocalRow("Width", 1, 100, 1, a.RadiusX * 100, v => a.RadiusX = v / 100, 0, "%"));
            card.Children.Add(LocalRow("Height", 1, 100, 1, a.RadiusY * 100, v => a.RadiusY = v / 100, 0, "%"));
        }
        if (!a.Brush && !a.Path && !a.Raster && a.Range is null)
        {
            var angle = a.Ellipse ? a.Rotation % 180 : (a.Rotation > 180 ? a.Rotation - 360 : a.Rotation);
            card.Children.Add(LocalRow("Angle", a.Ellipse ? 0 : -180, a.Ellipse ? 180 : 180, 1, angle, v => a.Rotation = v, 0, "\u00b0"));
            card.Children.Add(LocalRow(a.Ellipse ? "Feather" : "Softness", a.Ellipse ? 0 : 1, 100, 1, a.Softness * 100, v => a.Softness = v / 100, 0, "%"));
        }
        if (a.Range is null) CombineRows(card, a);
        if (a.Erasable) EraseRows(card, a);
        if (a.Range is null) LimitRows(card, a);
        card.Children.Add(LocalRow("Edge feather", 0, 100, 1, a.Feather * 100, v => a.Feather = v / 100, 0, "%"));
        card.Children.Add(LocalRow("Mask strength", 0, 100, 1, a.Opacity, v => a.Opacity = v, 0, "%", hidesRed: true));
        var invert = new CheckBox { Content = "Invert the mask", IsChecked = a.Invert };
        invert.Click += (_, _) => { a.Invert = invert.IsChecked == true; _session.LocalsChanged(); };
        card.Children.Add(invert);
        return new Border
        {
            Child = card, CornerRadius = new CornerRadius(8),
            Background = (Brush)Application.Current.Resources["CardBackgroundFillColorDefaultBrush"],
        };
    }

    /// <summary>The sliders of a luminance or color range.</summary>
    private void RangeRows(StackPanel card, LocalAdjustment a, Func<LocalAdjustment.RangeSpec> get, Action<LocalAdjustment.RangeSpec> set)
    {
        var now = get();
        var pick = new Button { Content = "Pick from the photo" };
        ToolTipService.SetToolTip(pick, "Then click a spot on the photo to take its " + (now.Type == "color" ? "color" : "brightness"));
        pick.Click += (_, _) =>
        {
            StopPicking();
            _pickRange = (r, g, b) => { set(get().Around(r, g, b)); _session.LocalsChanged(); RebuildLocals(); };
            StatusText.Text = "Click a spot on the photo";
        };
        card.Children.Add(pick);
        if (now.Type == "color")
        {
            card.Children.Add(LocalRow("Hue", 0, 360, 1, now.Hue, v => set(get() with { Hue = v }), 0, "\u00b0", "local.hue"));
            card.Children.Add(LocalRow("Hue width", 5, 180, 1, now.Width, v => set(get() with { Width = v }), 0, "\u00b0"));
        }
        else
        {
            card.Children.Add(LocalRow("Darkest", 0, 100, 1, now.Low * 100, v => set(get() with { Low = v / 100 }), 0, "%"));
            card.Children.Add(LocalRow("Brightest", 0, 100, 1, now.High * 100, v => set(get() with { High = v / 100 }), 0, "%"));
        }
        card.Children.Add(LocalRow("Range softness", 0, 50, 1, now.Feather * 100, v => set(get() with { Feather = v / 100 }), 0, "%"));
    }

    /// <summary>Limit a drawn or selected mask to a range of brightness or color, or keep that range out of it.</summary>
    private void LimitRows(StackPanel card, LocalAdjustment a)
    {
        var box = new ComboBox { Header = "Limit the mask to", HorizontalAlignment = HorizontalAlignment.Stretch,
                                 ItemsSource = new[] { "Everything in the mask", "Only a luminance range", "Only a color range" },
                                 SelectedIndex = a.Limit is null ? 0 : a.Limit.Type == "color" ? 2 : 1 };
        box.SelectionChanged += (_, _) =>
        {
            a.Limit = box.SelectedIndex switch { 1 => LocalAdjustment.RangeSpec.New("luminance"), 2 => LocalAdjustment.RangeSpec.New("color"), _ => null };
            _session.LocalsChanged();
            DispatcherQueue.TryEnqueue(RebuildLocals);
        };
        card.Children.Add(box);
        if (a.Limit is null) return;
        RangeRows(card, a, () => a.Limit!, r => a.Limit = r);
        var outside = new CheckBox { Content = "Leave that range out instead", IsChecked = a.Limit.Subtract };
        outside.Click += (_, _) => { a.Limit = a.Limit! with { Subtract = outside.IsChecked == true }; _session.LocalsChanged(); };
        card.Children.Add(outside);
    }

    private UIElement SliderRow(DevParam p)
    {
        var name = new TextBlock { Text = p.Label };
        ToolTipService.SetToolTip(name, p.Hint);
        var value = new TextBlock { Text = p.Show(p.Neutral), HorizontalAlignment = HorizontalAlignment.Right,
                                    Foreground = (Brush)Application.Current.Resources["TextFillColorSecondaryBrush"] };
        value.Margin = new Thickness(0, 0, 4, 0);
        var head = new Grid();
        head.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        head.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        head.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        // each control has its own reset; dim and inert while there is nothing to reset, so rows do not shift
        var reset = new Button
        {
            Content = new FontIcon { Glyph = "\uE7A7", FontSize = 11 }, Padding = new Thickness(5, 3, 5, 3), MinWidth = 0, MinHeight = 0,
            Opacity = 0, IsEnabled = false, VerticalAlignment = VerticalAlignment.Center,
        };
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(reset, "Reset " + p.Label);
        ToolTipService.SetToolTip(reset, $"Reset {p.Label} to {p.Show(p.Neutral)}");
        Grid.SetColumn(value, 1);
        Grid.SetColumn(reset, 2);
        head.Children.Add(name);
        head.Children.Add(value);
        head.Children.Add(reset);
        var slider = new Slider
        {
            Minimum = p.Lo, Maximum = p.Hi, StepFrequency = p.Step, Value = p.Neutral,
            IsThumbToolTipEnabled = false, HorizontalAlignment = HorizontalAlignment.Stretch,
        };
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(slider, p.Label);
        ShowColors(slider, p.Key, p.Neutral);
        reset.Click += (_, _) => slider.Value = p.Neutral;
        ToolTipService.SetToolTip(slider, p.Hint);
        var held = false;
        slider.AddHandler(PointerPressedEvent, new PointerEventHandler((_, _) => held = true), true);
        slider.AddHandler(PointerReleasedEvent, new PointerEventHandler((_, _) => held = false), true);
        slider.AddHandler(PointerCaptureLostEvent, new PointerEventHandler((_, _) => held = false), true);
        slider.ValueChanged += (_, e) =>
        {
            // a small magnet: dragging near the default lands on it (not for the keys, whose steps are small)
            if (held && p.Key != "ashift.rotation" && e.NewValue != p.Neutral && Math.Abs(e.NewValue - p.Neutral) < (p.Hi - p.Lo) * 0.012) { slider.Value = p.Neutral; return; }
            value.Text = p.Show(e.NewValue);
            var edited = !p.IsNeutral(e.NewValue);
            reset.Opacity = edited ? 1 : 0;
            reset.IsEnabled = edited;
            if (!_applying) _session.SetValue(p.Key, e.NewValue);
            if (!_applying && p.Key == "ashift.rotation") Straighten();
            UpdateDots();
        };
        name.DoubleTapped += (_, _) => slider.Value = p.Neutral;
        if (p.Key == "ashift.rotation") TurnsWithWheel(slider);
        // a slider keeps the focus after a drag, which would take the arrow keys from picture navigation
        slider.AddHandler(PointerReleasedEvent, new PointerEventHandler((_, _) => Focus(FocusState.Programmatic)), true);
        _sliders[p.Key] = (slider, value, p);
        var row = new StackPanel { Spacing = 2 };
        row.Children.Add(head);
        row.Children.Add(slider);
        return row;
    }

    /// <summary>A slider about color shows the colors on its track, where a bar would hide them; the others get their bar.</summary>
    private static void ShowColors(Slider slider, string? key, double neutral)
    {
        if (key is null || !DevelopTable.Tracks.TryGetValue(key, out var colors)) { slider.GrowFrom(neutral); return; }
        var brush = new LinearGradientBrush { StartPoint = new Windows.Foundation.Point(0, 0), EndPoint = new Windows.Foundation.Point(1, 0) };
        for (var i = 0; i < colors.Length; i++)
        {
            var c = Convert.ToUInt32(colors[i][1..], 16);
            brush.GradientStops.Add(new GradientStop { Offset = (double)i / (colors.Length - 1), Color = Windows.UI.Color.FromArgb(255, (byte)(c >> 16), (byte)(c >> 8), (byte)c) });
        }
        var none = new SolidColorBrush(Colors.Transparent);
        foreach (var state in new[] { "", "PointerOver", "Pressed" })
        {
            slider.Resources["SliderTrackFill" + state] = brush;
            slider.Resources["SliderTrackValueFill" + state] = none;
        }
    }

    private void OnLiveMoved(IReadOnlyList<string> keys)
    {
        _applying = true;
        foreach (var key in keys)
            if (_sliders.TryGetValue(key, out var row))
            {
                row.Slider.Value = _session.Values[key];
                row.Value.Text = row.Param.Show(row.Slider.Value);
            }
        _applying = false;
        UpdateDots();
    }

    /// <summary>What a tablet did to this photo.</summary>
    /// <summary>The photo's folder is back: read its history and draw it again.</summary>
    public void Reread() => _ = _session.RereadAsync();

    public void FromTablet(System.Text.Json.Nodes.JsonObject change)
    {
        if (change["reload"] is not null) _ = _session.RereadAsync();
        else if (change["kept"] is System.Text.Json.Nodes.JsonObject kept)
            _session.TabletKept((int?)kept["snapshot"] ?? 0, (int?)kept["history_end"] ?? 0);
        else _session.ApplyLive(change);
    }

    /// <summary>The viewer is leaving the screen: a tablet goes back to the photo's own sliders.</summary>
    public void ForgetMask() => _session.MaskTarget = null;

    private DispatcherTimer? _maskRows;

    /// <summary>The mask's sliders here follow the tablet's, rebuilt once the finger pauses.</summary>
    private void OnMaskMoved()
    {
        PeekMask();          // moved on the tablet: the photo here is what is being watched
        if (_maskRows is null)
        {
            _maskRows = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(150) };
            _maskRows.Tick += (_, _) => { _maskRows.Stop(); RebuildLocals(); };
        }
        _maskRows.Stop();
        _maskRows.Start();
    }

    private void OnValuesReset()
    {
        _applying = true;
        foreach (var (key, (slider, label, p)) in _sliders)
        {
            slider.Value = _session.Values.GetValueOrDefault(key, p.Neutral);
            label.Text = p.Show(slider.Value);
        }
        _applying = false;
        RebuildLocals();
        DrawCurve();
        UpdateDots();
    }

    private void UpdateDots()
    {
        // read the sliders, not the session: a drag moves them before the session hears of it
        var now = _sliders.ToDictionary(kv => kv.Key, kv => kv.Value.Slider.Value);
        foreach (var s in DevelopTable.Sections)
        {
            var on = DevelopTable.IsEdited(s, now);
            _dots[s.Id].Visibility = on ? Visibility.Visible : Visibility.Collapsed;
            if (PopoutSections.TryGetValue(s.Id, out var title)) Tool(title)?.SetEdited(on);
        }
        BwButton.IsChecked = now.GetValueOrDefault(BwKey) == -100;
        UpdateToolDots();
    }

    private ToolButton? Tool(string title) => _toolButtons.FirstOrDefault(b => (string)b.Tag == title);

    /// <summary>The dots of the tools that are not sliders.</summary>
    private void UpdateToolDots()
    {
        var crop = DevelopTable.Sections.SelectMany(s => s.Groups).SelectMany(g => g.Params.Where(p => g.Title == "Crop" || p.Key == "ashift.rotation"));
        CropButton.SetEdited(crop.Any(p => !p.IsNeutral(_session.Values.GetValueOrDefault(p.Key, p.Neutral))));
        Tool("Masks")?.SetEdited(_session.Locals.Any(a => !a.Removed));
        Tool("Heal")?.SetEdited(_session.Spots.Spots.Count > 0);
        Tool("Tone curve")?.SetEdited(_session.Curves.Any(c => !c.IsIdentity));
    }

    private async void OnQrCode(object sender, RoutedEventArgs e) => await _host.ShowCompanionAsync(turnOn: true);

    private void OnResetAll(object sender, RoutedEventArgs e) => _ = _session.ResetAllAsync();

    // the spinner shows while the preview renders and while a slower job (auto, a preset, the subject) runs
    private bool _previewBusy;
    private int _working;

    private void UpdateSpinner() => Spinner.IsActive = _previewBusy || _working > 0;

    private async Task<T> Working<T>(Func<Task<T>> job)
    {
        _working++;
        UpdateSpinner();
        try { return await job(); }
        finally { _working--; UpdateSpinner(); }
    }

    private async void OnAuto(object sender, RoutedEventArgs e)
    {
        try
        {
            var r = await Working(() => _engine.CallAsync("auto_settings", new JsonObject { ["imgid"] = Photo.ImgId }));
            if (r.IsError || r.Json?["values"] is not JsonObject vals) { StatusText.Text = "Auto could not read this photo"; return; }
            if (r.Json?["good"]?.GetValue<bool>() == true) { StatusText.Text = "This photo already looks good, so Auto left it alone"; return; }
            var set = new Dictionary<string, double>();
            foreach (var kv in vals) if (kv.Value is not null) set[kv.Key] = kv.Value.GetValue<double>();
            _session.ApplyValues(set);
        }
        catch (Exception ex) { StatusText.Text = ex.Message; }
    }

    // black and white is all the color taken out; the HSL luminance sliders are then the mix
    private const string BwKey = "colorbalancergb.saturation_global";

    private void OnBlackAndWhite(object sender, RoutedEventArgs e)
    {
        var now = _session.Values.TryGetValue(BwKey, out var v) ? v : 0;
        _session.ApplyValues(new Dictionary<string, double> { [BwKey] = now == -100 ? 0 : -100 });
    }

    private void OnPickWhiteBalance(object sender, RoutedEventArgs e)
    {
        EndCompare();
        if (WbButton.IsChecked != true) { StatusText.Text = ""; return; }
        _pickingSubject = false;
        _pickRange = null;
        if (_session.CropActive) SetCropping(false);
        StatusText.Text = "Click something in the photo that should be gray or white";
    }

    private async void OnPicturePressed(object sender, Microsoft.UI.Xaml.Input.PointerRoutedEventArgs e)
    {
        if (WbButton.IsChecked != true || Picture.ActualWidth <= 0 || Picture.ActualHeight <= 0) return;
        // the image element is exactly as large as the picture shown in it
        var p = e.GetCurrentPoint(Picture).Position;
        e.Handled = true;
        WbButton.IsChecked = false;
        StatusText.Text = "";
        await _session.PickWhiteBalanceAsync(Math.Clamp(p.X / Picture.ActualWidth, 0, 1), Math.Clamp(p.Y / Picture.ActualHeight, 0, 1));
    }

    private async void OnMergeSettings(object sender, RoutedEventArgs e) => await _host.EditMergeAsync(Photo);
    private async void OnMergeHdr(object sender, RoutedEventArgs e) => await _host.MergeSelectedAsync("hdr");
    private async void OnMergePano(object sender, RoutedEventArgs e) => await _host.MergeSelectedAsync("panorama");

    public void TogglePanel()
    {
        PanelButton.IsChecked = PanelButton.IsChecked != true;
        OnPanelToggle(this, new RoutedEventArgs());
    }

    public Task StepAsync(int by) => StepPhotoAsync(by);

    private void OnPanelToggle(object sender, RoutedEventArgs e)
    {
        PanelColumn.Width = PanelButton.IsChecked == true ? new GridLength(340) : new GridLength(0);
        Side.Visibility = PanelButton.IsChecked == true ? Visibility.Visible : Visibility.Collapsed;
    }

    // -- toolbar --------------------------------------------------------
    private async void OnBack(object sender, RoutedEventArgs e) => await CloseAsync();

    public Task FlushAsync() => _session.FlushCommitAsync();

    public async Task CloseAsync()
    {
        await _session.FlushCommitAsync();     // leaving must not lose an edit still waiting for its delay
        _host.CloseEditor();
    }

    private void OnAmount(object sender, Microsoft.UI.Xaml.Controls.Primitives.RangeBaseValueChangedEventArgs e)
        => _session?.SetAmount(e.NewValue);
    private void OnAmountDone(object sender, RoutedEventArgs e) => _session.EndAmount();
    private async void OnUndo(object sender, RoutedEventArgs e) => await _session.UndoAsync();
    private async void OnRedo(object sender, RoutedEventArgs e) => await _session.RedoAsync();

    private async void OnExport(object sender, RoutedEventArgs e)
    {
        await _session.FlushCommitAsync();     // an edit still waiting for its delay must be in the history first
        await _host.ExportAsync([Photo]);
    }

    // -- history --------------------------------------------------------
    private async void OnHistoryOpening(object? sender, object e) => await FillHistoryAsync();

    private async Task<JsonObject?> HistoryAsync(string tool, JsonObject args)
    {
        args["imgid"] = _session.ImgId;
        try
        {
            var r = await _engine.CallAsync(tool, args);
            if (!r.IsError) return r.Json as JsonObject;
            StatusText.Text = r.Text;
        }
        catch (EngineException ex) { StatusText.Text = ex.Message; }
        return null;
    }

    private async Task FillHistoryAsync()
    {
        await _session.FlushCommitAsync();
        var data = await HistoryAsync("list_history", []);
        HistoryPanel.Children.Clear();
        if (data is null) return;
        TextBlock Heading(string text) => new() { Text = text, Style = (Style)Application.Current.Resources["BodyStrongTextBlockStyle"], Margin = new Thickness(0, 6, 0, 2) };
        Button Row(string text, Func<Task> action)
        {
            var row = new Button { Content = text, HorizontalAlignment = HorizontalAlignment.Stretch, HorizontalContentAlignment = HorizontalAlignment.Left,
                                   BorderThickness = new Thickness(0), Background = new Microsoft.UI.Xaml.Media.SolidColorBrush(Microsoft.UI.Colors.Transparent) };
            row.Click += async (_, _) => { HistoryFlyout.Hide(); await action(); };
            return row;
        }
        HistoryPanel.Children.Add(Heading("Saved versions"));
        foreach (var node in data["versions"]!.AsArray())
        {
            var name = node!.GetValue<string>();
            var line = new Grid { ColumnDefinitions = { new ColumnDefinition(), new ColumnDefinition { Width = GridLength.Auto } } };
            line.Children.Add(Row(name, () => _session.ChangeHistoryAsync("restore", name: name)));
            var gone = new Button { Content = new SymbolIcon(Symbol.Delete) };
            ToolTipService.SetToolTip(gone, "Delete this saved version");
            Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(gone, "Delete " + name);
            gone.Click += async (_, _) => { await HistoryAsync("change_history", new() { ["action"] = "delete", ["name"] = name }); await FillHistoryAsync(); };
            Grid.SetColumn(gone, 1);
            line.Children.Add(gone);
            HistoryPanel.Children.Add(line);
        }
        var box = new TextBox { PlaceholderText = "Name this version, then Enter" };
        box.KeyDown += async (_, k) =>
        {
            if (k.Key != VirtualKey.Enter || box.Text.Trim().Length == 0) return;
            k.Handled = true;
            await HistoryAsync("change_history", new() { ["action"] = "save", ["name"] = box.Text.Trim() });
            await FillHistoryAsync();
        };
        HistoryPanel.Children.Add(box);
        HistoryPanel.Children.Add(Heading("History"));
        var steps = data["steps"]!.AsArray();
        var current = data["current"]!.GetValue<int>();
        for (var i = steps.Count - 1; i >= 0; i--)      // newest first
        {
            var end = steps[i]!["end"]!.GetValue<int>();
            var row = Row(steps[i]!["name"]!.GetValue<string>(), () => _session.ChangeHistoryAsync("go", end));
            if (i == current)       // a check mark: the accent style's white text has no color behind it here
            {
                row.HorizontalContentAlignment = HorizontalAlignment.Stretch;
                row.Content = new Grid { Children = { new TextBlock { Text = steps[i]!["name"]!.GetValue<string>() },
                                                      new FontIcon { Glyph = "\uE73E", FontSize = 14, HorizontalAlignment = HorizontalAlignment.Right } } };
            }
            else if (i > current) row.Opacity = 0.55;        // stepped back over: still there to return to
            HistoryPanel.Children.Add(row);
        }
        HistoryPanel.Children.Add(Row("As imported", () => _session.ResetAllAsync()));
    }

    // -- presets --------------------------------------------------------
    private async void OnPresetsOpening(object? sender, object e)
    {
        if (_presets is null)
        {
            try
            {
                var r = await _engine.CallAsync("list_styles", new() { ["limit"] = 2000 });
                _presets = Preset.ParseList(r.IsError ? null : r.Json?["styles"]);
            }
            catch (EngineException) { _presets = []; }
        }
        FillPresets();
    }

    private void OnPresetSearch(object sender, TextChangedEventArgs e) => FillPresets();

    private async void OnImportPreset(object sender, RoutedEventArgs e)
    {
        PresetsButton.Flyout.Hide();
        if (await _host.PickPresetFileAsync() is not { } path) return;
        StatusText.Text = await _session.ImportPresetAsync(path) ?? $"Imported {System.IO.Path.GetFileName(path)}";
        _presets = null;        // read again the next time the list is opened
    }

    private void FillPresets()
    {
        FillPresetList(PresetList, _presets ?? [], PresetSearch.Text, async preset =>
        {
            _applyingPreset = true;         // what was tried stays on screen until the real one replaces it
            PresetsButton.Flyout.Hide();
            _trying = null;
            await Working(async () => { await _session.ApplyPresetAsync(preset); return 0; });
            _applyingPreset = false;
            TryPreset(null);
        }, TryPreset);
        AddAdaptive();
    }

    /// <summary>Above the saved presets: the ones that find the sky or the subject and adjust only that.</summary>
    private void AddAdaptive()
    {
        var query = PresetSearch.Text.Trim();
        var found = LocalAdjustment.Adaptive.Where(a => a.Title.Contains(query, StringComparison.OrdinalIgnoreCase)
            || "adaptive".Contains(query, StringComparison.OrdinalIgnoreCase)).ToList();
        if (found.Count == 0) return;
        var group = new StackPanel();
        group.Children.Add(new TextBlock { Text = "Adaptive", Margin = new Thickness(8, 4, 0, 2), Style = (Style)Application.Current.Resources["BodyStrongTextBlockStyle"] });
        foreach (var (title, what, values) in found)
        {
            var b = new Button { Content = title, HorizontalAlignment = HorizontalAlignment.Stretch, HorizontalContentAlignment = HorizontalAlignment.Left,
                Background = new SolidColorBrush(Microsoft.UI.Colors.Transparent), BorderThickness = new Thickness(0) };
            ToolTipService.SetToolTip(b, what == "depth" ? "Blurs more the farther from what you click; change it in Masks"
                : $"Finds the {what} in this photo and adjusts only that; change it in Masks");
            b.Click += (_, _) =>
            {
                PresetsButton.Flyout.Hide();
                ShowTool("Masks");
                _ = StartSubject(what, null, new(values));
            };
            group.Children.Add(b);
        }
        PresetList.Children.Insert(0, group);
    }

    /// <summary>A button for each preset that matches, as the editor and the library's "Apply a preset" window list them.</summary>
    private Preset? _trying;            // the preset under the pointer, whose look is on screen
    private byte[]? _tryPng;
    private bool _tryBusy;

    private bool _applyingPreset;

    private void OnPresetsClosed(object? sender, object e) { if (!_applyingPreset) TryPreset(null); }

    /// <summary>Show the photo as it would look with this preset, without applying it; null goes back to the photo as it is.</summary>
    private async void TryPreset(Preset? preset)
    {
        _trying = preset;
        // a moment's rest, so that crossing the list neither draws every preset nor flickers between them
        await Task.Delay(120);
        if (!ReferenceEquals(_trying, preset)) return;
        if (preset is null)
        {
            if (_tryPng is null) return;
            _tryPng = null;
            await ShowAsync();
            PlacePart();
            return;
        }
        if (_tryBusy) return;           // the newest one is asked for when the picture under way arrives
        _tryBusy = true;
        byte[]? png = null;
        try { png = await _session.PresetLookAsync(preset); }
        finally { _tryBusy = false; }
        if (ReferenceEquals(_trying, preset))
        {
            _tryPng = png;
            await ShowAsync();
            PlacePart();
        }
        else if (_trying is not null) TryPreset(_trying);
    }

    internal static void FillPresetList(StackPanel list, List<Preset> presets, string query, Action<Preset> pick, Action<Preset?>? look = null)
    {
        list.Children.Clear();
        var found = Preset.Sections(presets, query);
        if (found.Count == 0)
            list.Children.Add(new TextBlock { Text = "No presets", Margin = new Thickness(0, 12, 0, 0),
                Foreground = (Brush)Application.Current.Resources["TextFillColorSecondaryBrush"] });
        StackPanel? cameras = null;
        foreach (var (group, items) in found)
        {
            var (heading, into) = (group, list);
            if (Preset.IsCamera(group))
            {
                if (cameras is null)        // folded, unless something was searched for
                {
                    cameras = new StackPanel();
                    list.Children.Add(new Expander
                    {
                        Header = "Camera styles", Content = cameras, IsExpanded = query.Trim().Length > 0, Margin = new Thickness(0, 12, 0, 0),
                        HorizontalAlignment = HorizontalAlignment.Stretch, HorizontalContentAlignment = HorizontalAlignment.Stretch,
                    });
                }
                into = cameras;
                heading = group.Contains(" / ") ? group[(group.IndexOf(" / ", StringComparison.Ordinal) + 3)..] : group;
            }
            into.Children.Add(new TextBlock { Text = heading, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(4, 8, 0, 2),
                Style = (Style)Application.Current.Resources["BodyStrongTextBlockStyle"] });
            foreach (var preset in items)
            {
                var b = new Button
                {
                    Content = preset.Title, HorizontalAlignment = HorizontalAlignment.Stretch,
                    HorizontalContentAlignment = HorizontalAlignment.Left,
                    Background = new SolidColorBrush(Colors.Transparent), BorderThickness = new Thickness(0),
                };
                b.Click += (_, _) => pick(preset);
                if (look is not null)
                {
                    b.PointerEntered += (_, _) => look(preset);
                    b.PointerExited += (_, _) => look(null);
                    b.GotFocus += (_, _) => { if (b.FocusState == FocusState.Keyboard) look(preset); };
                    b.LostFocus += (_, _) => look(null);
                }
                into.Children.Add(b);
            }
        }
    }

    private async void OnSavePreset(object sender, RoutedEventArgs e) => await SavePresetAsync();

    private async void OnPresetNameKey(object sender, KeyRoutedEventArgs e)
    {
        if (e.Key == VirtualKey.Enter) await SavePresetAsync();
    }

    private async Task SavePresetAsync()
    {
        var name = PresetName.Text;
        PresetName.Text = "";
        PresetsButton.Flyout.Hide();
        if (await _session.SavePresetAsync(name)) _presets = null;      // fetched again next time
    }

    // -- zoom and pan ---------------------------------------------------
    private void OnZoomClick(object sender, RoutedEventArgs e) => SetZoom(ZoomButton.IsChecked == true);

    public void SetZoom(bool on)
    {
        if (ZoomButton.IsChecked != on) ZoomButton.IsChecked = on;
        _session.SetZoom(on);
        var policy = on ? ScrollBarVisibility.Auto : ScrollBarVisibility.Disabled;
        Scroller.HorizontalScrollBarVisibility = policy;
        Scroller.VerticalScrollBarVisibility = policy;
        Scroller.ZoomMode = on ? ZoomMode.Enabled : ZoomMode.Disabled;
        if (on) { Scroller.MinZoomFactor = 0.1f; Scroller.MaxZoomFactor = (float)MaxZoom; }
        _targetZoom = null;
        _recenter = on;
        ApplyFit();
        if (on && _pixelWidth > 0) Recenter();
        DrawMask();
        UpdateZoomLabel();
        if (on) _ = SharpenBeforeAsync();
    }

    private const double MaxZoom = 16;                  // 1600%
    private double? _targetZoom, _targetH, _targetV;    // where an animated zoom is heading, so wheel steps add up
    private (double Fx, double Fy, double Cx, double Cy)? _anchor;   // picture point to keep under the pointer on entering zoom

    private double PictureDips => _pixelWidth / (XamlRoot?.RasterizationScale ?? 1.0);

    /// <summary>The zoom factor at which the whole photo fits the window.</summary>
    private double FitFactor()
    {
        var w = PictureDips; var h = _pixelHeight / (XamlRoot?.RasterizationScale ?? 1.0);
        if (w <= 0 || h <= 0 || Scroller.ActualWidth <= 0) return 1;
        return Math.Min(Scroller.ActualWidth / w, Scroller.ActualHeight / h);
    }

    private void UpdateZoomLabel() =>
        ZoomButton.Content = _session.Zoomed ? $"{Math.Round((_targetZoom ?? Scroller.ZoomFactor) * 100)}%" : "Fit";

    /// <summary>Zoom by `steps` wheel notches, keeping the picture point under (px, py) in place; below the fit size it returns to Fit.</summary>
    private void ZoomBy(double steps, double px, double py)
    {
        if (_pixelWidth <= 0) return;
        var factor = Math.Pow(1.25, steps);
        if (!_session.Zoomed)
        {
            if (steps <= 0) return;
            // enter at the fit size, anchored on the point under the pointer; the full-size preview then arrives
            var fit = FitFactor();
            var w = PictureDips * fit; var h = _pixelHeight / (XamlRoot?.RasterizationScale ?? 1.0) * fit;
            var fx = Math.Clamp((px - (Scroller.ActualWidth - w) / 2) / w, 0, 1);
            var fy = Math.Clamp((py - (Scroller.ActualHeight - h) / 2) / h, 0, 1);
            _anchor = (fx, fy, px, py);
            _enterZoom = Math.Min(MaxZoom, Math.Max(fit * factor, fit));
            SetZoom(true);
            return;
        }
        var cur = _targetZoom ?? Scroller.ZoomFactor;
        var nf = Math.Clamp(cur * factor, 0.1, MaxZoom);
        var fitNow = FitFactor();
        if (nf <= Math.Min(fitNow, 1.0) * 1.001 && steps < 0) { SetZoom(false); return; }
        var h0 = _targetH ?? Scroller.HorizontalOffset; var v0 = _targetV ?? Scroller.VerticalOffset;
        var pw = PictureDips; var ph = _pixelHeight / (XamlRoot?.RasterizationScale ?? 1.0);
        double Origin(double view, double extent, double zf) => Math.Max(0, (view - extent * zf) / 2);
        var cx = (h0 + px - Origin(Scroller.ViewportWidth, pw, cur)) / cur;
        var cy = (v0 + py - Origin(Scroller.ViewportHeight, ph, cur)) / cur;
        var nh = Math.Max(0, cx * nf + Origin(Scroller.ViewportWidth, pw, nf) - px);
        var nv = Math.Max(0, cy * nf + Origin(Scroller.ViewportHeight, ph, nf) - py);
        _targetZoom = nf; _targetH = nh; _targetV = nv;
        Scroller.ChangeView(nh, nv, (float)nf, false);       // animated: the wheel feels smooth
        UpdateZoomLabel();
    }

    private double _enterZoom = 1;

    private void OnScrollerWheel(object sender, PointerRoutedEventArgs e)
    {
        // Ctrl or Alt and the wheel zoom (a touchpad pinch arrives as Ctrl and the wheel); a plain wheel scrolls the zoomed photo
        if ((e.KeyModifiers & (Windows.System.VirtualKeyModifiers.Control | Windows.System.VirtualKeyModifiers.Menu)) == 0) return;
        var pt = e.GetCurrentPoint(Scroller);
        var delta = pt.Properties.MouseWheelDelta / 120.0;
        if (delta == 0) return;
        e.Handled = true;
        ZoomBy(delta, pt.Position.X, pt.Position.Y);
    }

    private void OnScrollerViewChanged(object sender, ScrollViewerViewChangedEventArgs e)
    {
        if (!e.IsIntermediate) { _targetZoom = null; _targetH = null; _targetV = null; }
        UpdateZoomLabel();
        if (!_session.Zoomed) return;
        DrawMask();                 // what lies over the photo moves with it
        _session.ViewMoved();
    }

    /// <summary>What the view shows of the zoomed photo, for the session: see EditorSession.PartInView.</summary>
    private (double[] Part, int Edge)? PartInView(double margin)
    {
        if (!_session.Zoomed || _recenter || _pixelWidth <= 0) return null;
        var r = MaskRect();
        if (ZoomPart.InView(r, Scroller.ViewportWidth, Scroller.ViewportHeight, margin) is not { } part) return null;
        return (part, (int)Math.Round(Math.Max(r.W, r.H) * (XamlRoot?.RasterizationScale ?? 1.0)));
    }

    private int _partSeq;
    private int[]? _partPlace;

    private async void OnPart(byte[] png, int[] place)
    {
        var mine = ++_partSeq;
        try
        {
            var bmp = await MakeBitmapAsync(png, ClipButton.IsChecked == true);
            if (mine != _partSeq || !_session.Zoomed) return;      // a newer one, or none, is wanted by now
            PartPicture.Source = bmp;
            _partPlace = place;
            PlacePart();
        }
        catch (Exception) { StatusText.Text = "could not show the preview"; }
    }

    private void OnPartGone()
    {
        _partSeq++;
        _partPlace = null;
        PartPicture.Source = null;
        PlacePart();
    }

    private void PlacePart()
    {
        var show = _partPlace is not null && _session.Zoomed && _pixelWidth > 0 && BeforeButton.IsChecked != true && _tryPng is null;
        PartLayer.Visibility = show ? Visibility.Visible : Visibility.Collapsed;
        if (!show || _partPlace is not { } p) return;
        PartLayer.Width = PictureDips;
        PartLayer.Height = _pixelHeight / (XamlRoot?.RasterizationScale ?? 1.0);
        double kx = PartLayer.Width / p[4], ky = PartLayer.Height / p[5];
        Canvas.SetLeft(PartPicture, p[0] * kx);
        Canvas.SetTop(PartPicture, p[1] * ky);
        PartPicture.Width = p[2] * kx;
        PartPicture.Height = p[3] * ky;
    }

    /// <summary>Fit the window, or show the photo's pixels one to one.</summary>
    private void ApplyFit()
    {
        if (_session.Zoomed && _pixelWidth > 0)
        {
            var scale = XamlRoot?.RasterizationScale ?? 1.0;
            Picture.Stretch = Stretch.Uniform;
            Picture.Width = _pixelWidth / scale;
            Picture.Height = double.NaN;
        }
        else if (_pixelWidth > 0 && Scroller.ActualWidth > 0 && Scroller.ActualHeight > 0)
        {
            // whole pixels: an edge in the middle of one shows as a bright line where the rounded corners clip it
            var scale = XamlRoot?.RasterizationScale ?? 1.0;
            var fit = FitFactor();
            Picture.Stretch = Stretch.Fill;
            Picture.Width = Math.Max(1, Math.Round(_pixelWidth * fit)) / scale;
            Picture.Height = Math.Max(1, Math.Round(_pixelHeight * fit)) / scale;
        }
        else
        {
            Picture.Stretch = Stretch.Uniform;
            Picture.Width = double.NaN;
            Picture.Height = double.NaN;
        }
        PlacePart();
    }

    /// <summary>To 100% with the clicked point in the middle, and back.</summary>
    private void OnDoubleTap(object sender, DoubleTappedRoutedEventArgs e)
    {
        if (!_session.Zoomed && _pixelWidth > 0)
        {
            var p = e.GetPosition(Scroller);
            var fit = FitFactor();
            var w = PictureDips * fit; var h = _pixelHeight / (XamlRoot?.RasterizationScale ?? 1.0) * fit;
            _anchor = (Math.Clamp((p.X - (Scroller.ActualWidth - w) / 2) / w, 0, 1), Math.Clamp((p.Y - (Scroller.ActualHeight - h) / 2) / h, 0, 1),
                       Scroller.ActualWidth / 2, Scroller.ActualHeight / 2);
            _enterZoom = 1;
        }
        SetZoom(!_session.Zoomed);
    }

    /// <summary>Draw another mask on the photo, or a shape combined with it.</summary>
    private void ShowMask(LocalAdjustment a, LocalAdjustment.Part? part = null)
    {
        (_maskLocal, _shownPart, _erasingFor) = (a, part, null);
        DrawMask();
    }

    private void CombineMask(LocalAdjustment a, string op, LocalAdjustment shape)
    {
        if (a.Combine(op, shape) is not { } part) return;
        ShowMask(a, part);
        RebuildLocals();
        _session.LocalsChanged();
    }

    /// <summary>The shapes combined with the mask, and the menu that adds one.</summary>
    private void CombineRows(StackPanel card, LocalAdjustment a)
    {
        foreach (var part in a.Parts)
        {
            var on = ReferenceEquals(_maskLocal, a) && ReferenceEquals(_shownPart, part) && !Erasing;
            var row = new Grid { ColumnSpacing = 6, ColumnDefinitions = { new ColumnDefinition(), new ColumnDefinition { Width = GridLength.Auto } } };
            var show = new ToggleButton { Content = part.Name, IsChecked = on, HorizontalAlignment = HorizontalAlignment.Stretch,
                                          HorizontalContentAlignment = HorizontalAlignment.Left };
            ToolTipService.SetToolTip(show, "Show this shape on the photo to change it");
            show.Click += (_, _) => { ShowMask(a, show.IsChecked == true ? part : null); RebuildLocals(); };
            row.Children.Add(show);
            var drop = new Button { Content = new SymbolIcon(Symbol.Delete) };
            ToolTipService.SetToolTip(drop, "Remove this shape from the mask");
            Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(drop, "Remove " + part.Name);
            drop.Click += (_, _) => { a.Parts.Remove(part); RebuildLocals(); _session.LocalsChanged(); };
            Grid.SetColumn(drop, 1);
            row.Children.Add(drop);
            card.Children.Add(row);
            if (!on) continue;
            var s = part.Shape;
            if (s.Brush)
            {
                card.Children.Add(new TextBlock { Text = "Paint on the photo.", Foreground = (Brush)Application.Current.Resources["TextFillColorSecondaryBrush"] });
                card.Children.Add(LocalRow("Brush size", 1, 50, 1, s.BrushSize * 100, v => s.BrushSize = v / 100, 0, "%"));
                card.Children.Add(LocalRow("Hardness", 0, 100, 1, s.Hardness * 100, v => s.Hardness = v / 100, 0, "%"));
            }
            else if (!s.Raster && !s.Path && s.Range is null)
                card.Children.Add(LocalRow(s.Ellipse ? "Feather" : "Softness", s.Ellipse ? 0 : 1, 100, 1, s.Softness * 100, v => s.Softness = v / 100, 0, "%"));
        }
        if (a.Parts.Count >= LocalAdjustment.MaxParts) return;
        var menu = new MenuFlyout();
        foreach (var (op, title) in LocalAdjustment.CombineOps)
        {
            var sub = new MenuFlyoutSubItem { Text = title };
            void Item(string name, Action act)
            {
                var item = new MenuFlyoutItem { Text = name };
                item.Click += (_, _) => act();
                sub.Items.Add(item);
            }
            Item("Linear gradient", () => CombineMask(a, op, new LocalAdjustment(a.K, false)));
            Item("Radial", () => CombineMask(a, op, new LocalAdjustment(a.K, true)));
            if (op == "add" && (!a.Brush || a.Parts.Count > 0))      // a brush mask is simply painted on
                Item("Brush", () => CombineMask(a, op, new LocalAdjustment(a.K, false, true)));
            Item("Subject", () => _ = StartSubject("subject", (a, op)));
            Item("Sky", () => _ = StartSubject("sky", (a, op)));
            menu.Items.Add(sub);
        }
        var combine = new DropDownButton { Content = "Combine with another mask", Flyout = menu };
        ToolTipService.SetToolTip(combine, "Add a second shape to this mask, take one out of it, or keep only where both are");
        card.Children.Add(combine);
    }

    /// <summary>Paint parts of the mask, with all that is combined with it, away with the brush.</summary>
    private void EraseRows(StackPanel card, LocalAdjustment a)
    {
        var on = ReferenceEquals(_erasingFor, a);
        var toggle = new ToggleButton { Content = "Erase with brush", IsChecked = on };
        ToolTipService.SetToolTip(toggle, "Paint on the photo to take parts out of this mask");
        toggle.Click += (_, _) =>
        {
            ShowMask(a);
            _erasingFor = toggle.IsChecked == true ? a : null;
            RebuildLocals();
            DrawMask();
        };
        card.Children.Add(toggle);
        if (!on) return;
        var brush = a.Eraser();
        card.Children.Add(new TextBlock { Text = "Red is what is taken out.", TextWrapping = TextWrapping.Wrap,
                                          Foreground = (Brush)Application.Current.Resources["TextFillColorSecondaryBrush"] });
        card.Children.Add(LocalRow("Brush size", 1, 50, 1, brush.BrushSize * 100, v => brush.BrushSize = v / 100, 0, "%"));
        card.Children.Add(LocalRow("Hardness", 0, 100, 1, brush.Hardness * 100, v => brush.Hardness = v / 100, 0, "%"));
        var back = new Button { Content = "Bring everything back" };
        back.Click += (_, _) => { brush.ClearStrokes(); RebuildLocals(); _session.LocalsChanged(); DrawMask(); };
        card.Children.Add(back);
    }

    // -- the selected mask on the picture ---------------------------------
    /// <summary>The shape drawn on the photo goes, or the whole mask when no single shape of it is shown.</summary>
    private void RemoveSelectedMask()
    {
        if (_maskLocal is not { Removed: false } a) return;
        if (_shownPart is { } part && a.Parts.Contains(part)) a.Parts.Remove(part);
        else a.Removed = true;
        RebuildLocals();
        _session.LocalsChanged();
    }

    private LocalAdjustment? ShownMask => Removal is { } removal ? removal : _tool == "Masks" && !_session.CropActive && !PlacingSpots && _maskLocal is { Removed: false, Range: null } a && _session.Locals.Contains(a)
        ? Erasing && a.Erasable ? a.Eraser() : _shownPart is { } part && a.Parts.Contains(part) ? part.Shape : a : null;

    /// <summary>Where the photo lies in the view: fitted into it, or scrolled and larger than it while zoomed.</summary>
    private MaskGeometry.Rect MaskRect()
    {
        if (!_session.Zoomed) return MaskGeometry.Fit(Scroller.ActualWidth, Scroller.ActualHeight, _pixelWidth, _pixelHeight);
        double z = Scroller.ZoomFactor, w = PictureDips * z, h = _pixelHeight / (XamlRoot?.RasterizationScale ?? 1.0) * z;
        double At(double view, double extent, double offset) => extent <= view ? (view - extent) / 2 : -offset;
        return new MaskGeometry.Rect(At(Scroller.ViewportWidth, w, Scroller.HorizontalOffset), At(Scroller.ViewportHeight, h, Scroller.VerticalOffset), w, h);
    }

    /// <summary>Precise selections as pictures to lay over the photo, each asked of the engine once.</summary>
    private readonly Dictionary<(int Photo, string Matte, bool Invert), BitmapImage?> _mattes = new();

    private async Task LoadMatteAsync((int Photo, string Matte, bool Invert) key)
    {
        _mattes[key] = null;
        var res = await _engine.CallAsync("matte_preview", new JsonObject
        {
            ["imgid"] = key.Photo, ["matte"] = key.Matte, ["invert"] = key.Invert, ["edge"] = false, ["size"] = 1600,
        });
        if (res.IsError || res.ImageBytes is not { } png) return;
        var picture = new BitmapImage();
        using var stream = new Windows.Storage.Streams.InMemoryRandomAccessStream();
        await stream.WriteAsync(png.AsBuffer());
        stream.Seek(0);
        await picture.SetSourceAsync(stream);
        _mattes[key] = picture;
        DrawMask();
    }

    private void DrawMask()
    {
        _session.MaskTarget = _tool == "Masks" && _maskLocal is { Removed: false } shown && _session.Locals.Contains(shown) ? shown : null;
        DrawCompare();          // it follows the picture the same way
        DrawCrop();
        UpdateBrushRing();          // the tool, the mask or the brush's size may have changed
        MaskCanvas.Children.Clear();
        MaskCanvas.Width = Scroller.ActualWidth;
        MaskCanvas.Height = Scroller.ActualHeight;
        var inside = new Windows.Foundation.Rect(0, 0, Math.Max(0, Scroller.ActualWidth), Math.Max(0, Scroller.ActualHeight));
        MaskCanvas.Clip = new RectangleGeometry { Rect = inside };          // a zoomed photo reaches past the view
        CompareCanvas.Clip = new RectangleGeometry { Rect = inside };
        DrawHover();
        if (_straightening && !_session.CropActive && _pixelWidth > 0)     // the panel's Angle
        {
            var whole = MaskRect();
            DrawGuides(MaskCanvas, whole.X, whole.Y, whole.W, whole.H);
        }
        if (_pixelWidth > 0 && _tool == "Heal" && Removal is null) DrawSpots(MaskRect());       // in the other tools they would cover the photo
        if (ShownMask is not { } a || _pixelWidth <= 0) return;
        var r = MaskRect();
        var hs = MaskGeometry.Handles(a, r);
        var white = new SolidColorBrush(Colors.White);
        if (_peeking && (a.Raster || a.Brush)) return;
        if (a.Raster)
        {
            var key = (Photo.ImgId, a.Matte, a.Invert);
            if (!_mattes.TryGetValue(key, out var picture)) { _ = LoadMatteAsync(key); return; }
            if (picture is null) return;            // still on its way
            var wash = new Microsoft.UI.Xaml.Controls.Image { Source = picture, Width = r.W, Height = r.H, Stretch = Stretch.Fill, Opacity = 0.45, IsHitTestVisible = false };
            Canvas.SetLeft(wash, r.X);
            Canvas.SetTop(wash, r.Y);
            MaskCanvas.Children.Add(wash);
            return;
        }
        if (a.Path)
        {
            if (a.Nodes.Count < 3) return;
            var fig = new PathFigure { IsClosed = true, StartPoint = new Windows.Foundation.Point(r.X + a.Nodes[0][0] * r.W, r.Y + a.Nodes[0][1] * r.H) };
            Windows.Foundation.Point At(double x, double y) => new(r.X + x * r.W, r.Y + y * r.H);
            for (var i = 0; i < a.Nodes.Count; i++)
            {
                var n = a.Nodes[i]; var m = a.Nodes[(i + 1) % a.Nodes.Count];
                fig.Segments.Add(new BezierSegment { Point1 = At(n[4], n[5]), Point2 = At(m[2], m[3]), Point3 = At(m[0], m[1]) });
            }
            var geo = new PathGeometry(); geo.Figures.Add(fig);
            foreach (var (brush, w) in new[] { (new SolidColorBrush(Color.FromArgb(140, 0, 0, 0)), 4.0), (white, 1.5) })
                MaskCanvas.Children.Add(new Microsoft.UI.Xaml.Shapes.Path { Data = geo, Stroke = brush, StrokeThickness = w, StrokeLineJoin = PenLineJoin.Round });
            return;
        }
        if (a.Brush)
        {
            if (a.Points.Count == 0) return;
            // the mask as a small picture: strokes that take away cut out of what is under them
            const int Cells = 320;
            var cw = r.W >= r.H ? Cells : Math.Max((int)(Cells * r.W / r.H), 1);
            var ch = r.W >= r.H ? Math.Max((int)(Cells * r.H / r.W), 1) : Cells;
            var bmp = new WriteableBitmap(cw, ch);
            using (var stream = bmp.PixelBuffer.AsStream()) { var bytes = BrushRaster.Bgra(a, cw, ch); stream.Write(bytes, 0, bytes.Length); }
            var overlay = new Microsoft.UI.Xaml.Controls.Image { Source = bmp, Width = r.W, Height = r.H, Stretch = Stretch.Fill, IsHitTestVisible = false };
            Canvas.SetLeft(overlay, r.X);
            Canvas.SetTop(overlay, r.Y);
            MaskCanvas.Children.Add(overlay);
            return;
        }
        var c = hs[a.Ellipse ? "center" : "anchor"];
        if (!a.Ellipse)
        {
            var (dx, dy) = MaskGeometry.GradientDir(a.Rotation);
            var len = Math.Max(r.W, r.H) * 2;
            MaskCanvas.Children.Add(new Microsoft.UI.Xaml.Shapes.Line { X1 = c.X - dy * len, Y1 = c.Y + dx * len, X2 = c.X + dy * len, Y2 = c.Y - dx * len, Stroke = white, StrokeThickness = 1.5 });
            MaskCanvas.Children.Add(new Microsoft.UI.Xaml.Shapes.Line { X1 = c.X, Y1 = c.Y, X2 = hs["rotate"].X, Y2 = hs["rotate"].Y, Stroke = white, StrokeThickness = 1.5 });
        }
        else
        {
            var (u, _) = MaskGeometry.EllipseAxes(a.Rotation);
            var unit = Math.Min(r.W, r.H);
            double rx = Math.Max(a.RadiusX * unit, 1), ry = Math.Max(a.RadiusY * unit, 1);
            var el = new Microsoft.UI.Xaml.Shapes.Ellipse { Width = rx * 2, Height = ry * 2, Stroke = white, StrokeThickness = 1.5 };
            el.RenderTransformOrigin = new Windows.Foundation.Point(0.5, 0.5);
            el.RenderTransform = new RotateTransform { Angle = Math.Atan2(u.Y, u.X) * 180 / Math.PI };
            Canvas.SetLeft(el, c.X - rx);
            Canvas.SetTop(el, c.Y - ry);
            MaskCanvas.Children.Add(el);
        }
        foreach (var (name, (hx, hy)) in hs)
        {
            var dot = new Microsoft.UI.Xaml.Shapes.Ellipse
            {
                Width = 12, Height = 12, Fill = new SolidColorBrush(Color.FromArgb(255, 51, 140, 255)), Stroke = white, StrokeThickness = 1.5,
            };
            Canvas.SetLeft(dot, hx - 6);
            Canvas.SetTop(dot, hy - 6);
            MaskCanvas.Children.Add(dot);
        }
    }

    private void OnScrollerSize(object sender, SizeChangedEventArgs e)
    {
        _session.FitPixels = (int)(Math.Max(e.NewSize.Width, e.NewSize.Height) * (XamlRoot?.RasterizationScale ?? 1.0));
        if (!_session.Zoomed) ApplyFit();
        DrawMask();
        _session.ViewMoved();
    }

    private bool MaskBegin(PointerRoutedEventArgs e)
    {
        if (PlacingSpots && _pixelWidth > 0)
        {
            var q = e.GetCurrentPoint(Scroller).Position;
            var rect = MaskRect();
            var hit = _session.Spots.Hit(q.X, q.Y, rect);
            if (hit is null && _session.Spots.Add(q.X, q.Y, rect) is null) return false;
            _spotGrab = hit is { } h ? (h.Index, h.Source, _session.Spots.Spots[h.Index].Clone(), q.X, q.Y) : null;
            if (hit is { } on1) _session.Spots.Selected = on1.Index;
            _maskGrab = "spot";
            Scroller.CapturePointer(e.Pointer);
            e.Handled = true;
            DrawMask();
            if (hit is null) _session.LocalsChanged();
            return true;
        }
        if (_pickingSubject && _pixelWidth > 0)
        {
            var q = e.GetCurrentPoint(Scroller).Position;
            var rect = MaskRect();
            if (q.X < rect.X || q.X > rect.X + rect.W || q.Y < rect.Y || q.Y > rect.Y + rect.H) return false;
            e.Handled = true;
            _ = PickSubject((q.X - rect.X) / rect.W, (q.Y - rect.Y) / rect.H);
            return true;
        }
        if (_pickRange is not null && _pixelWidth > 0)
        {
            var q = e.GetCurrentPoint(Scroller).Position;
            var rect = MaskRect();
            if (q.X < rect.X || q.X > rect.X + rect.W || q.Y < rect.Y || q.Y > rect.Y + rect.H) return false;
            e.Handled = true;
            _ = PickRange((q.X - rect.X) / rect.W, (q.Y - rect.Y) / rect.H);
            return true;
        }
        if (ShownMask is not { } a) return false;
        var p = e.GetCurrentPoint(Scroller).Position;
        _maskGrab = a.Brush ? (MaskGeometry.OffPhoto(a, p.X, p.Y, MaskRect()) ? null : "paint") : MaskGeometry.HitTest(a, MaskRect(), p.X, p.Y);
        var on = MaskRect();
        if (_maskGrab is null && MaskGeometry.Unplaced(a) && p.X >= on.X && p.X <= on.X + on.W && p.Y >= on.Y && p.Y <= on.Y + on.H)
            (_maskGrab, _drawFrom) = ("draw", (p.X, p.Y));
        if (_maskGrab is null) return false;
        var removing = ReferenceEquals(a, _removalBrush);
        if (!removing) _session.MaskDragging = true;
        if (a.Brush)
        {
            // a press starts a new stroke; Alt held takes away from the mask
            a.Gap = false;
            a.BeginStroke(!Erasing && ReferenceEquals(a, _maskLocal) && InputKeyboardSource.GetKeyStateForCurrentThread(VirtualKey.Menu).HasFlag(Windows.UI.Core.CoreVirtualKeyStates.Down));
            MaskGeometry.Paint(a, p.X, p.Y, MaskRect()); DrawMask(); if (!removing) _session.LocalsChanged();
        }
        Scroller.CapturePointer(e.Pointer);
        e.Handled = true;
        return true;
    }

    private (double X, double Y) _drawFrom;

    private void MaskMove(PointerRoutedEventArgs e)
    {
        if (_maskGrab == "spot")
        {
            if (_spotGrab is not { } g) return;
            var q = e.GetCurrentPoint(Scroller).Position;
            if (q.X == g.X && q.Y == g.Y) return;
            _session.Spots.Drag(g.Index, g.Source, g.Start, q.X - g.X, q.Y - g.Y, MaskRect());
            DrawMask();
            _session.LocalsChanged();
            return;
        }
        if (_maskGrab is null || ShownMask is not { } a) return;
        var p = e.GetCurrentPoint(Scroller).Position;
        if (a.Brush) { if (!MaskGeometry.Paint(a, p.X, p.Y, MaskRect())) return; }
        else if (_maskGrab == "draw") MaskGeometry.DrawOut(a, _drawFrom.X, _drawFrom.Y, p.X, p.Y, MaskRect());
        else MaskGeometry.Drag(a, _maskGrab, p.X, p.Y, MaskRect());
        DrawMask();
        if (!ReferenceEquals(a, _removalBrush)) _session.LocalsChanged();
    }

    private bool MaskEnd(PointerRoutedEventArgs e)
    {
        if (_maskGrab is null) return false;
        var wasSpot = _maskGrab == "spot";
        _maskGrab = null;
        _spotGrab = null;
        Scroller.ReleasePointerCapture(e.Pointer);
        if (Removal is { Points.Count: > 0 } painted) { _ = RemovePaintedAsync(painted); return true; }
        _session.MaskDragging = false;
        if (wasSpot) return true;
        RebuildLocals();                           // show the new numbers in the sliders
        return true;
    }

    private void OnMiddlePress(object sender, PointerRoutedEventArgs e)
    {
        if (!e.GetCurrentPoint(Scroller).Properties.IsMiddleButtonPressed) return;
        e.Handled = true;
        _ = _host.CullAsync([Photo], new CullAction.Flag());
    }

    private void OnPanBegin(object sender, PointerRoutedEventArgs e)
    {
        if (e.GetCurrentPoint(Scroller).Properties.IsMiddleButtonPressed) return;      // flags the photo: see OnMiddlePress
        if (MaskBegin(e)) return;
        if (!_session.Zoomed) return;
        _panning = true;
        _panFrom = e.GetCurrentPoint(Scroller).Position;
        _panOffset = (Scroller.HorizontalOffset, Scroller.VerticalOffset);
        Scroller.CapturePointer(e.Pointer);
        ProtectedCursor = InputSystemCursor.Create(InputSystemCursorShape.SizeAll);
    }

    // -- the brush circle -----------------------------------------------
    private Windows.Foundation.Point? _brushAt;     // where the mouse is over the view, for the circle
    private bool _cursorHidden;

    private void OnBrushExit(object sender, PointerRoutedEventArgs e)
    {
        if (_maskGrab == "paint") return;           // a stroke that runs off the view keeps its circle
        _brushAt = null;
        UpdateBrushRing();
    }

    /// <summary>Over the photo with a brush mask, a circle of the brush's size takes the place of the mouse pointer.</summary>
    private void UpdateBrushRing()
    {
        var show = false;
        if (_brushAt is { } at && _pixelWidth > 0 && ShownMask is { Brush: true } a && !_pickingSubject && _pickRange is null)
        {
            var r = MaskRect();
            show = _maskGrab == "paint" || (at.X >= r.X && at.X <= r.X + r.W && at.Y >= r.Y && at.Y <= r.Y + r.H);
            if (show)
            {
                var outer = Math.Max(a.BrushSize * Math.Min(r.W, r.H), 2);
                var inner = outer * a.Hardness;
                Place(RingShade, outer);
                Place(RingOuter, outer);
                Place(RingInner, inner);
                RingInner.Visibility = inner > 1.5 && outer - inner >= 2 ? Visibility.Visible : Visibility.Collapsed;
                Canvas.SetLeft(RingDot, at.X - 1.5);
                Canvas.SetTop(RingDot, at.Y - 1.5);
            }
            void Place(Microsoft.UI.Xaml.Shapes.Ellipse ring, double radius)
            {
                ring.Width = ring.Height = radius * 2;
                Canvas.SetLeft(ring, at.X - radius);
                Canvas.SetTop(ring, at.Y - radius);
            }
        }
        BrushRing.Visibility = show ? Visibility.Visible : Visibility.Collapsed;
        if (show == _cursorHidden) return;
        _cursorHidden = show;
        if (!show) { ProtectedCursor = null; return; }
        // WinUI has no "no pointer" shape: a cursor that has been disposed of draws nothing
        var none = InputSystemCursor.Create(InputSystemCursorShape.Arrow);
        ProtectedCursor = none;
        none.Dispose();
    }

    private void OnPanMove(object sender, PointerRoutedEventArgs e)
    {
        _brushAt = e.Pointer.PointerDeviceType == Microsoft.UI.Input.PointerDeviceType.Touch ? null : e.GetCurrentPoint(Scroller).Position;
        UpdateBrushRing();
        if (_pickingSubject) HoverSubject(e.GetCurrentPoint(Scroller).Position);
        if (_maskGrab is not null)
        {
            // the button came up without a release reaching us: end the stroke so the next press starts clean
            if (!e.GetCurrentPoint(Scroller).Properties.IsLeftButtonPressed) { MaskEnd(e); return; }
            MaskMove(e);
            return;
        }
        if (!_panning) return;
        var p = e.GetCurrentPoint(Scroller).Position;
        Scroller.ChangeView(_panOffset.H - (p.X - _panFrom.X), _panOffset.V - (p.Y - _panFrom.Y), null, true);
    }

    private void OnPanEnd(object sender, PointerRoutedEventArgs e)
    {
        if (MaskEnd(e)) return;
        if (!_panning) return;
        _panning = false;
        Scroller.ReleasePointerCapture(e.Pointer);
        ProtectedCursor = null;
    }

    // -- preview and histogram ------------------------------------------
    private byte[]? _lastPng, _beforePng;
    /// <summary>The picture on screen, for the window to keep when the viewer goes.</summary>
    public byte[]? LastPicture => _lastPng;

    private async void OnPreview(byte[] png)
    {
        _lastPng = png;
        if (_trying is null) _tryPng = null;
        await ShowAsync();
        _ = UpdateHistogramAsync(png);
    }

    /// <summary>Show the newest preview, or the unedited photo, with clipping painted when asked.</summary>
    private async Task ShowAsync()
    {
        var png = _tryPng ?? (BeforeButton.IsChecked == true && _beforePng is not null ? _beforePng : _lastPng);
        if (png is null) return;
        try
        {
            var bmp = await MakeBitmapAsync(png, ClipButton.IsChecked == true);
            Picture.Source = bmp;
            // the photo's own pixels, not the picture's: at 100% a smaller one stands in until the full size arrives
            var k = _session.PhotoEdge > 0 && bmp.PixelWidth > 0 ? _session.PhotoEdge / (double)Math.Max(bmp.PixelWidth, bmp.PixelHeight) : 1.0;
            _pixelWidth = Math.Max(1, (int)Math.Round(bmp.PixelWidth * k));
            _pixelHeight = Math.Max(1, (int)Math.Round(bmp.PixelHeight * k));
            ApplyFit();
            DrawCrop();        // while straightening, the picture changes shape under the frame
            if (_recenter) Recenter();
        }
        catch (Exception)
        {
            StatusText.Text = "could not show the preview";
        }
    }

    /// <summary>The first view after zooming in: the point under the pointer stays there, or the middle of the photo shows.</summary>
    private void Recenter()
    {
        var anchor = _anchor; _anchor = null;
        var start = anchor is null ? 1.0 : _enterZoom;
        DispatcherQueue.TryEnqueue(() =>
        {
            Scroller.UpdateLayout();        // the picture was just given its new size
            var w = PictureDips; var h = _pixelHeight / (XamlRoot?.RasterizationScale ?? 1.0);
            var (fx, fy, cx, cy) = anchor ?? (0.5, 0.5, Scroller.ActualWidth / 2, Scroller.ActualHeight / 2);
            double Origin(double view, double extent) => Math.Max(0, (view - extent * start) / 2);
            Scroller.ChangeView(
                Math.Max(0, fx * w * start + Origin(Scroller.ViewportWidth, w) - cx),
                Math.Max(0, fy * h * start + Origin(Scroller.ViewportHeight, h) - cy), (float)start, true);
            _recenter = false;
            UpdateZoomLabel();
            DrawMask();
            _session.ViewMoved();
        });
    }

    private static async Task<BitmapSource> MakeBitmapAsync(byte[] png, bool clipping)
    {
        using var stream = new InMemoryRandomAccessStream();
        await stream.WriteAsync(png.AsBuffer());
        stream.Seek(0);
        if (!clipping)
        {
            var plain = new BitmapImage();
            await plain.SetSourceAsync(stream);
            return plain;
        }
        var decoder = await BitmapDecoder.CreateAsync(stream);
        var data = await decoder.GetPixelDataAsync(BitmapPixelFormat.Bgra8, BitmapAlphaMode.Ignore, new BitmapTransform(),
            ExifOrientationMode.RespectExifOrientation, ColorManagementMode.DoNotColorManage);
        var px = data.DetachPixelData();
        for (var i = 0; i + 3 < px.Length; i += 4)
        {
            byte b = px[i], g = px[i + 1], r = px[i + 2];
            if (r == 255 || g == 255 || b == 255) { px[i] = 0; px[i + 1] = 0; px[i + 2] = 255; }          // highlights: red
            else if (r == 0 && g == 0 && b == 0) { px[i] = 255; px[i + 1] = 0; px[i + 2] = 0; }          // shadows: blue
        }
        var wb = new WriteableBitmap((int)decoder.OrientedPixelWidth, (int)decoder.OrientedPixelHeight);
        px.AsBuffer().CopyTo(wb.PixelBuffer);
        wb.Invalidate();
        return wb;
    }

    // -- before and after -------------------------------------------------
    private double _compareAt = 0.5;          // where the line is, as a fraction of the photo's width
    private BitmapSource? _compareBefore;

    /// <summary>The photo without its edits, framed as it is now, or null.</summary>
    private async Task<byte[]?> BeforePngAsync()
    {
        var r = await _engine.CallAsync("render", new JsonObject
        {
            ["input"] = new JsonObject { ["imgid"] = Photo.ImgId }, ["width"] = 1600, ["height"] = 1600, ["unedited"] = true,
        });
        if (r.IsError) StatusText.Text = "could not render the unedited photo";
        return r.IsError ? null : r.ImageBytes;
    }

    /// <summary>Zoomed in, the original is wanted as sharp as the edit it is compared with: that takes longer, so it follows.</summary>
    private async Task SharpenBeforeAsync()
    {
        var edge = (int)Math.Min(_session.PhotoEdge, 8192);
        object? first = CompareButton.IsChecked == true ? _compareBefore : _beforePng;
        if (!_session.Zoomed || first is null || edge <= 1680 || ReferenceEquals(first, _sharpBefore)) return;
        ToolResult r;
        try
        {
            r = await _engine.CallAsync("render", new JsonObject
            {
                ["input"] = new JsonObject { ["imgid"] = Photo.ImgId }, ["width"] = edge, ["height"] = edge, ["unedited"] = true, ["format"] = "jpeg",
            });
        }
        catch (EngineException) { return; }
        if (r.IsError || r.ImageBytes is not { } full) return;            // the smaller one stays
        if (ReferenceEquals(first, _beforePng))
        {
            _sharpBefore = _beforePng = full;
            if (BeforeButton.IsChecked == true) await ShowAsync();
        }
        else if (ReferenceEquals(first, _compareBefore))
        {
            var sharp = await MakeBitmapAsync(full, false);
            if (!ReferenceEquals(first, _compareBefore)) return;          // closed meanwhile
            _sharpBefore = _compareBefore = sharp;
            DrawCompare();
        }
    }
    private object? _sharpBefore;

    private async void OnCompareClick(object sender, RoutedEventArgs e)
    {
        if (CompareButton.IsChecked != true) { EndCompare(); return; }
        if (BeforeButton.IsChecked == true) { BeforeButton.IsChecked = false; OnBeforeClick(this, e); }
        var png = await BeforePngAsync();
        if (CompareButton.IsChecked != true) return;
        if (png is null) { CompareButton.IsChecked = false; return; }
        _compareBefore = await MakeBitmapAsync(png, false);
        CompareCanvas.Visibility = Visibility.Visible;
        DrawCompare();
        await SharpenBeforeAsync();
    }

    private void EndCompare()
    {
        CompareButton.IsChecked = false;
        CompareCanvas.Visibility = Visibility.Collapsed;
        CompareCanvas.Children.Clear();
        _compareBefore = null;
    }

    /// <summary>The original left of the line, over the edit.</summary>
    private void DrawCompare()
    {
        if (CompareCanvas.Visibility != Visibility.Visible || _compareBefore is null) return;
        CompareCanvas.Children.Clear();
        var r = MaskRect();
        if (r.W <= 0 || r.H <= 0) return;
        var line = r.W * _compareAt;
        var before = new Image { Source = _compareBefore, Width = r.W, Height = r.H, Stretch = Stretch.Fill,
                                 Clip = new RectangleGeometry { Rect = new Windows.Foundation.Rect(0, 0, line, r.H) } };
        Canvas.SetLeft(before, r.X); Canvas.SetTop(before, r.Y);
        var divider = new Microsoft.UI.Xaml.Shapes.Rectangle { Width = 3, Height = r.H, Fill = new SolidColorBrush(Microsoft.UI.Colors.White) };
        Canvas.SetLeft(divider, r.X + line - 1.5); Canvas.SetTop(divider, r.Y);
        CompareCanvas.Children.Add(before);
        CompareCanvas.Children.Add(divider);
    }

    private void OnComparePointer(object sender, PointerRoutedEventArgs e)
    {
        var p = e.GetCurrentPoint(CompareCanvas);
        var r = MaskRect();
        if (!p.Properties.IsLeftButtonPressed || r.W <= 0) return;
        _compareAt = Math.Clamp((p.Position.X - r.X) / r.W, 0, 1);
        DrawCompare();
    }

    private async void OnBeforeClick(object sender, RoutedEventArgs e)
    {
        if (BeforeButton.IsChecked == true) EndCompare();
        if (BeforeButton.IsChecked != true) _beforePng = null;        // the framing may change before it is asked for again
        else if (_beforePng is null)
        {
            _beforePng = await BeforePngAsync();
            if (_beforePng is null) { BeforeButton.IsChecked = false; BeforeButton.Content = "Before"; return; }
        }
        await ShowAsync();
        await SharpenBeforeAsync();
    }

    private async void OnClipClick(object sender, RoutedEventArgs e)
    {
        _session.Lossless = ClipButton.IsChecked == true;
        if (_session.Lossless) _session.RequestPreview();   // the picture on screen may be a JPEG
        await ShowAsync();
    }

    private void BuildAspectMenu()
    {
        var menu = new MenuFlyout();
        var original = new MenuFlyoutItem { Text = "Original" };
        original.Click += (_, _) => ChooseShape("Original", PictureRatio);
        menu.Items.Add(original);
        var sixteen = new MenuFlyoutItem { Text = "16:9" };
        sixteen.Click += (_, _) => ChooseShape("16:9", 16.0 / 9);
        menu.Items.Add(sixteen);
        foreach (var (name, ratio) in CropMath.Aspects)
        {
            if (ratio is null || name == "16:9") continue;
            var item = new MenuFlyoutItem { Text = name };
            item.Click += (_, _) => ChooseShape(name, ratio);
            menu.Items.Add(item);
        }
        var free = new MenuFlyoutItem { Text = "Free" };
        free.Click += (_, _) => ChooseShape("Free", null);
        menu.Items.Add(free);
        AspectButton.Flyout = menu;
    }

    // -- the crop tool ---------------------------------------------------
    private double? _cropAspect;           // width over height of the photo's pixels to keep; null is free
    private (CropHandle Handle, CropFrame Start, (double X, double Y) From)? _cropHeld;
    private bool _cropSync;

    private bool? _uprightWide;            // whether the whole photo, turned the right way up, is wider than tall

    private double ShownRatio => _pixelHeight > 0 ? _pixelWidth / (double)_pixelHeight : 1.5;
    /// <summary>The whole photo's own width over height, turned upright: a camera held upright stores it lying down.</summary>
    private double PictureRatio => _photoShort > 0
        ? (_uprightWide ?? ShownRatio >= 1 ? _photoLong / _photoShort : _photoShort / _photoLong)
        : ShownRatio;
    private (double Width, double Height)? UprightSize =>
        _photoShort <= 0 ? null : PictureRatio >= 1 ? (_photoLong, _photoShort) : (_photoShort, _photoLong);
    // while the turned photo is shown whole, the frame's own shape is the photo's, not the picture's on screen
    private double? CropShape => _cropAspect is { } a ? a / (_session.TurnedOnly != 0 ? PictureRatio : ShownRatio) : null;

    /// <summary>Where the frame can go: the whole picture, or while straightening the part of it that has no empty corners.</summary>
    private MaskGeometry.Rect CropArea()
    {
        var r = MaskRect();
        if (UprightSize is not { } s || r.W <= 0 || r.H <= 0) return r;
        var w = CropGuides.Window(s.Width, s.Height, _session.TurnedOnly, r.W / r.H);
        return new MaskGeometry.Rect(r.X + w.X * r.W, r.Y + w.Y * r.H, w.Width * r.W, w.Height * r.H);
    }

    /// <summary>The tool opens holding a shape: the crop's own, or the photo's for a photo not yet cropped.</summary>
    private void LockShape()
    {
        var f = _session.CropFrameNow;
        if (_pixelHeight > 0 && f.Width > 0) _uprightWide = ShownRatio * f.Height / f.Width >= 1;       // still the cropped photo
        var (name, ratio) = CropGuides.Shape(f, PictureRatio);
        AspectButton.Content = name;
        _cropAspect = ratio;
    }

    private void OnCropClick(object sender, RoutedEventArgs e) => SetCropping(CropButton.IsChecked == true);

    public void SetCropping(bool on)
    {
        if (on) { EndCompare(); BeforeButton.IsChecked = false; BeforeButton.Content = "Before"; _beforePng = null; }
        if (on && _session.Zoomed) SetZoom(false);
        if (on && _tool is not null) ShowTool(null);
        CropButton.IsChecked = on;
        if (on && !_session.CropActive) LockShape();
        _session.SetCropActive(on);
        _mattes.Clear();                        // drawn for the crop as it was
        CropCanvas.Visibility = CropBar.Visibility = on ? Visibility.Visible : Visibility.Collapsed;
        if (!on) { LevelButton.IsChecked = false; _levelLine = null; }
        if (on)
        {
            _cropSync = true;
            CropAngle.Value = _session.Values.GetValueOrDefault("ashift.rotation");
            CropAngleText.Text = $"{CropAngle.Value:F2}°";
            _cropSync = false;
        }
        DrawMask();
    }

    // the mouse wheel moves one slider only, the Angle: up raises it, a notch is 0.05 degrees (0.5 with Shift)
    private void TurnsWithWheel(Slider slider)
    {
        slider.AddHandler(PointerWheelChangedEvent, new PointerEventHandler((_, e) =>
        {
            var notches = e.GetCurrentPoint(slider).Properties.MouseWheelDelta / 120.0;
            if (notches == 0) return;
            var step = (e.KeyModifiers & Windows.System.VirtualKeyModifiers.Shift) != 0 ? 0.5 : 0.05;
            slider.Value = Math.Clamp(Math.Round(slider.Value + notches * step, 3), slider.Minimum, slider.Maximum);
            e.Handled = true;      // the panel must not scroll as well
        }), true);
    }

    // lines to level the horizon against, while the photo turns and for a moment after
    private bool _straightening;
    private DispatcherTimer? _straightenTimer;

    private void Straighten()
    {
        if (_straightenTimer is null)
        {
            _straightenTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(1500) };
            _straightenTimer.Tick += (_, _) => { _straightenTimer.Stop(); _straightening = false; DrawMask(); };
        }
        _straightening = true;
        _straightenTimer.Stop();
        _straightenTimer.Start();
        DrawMask();
    }

    // square cells across the box, centred, each line light on dark so that it shows on any sky
    private static void DrawGuides(Canvas canvas, double x, double y, double w, double h)
    {
        var cell = Math.Max(w, h) / 14;
        if (cell <= 1) return;
        foreach (var (width, color) in new[] { (2.0, Color.FromArgb(90, 0, 0, 0)), (0.8, Color.FromArgb(190, 255, 255, 255)) })
        {
            var brush = new SolidColorBrush(color);
            void Line(double x1, double y1, double x2, double y2) => canvas.Children.Add(
                new Microsoft.UI.Xaml.Shapes.Line { X1 = x1, Y1 = y1, X2 = x2, Y2 = y2, Stroke = brush, StrokeThickness = width, IsHitTestVisible = false });
            for (var i = -14; i <= 14; i++)
            {
                double gx = x + w / 2 + i * cell, gy = y + h / 2 + i * cell;
                if (gx > x && gx < x + w) Line(gx, y, gx, y + h);
                if (gy > y && gy < y + h) Line(x, gy, x + w, gy);
            }
        }
    }

    private void OnCropDone(object sender, RoutedEventArgs e) => SetCropping(false);

    private void OnCropAngle(object sender, Microsoft.UI.Xaml.Controls.Primitives.RangeBaseValueChangedEventArgs e)
    {
        CropAngleText.Text = $"{e.NewValue:F2}°";
        if (!_cropSync && _sliders.TryGetValue("ashift.rotation", out var s)) s.Slider.Value = e.NewValue;
    }

    private void ChooseShape(string name, double? ratio)
    {
        _session.BeginCropEdit();
        AspectButton.Content = name;
        _cropAspect = ratio;
        if (CropShape is { } shape) { _session.SetCropFrame(CropFrames.Fit(shape, _session.CropFrameNow)); _session.CropEditEnded(); }
        DrawCrop();
    }

    private void OnSwapShape(object sender, RoutedEventArgs e) => TurnCrop();

    private void OnCropReset(object sender, RoutedEventArgs e)
    {
        _session.BeginCropEdit();
        _cropAspect = PictureRatio;
        AspectButton.Content = "Original";
        _session.SetCropFrame(CropFrame.Whole);
        CropAngle.Value = 0;
        _session.CropEditEnded();
        DrawCrop();
    }

    private (double X, double Y) CropUnit(Windows.Foundation.Point p, MaskGeometry.Rect r) =>
        (Math.Clamp((p.X - r.X) / r.W, 0, 1), Math.Clamp((p.Y - r.Y) / r.H, 0, 1));

    private (Windows.Foundation.Point From, Windows.Foundation.Point To)? _levelLine;

    private void OnCropPressed(object sender, PointerRoutedEventArgs e)
    {
        if (!_session.CropActive || _pixelWidth <= 0 || e.GetCurrentPoint(CropCanvas).Properties.IsMiddleButtonPressed) return;
        var r = CropArea();
        if (r.W <= 0) return;
        if (LevelButton.IsChecked == true)
        {
            var at = e.GetCurrentPoint(CropCanvas).Position;
            _levelLine = (at, at);
            CropCanvas.CapturePointer(e.Pointer);
            e.Handled = true;
            return;
        }
        var start = CropUnit(e.GetCurrentPoint(CropCanvas).Position, r);
        var cur = _session.CropFrameNow;
        var handle = CropFrames.Hit(cur, start, 12 / Math.Max(Math.Min(r.W, r.H), 1));
        _session.BeginCropEdit();
        if (handle is null)
        {
            // outside the frame: a new one grows from here
            cur = new CropFrame(start.X, start.Y, Math.Min(start.X + CropFrames.MinSide, 1), Math.Min(start.Y + CropFrames.MinSide, 1));
            handle = CropHandle.BottomRight;
        }
        _cropHeld = (handle.Value, cur, start);
        CropCanvas.CapturePointer(e.Pointer);
        e.Handled = true;
    }

    private void OnCropMoved(object sender, PointerRoutedEventArgs e)
    {
        if (_levelLine is { } line)
        {
            _levelLine = (line.From, e.GetCurrentPoint(CropCanvas).Position);
            DrawCrop();
            e.Handled = true;
            return;
        }
        if (_cropHeld is not { } held) return;
        var now = CropUnit(e.GetCurrentPoint(CropCanvas).Position, CropArea());
        _session.SetCropFrame(CropFrames.Drag(held.Start, held.Handle, held.From, now, CropShape));
        DrawCrop();
        e.Handled = true;
    }

    private void OnCropReleased(object sender, PointerRoutedEventArgs e)
    {
        if (_levelLine is { } line)
        {
            _levelLine = null;
            CropCanvas.ReleasePointerCaptures();
            if (CropGuides.LevelTurn(line.To.X - line.From.X, line.To.Y - line.From.Y) is { } turn)
            {
                LevelButton.IsChecked = false;
                CropAngle.Value = Math.Clamp(CropAngle.Value + turn, -45, 45);
            }
            DrawCrop();
            return;
        }
        if (_cropHeld is null) return;
        _cropHeld = null;
        CropCanvas.ReleasePointerCaptures();
        _session.CropEditEnded();
    }

    /// <summary>The frame over the picture: the part outside dimmed, a rule-of-thirds grid inside, a handle on each corner and edge.</summary>
    private void DrawCrop()
    {
        CropCanvas.Children.Clear();
        if (!_session.CropActive || _pixelWidth <= 0) return;
        ShowCropSize();
        var shown = MaskRect();
        var r = CropArea();
        if (r.W <= 0) return;
        var f = _session.CropFrameNow;
        double fx = r.X + f.L * r.W, fy = r.Y + f.T * r.H, fw = f.Width * r.W, fh = f.Height * r.H;
        var white = new SolidColorBrush(Colors.White);
        var dim = new GeometryGroup { FillRule = FillRule.EvenOdd };
        dim.Children.Add(new RectangleGeometry { Rect = new Windows.Foundation.Rect(shown.X, shown.Y, shown.W, shown.H) });
        dim.Children.Add(new RectangleGeometry { Rect = new Windows.Foundation.Rect(fx, fy, fw, fh) });
        CropCanvas.Children.Add(new Microsoft.UI.Xaml.Shapes.Path { Data = dim, Fill = new SolidColorBrush(Color.FromArgb(102, 0, 0, 0)), IsHitTestVisible = false });
        var border = new Microsoft.UI.Xaml.Shapes.Rectangle { Width = fw, Height = fh, Stroke = white, StrokeThickness = 1.5, IsHitTestVisible = false };
        Canvas.SetLeft(border, fx); Canvas.SetTop(border, fy);
        CropCanvas.Children.Add(border);
        if (_straightening) DrawGuides(CropCanvas, fx, fy, fw, fh);
        if (_levelLine is { } level)
            CropCanvas.Children.Add(new Microsoft.UI.Xaml.Shapes.Line { X1 = level.From.X, Y1 = level.From.Y, X2 = level.To.X, Y2 = level.To.Y,
                Stroke = new SolidColorBrush(Colors.Yellow), StrokeThickness = 2, IsHitTestVisible = false });
        foreach (var (x1, y1, x2, y2) in CropGuides.Lines(_guide, fx, fy, fw, fh))
            CropCanvas.Children.Add(new Microsoft.UI.Xaml.Shapes.Line { X1 = x1, Y1 = y1, X2 = x2, Y2 = y2, Stroke = white, StrokeThickness = 0.75, Opacity = 0.45, IsHitTestVisible = false });
        foreach (var (hx, hy, s) in new[] { (fx, fy, 11.0), (fx + fw / 2, fy, 8), (fx + fw, fy, 11), (fx + fw, fy + fh / 2, 8),
                                            (fx + fw, fy + fh, 11), (fx + fw / 2, fy + fh, 8), (fx, fy + fh, 11), (fx, fy + fh / 2, 8) })
        {
            var h = new Microsoft.UI.Xaml.Shapes.Rectangle { Width = s, Height = s, Fill = white, Stroke = new SolidColorBrush(Color.FromArgb(128, 0, 0, 0)), StrokeThickness = 0.75, IsHitTestVisible = false };
            Canvas.SetLeft(h, hx - s / 2); Canvas.SetTop(h, hy - s / 2);
            CropCanvas.Children.Add(h);
        }
    }

    /// <summary>Count the preview's pixels; the newest picture wins.</summary>
    private async Task UpdateHistogramAsync(byte[] png)
    {
        var mine = ++_histSeq;
        try
        {
            using var stream = new InMemoryRandomAccessStream();
            await stream.WriteAsync(png.AsBuffer());
            stream.Seek(0);
            var decoder = await BitmapDecoder.CreateAsync(stream);
            var w = (uint)Math.Min(decoder.PixelWidth, HistogramWidth);
            var h = (uint)Math.Max(1, decoder.PixelHeight * w / decoder.PixelWidth);
            var data = await decoder.GetPixelDataAsync(BitmapPixelFormat.Bgra8, BitmapAlphaMode.Ignore,
                new BitmapTransform { ScaledWidth = w, ScaledHeight = h }, ExifOrientationMode.IgnoreExifOrientation,
                ColorManagementMode.DoNotColorManage);
            var hist = await Task.Run(() => Histogram.Compute(data.DetachPixelData(), (int)w, (int)h, (int)w * 4, 4, redAt: 2));
            if (mine != _histSeq) return;
            _hist = hist;
            ToolTipService.SetToolTip(HistogramCanvas, string.Format(
                "{0:F1}% of the pixels are clipped to black, {1:F1}% to white",
                hist.ShadowFraction * 100, hist.HighlightFraction * 100));
            DrawHistogram();
            DrawCurve();
        }
        catch (Exception) { /* the picture is still shown; only the histogram is missing */ }
    }

    private void OnHistogramSize(object sender, SizeChangedEventArgs e) => DrawHistogram();

    private void DrawHistogram()
    {
        HistogramCanvas.Children.Clear();
        if (_hist is not { } hist) return;
        double width = HistogramCanvas.ActualWidth, height = HistogramCanvas.ActualHeight;
        if (width <= 0 || height <= 0) return;
        // a spike in the first or last bin (pure black or white) would flatten everything else
        double peak = new[] { hist.Red, hist.Green, hist.Blue }.Max(c => c[1..255].Max());
        if (peak <= 0) peak = hist.MaxCount;
        foreach (var (counts, color) in new[]
        {
            (hist.Red, Color.FromArgb(150, 242, 51, 51)), (hist.Green, Color.FromArgb(150, 51, 204, 77)),
            (hist.Blue, Color.FromArgb(150, 64, 102, 255)),
        })
        {
            var points = new PointCollection { new Windows.Foundation.Point(0, height) };
            for (var i = 0; i < 256; i++)
                points.Add(new Windows.Foundation.Point(i * width / 255, height - Math.Min(1.0, counts[i] / peak) * (height - 4)));
            points.Add(new Windows.Foundation.Point(width, height));
            HistogramCanvas.Children.Add(new Polygon { Points = points, Fill = new SolidColorBrush(color) });
        }
        foreach (var (x, sign, fraction, color) in new[]
        {
            (4.0, 1, hist.ShadowFraction, Color.FromArgb(255, 77, 128, 255)),
            (width - 4, -1, hist.HighlightFraction, Color.FromArgb(255, 255, 77, 77)),
        })
        {
            if (fraction <= ClipShown) continue;
            HistogramCanvas.Children.Add(new Polygon
            {
                Fill = new SolidColorBrush(color),
                Points = [new(x, 4), new(x + sign * 10, 4), new(x, 14)],
            });
        }
    }

    // -- keys -----------------------------------------------------------
    private async void OnKeyDown(object sender, KeyRoutedEventArgs e)
    {
        var focus = FocusManager.GetFocusedElement(XamlRoot);
        if (focus is TextBox) return;
        // the arrows nudge the selected curve point: they are not for stepping to another photo
        if (ReferenceEquals(focus, _curveCanvas) && _curveGrab is not null
            && e.Key is VirtualKey.Left or VirtualKey.Right or VirtualKey.Up or VirtualKey.Down) return;
        var ctrl = InputKeyboardSource.GetKeyStateForCurrentThread(VirtualKey.Control).HasFlag(Windows.UI.Core.CoreVirtualKeyStates.Down);
        var shift = InputKeyboardSource.GetKeyStateForCurrentThread(VirtualKey.Shift).HasFlag(Windows.UI.Core.CoreVirtualKeyStates.Down);
        // Alt and the arrows move what the open tool has selected (crop frame, spot or mask); with Shift they size it
        // (Ctrl for fine steps). Alt+Enter places a spot in the middle, for work without a pointer
        var alt = InputKeyboardSource.GetKeyStateForCurrentThread(VirtualKey.Menu).HasFlag(Windows.UI.Core.CoreVirtualKeyStates.Down);
        if (alt && e.Key is VirtualKey.Enter && PlacingSpots && _pixelWidth > 0)
        {
            e.Handled = true;
            var rect = MaskRect();
            if (_session.Spots.Add(rect.X + rect.W / 2, rect.Y + rect.H / 2, rect) is not null) { DrawMask(); _session.LocalsChanged(); }
            return;
        }
        if (alt && e.Key is VirtualKey.Left or VirtualKey.Right or VirtualKey.Up or VirtualKey.Down)
        {
            var (dx, dy) = e.Key switch { VirtualKey.Left => (-1, 0), VirtualKey.Right => (1, 0), VirtualKey.Up => (0, -1), _ => (0, 1) };
            if (CropButton.IsChecked == true)
            {
                e.Handled = true;
                _session.SetCropFrame(CropFrames.Nudge(_session.CropFrameNow, dx, dy, shift, ctrl));
                _session.CropEditEnded();
                DrawMask();
            }
            else if (PlacingSpots)
            {
                e.Handled = true;
                if (_session.Spots.Nudge(dx, dy, shift, ctrl)) { DrawMask(); _session.LocalsChanged(); }
            }
            else if (ShownMask is { } mask && MaskGeometry.Nudge(mask, dx, dy, shift, ctrl)) { e.Handled = true; DrawMask(); _session.LocalsChanged(); RebuildLocals(); }
            return;
        }
        var chord = (ctrl, alt, shift, e.Key) switch
        {
            (true, false, false, (VirtualKey)219) => "rotate_left",
            (true, false, false, (VirtualKey)221) => "rotate_right",
            (true, true, false, VirtualKey.V) => "previous",
            (true, false, true, VirtualKey.S) => "sync",
            (true, false, true, VirtualKey.E) => "export",
            _ => null,
        };
        if (chord is not null)
        {
            e.Handled = true;
            if (chord == "previous") await _host.ApplyPreviousAsync();
            else if (chord == "sync") await _host.SyncSettingsAsync();
            else if (chord == "export") await _host.ExportAgainAsync();
            else await _host.TransformAsync(chord, [Photo]);
            return;
        }
        if (!ctrl && !alt && _session.CropActive && e.Key is VirtualKey.X or VirtualKey.O)     // X is Reject everywhere else
        {
            e.Handled = true;
            if (e.Key == VirtualKey.X) TurnCrop(); else NextGuide();
            return;
        }
        if (ctrl)
        {
            if (e.Key == VirtualKey.Z) { e.Handled = true; await (shift ? _session.RedoAsync() : _session.UndoAsync()); }
            else if (e.Key == VirtualKey.Y) { e.Handled = true; await _session.RedoAsync(); }
            else if (e.Key == VirtualKey.E && !shift && !alt) { e.Handled = true; OnExport(this, e); }
            return;
        }
        // rating keys work with a slider focused too: it keeps the focus after a drag
        var c = e.Key switch
        {
            >= VirtualKey.Number0 and <= VirtualKey.Number9 => (char)('0' + (e.Key - VirtualKey.Number0)),
            >= VirtualKey.NumberPad0 and <= VirtualKey.NumberPad9 => (char)('0' + (e.Key - VirtualKey.NumberPad0)),
            VirtualKey.X => 'x',
            VirtualKey.P => 'p',
            _ => '\0',
        };
        if (c != '\0' && Culling.ActionFor(c) is { } action)
        {
            e.Handled = true;
            await _host.CullAsync([Photo], action);
            _host.AdvanceAfter([Photo]);
            return;
        }
        if (focus is ComboBox) return;     // its list uses the arrow keys
        switch (e.Key)
        {
            case VirtualKey.Z: e.Handled = true; SetZoom(!_session.Zoomed); break;
            case VirtualKey.I: e.Handled = true; InfoButton.IsChecked = InfoButton.IsChecked != true; OnInfoClick(this, new RoutedEventArgs()); break;
            case VirtualKey.Y: e.Handled = true; CompareButton.IsChecked = CompareButton.IsChecked != true; OnCompareClick(this, e); break;
            case VirtualKey.W: e.Handled = true; WbButton.IsChecked = WbButton.IsChecked != true; OnPickWhiteBalance(this, new RoutedEventArgs()); break;
            case VirtualKey.J: e.Handled = true; ClipButton.IsChecked = ClipButton.IsChecked != true; await ShowAsync(); break;
            case (VirtualKey)220: e.Handled = true; BeforeButton.IsChecked = BeforeButton.IsChecked != true; OnBeforeClick(this, e); break;
            case VirtualKey.C or VirtualKey.R: e.Handled = true; SetCropping(!_session.CropActive); break;
            case VirtualKey.L: e.Handled = true; _host.LightsOut(); break;
            case VirtualKey.Home or VirtualKey.End when focus is not Slider: e.Handled = true; _host.OpenEnd(e.Key == VirtualKey.End); break;
            case VirtualKey.Enter when _session.CropActive: e.Handled = true; SetCropping(false); break;
            case VirtualKey.Delete or VirtualKey.Back when _tool == "Heal": e.Handled = true; RemoveSpot(); break;
            case VirtualKey.Delete or VirtualKey.Back when _tool == "Masks": e.Handled = true; RemoveSelectedMask(); break;
            case VirtualKey.Escape when StopPicking(): e.Handled = true; break;
            case VirtualKey.Escape when _tool is not null: e.Handled = true; ShowTool(null); break;
            case VirtualKey.Escape when _session.CropActive: e.Handled = true; SetCropping(false); break;
            case VirtualKey.Escape: e.Handled = true; await CloseAsync(); break;
            case VirtualKey.Left or VirtualKey.Up when focus is not Slider: e.Handled = true; await StepPhotoAsync(-1); break;
            case VirtualKey.Right or VirtualKey.Down when focus is not Slider: e.Handled = true; await StepPhotoAsync(1); break;
            case VirtualKey.Add or (VirtualKey)187: e.Handled = true; ZoomBy(1, Scroller.ActualWidth / 2, Scroller.ActualHeight / 2); break;
            case VirtualKey.Subtract or (VirtualKey)189: e.Handled = true; ZoomBy(-1, Scroller.ActualWidth / 2, Scroller.ActualHeight / 2); break;
        }
    }
}

internal static class Look
{
    /// <summary>The shared look of a panel section: a rounded card on the page.</summary>
    public static Expander AsCard(this Expander e)
    {
        e.CornerRadius = (CornerRadius)Application.Current.Resources["CardRadius"];
        e.Background = (Brush)Application.Current.Resources["CardBackgroundFillColorDefaultBrush"];
        e.BorderBrush = (Brush)Application.Current.Resources["CardStrokeColorDefaultBrush"];
        e.BorderThickness = new Thickness(1);
        e.Padding = new Thickness(4, 0, 4, 4);
        return e;
    }
}
