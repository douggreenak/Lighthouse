using System.Text.Json.Nodes;
using Lighthouse.Core;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Windows.ApplicationModel.DataTransfer;

namespace Lighthouse;

public sealed partial class MainWindow
{
    private static readonly string CompanionFile = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "Lighthouse", "companion.json");

    /// <summary>When the engine is up: start the web server if it was left on. If the saved port is taken (another
    /// Lighthouse is running) any free one will do.</summary>
    private async Task StartCompanionIfOnAsync()
    {
        if (_engine is null) return;
        var s = CompanionSettings.Load(CompanionFile);
        if (!s.On) return;
        try
        {
            var r = await _engine.CallAsync("remote_start", s.StartArguments());
            if (r.IsError) await _engine.CallAsync("remote_start", new JsonObject { ["port"] = 0, ["pin"] = s.Pin });
        }
        catch (EngineException) { /* the engine stopped: the window says so */ }
    }

    private async void OnCompanion(object sender, RoutedEventArgs e) => await ShowCompanionAsync();

    private async void OnQrCode(object sender, RoutedEventArgs e) => await ShowCompanionAsync(turnOn: true);

    /// <summary>A QR code from the engine's rows, black on the white margin cameras need.</summary>
    private static void DrawQr(Canvas canvas, IReadOnlyList<string> rows)
    {
        canvas.Children.Clear();
        if (rows.Count == 0) return;
        var cell = Math.Floor(canvas.Width / (rows.Count + 8));
        var dark = new Microsoft.UI.Xaml.Media.SolidColorBrush(Microsoft.UI.Colors.Black);
        for (var y = 0; y < rows.Count; y++)
            for (var x = 0; x < rows[y].Length; x++)
            {
                if (rows[y][x] != '1') continue;
                var run = 1;                                  // neighbors in one rectangle: fewer elements, no seams
                while (x + run < rows[y].Length && rows[y][x + run] == '1') run++;
                var r = new Microsoft.UI.Xaml.Shapes.Rectangle { Width = run * cell, Height = cell, Fill = dark };
                Canvas.SetLeft(r, (x + 4) * cell);
                Canvas.SetTop(r, (y + 4) * cell);
                canvas.Children.Add(r);
                x += run - 1;
            }
        var side = (rows.Count + 8) * cell;
        canvas.Clip = new Microsoft.UI.Xaml.Media.RectangleGeometry { Rect = new Windows.Foundation.Rect(0, 0, side, side) };
    }

    /// <summary>The tablet companion: switches the engine's web server on and shows where to point the tablet's browser.</summary>
    public async Task ShowCompanionAsync(bool turnOn = false)
    {
        if (_engine is null) return;
        var engine = _engine;
        var settings = CompanionSettings.Load(CompanionFile);
        var on = new ToggleSwitch { Header = "Allow a tablet to connect", OnContent = "On", OffContent = "Off" };
        var address = new TextBlock { IsTextSelectionEnabled = true, FontFamily = new Microsoft.UI.Xaml.Media.FontFamily("Consolas"), TextWrapping = TextWrapping.Wrap };
        var pin = new TextBlock { IsTextSelectionEnabled = true, FontFamily = new Microsoft.UI.Xaml.Media.FontFamily("Consolas"), FontSize = 24 };
        var count = new TextBlock { Opacity = 0.7 };
        var error = new TextBlock { Foreground = new Microsoft.UI.Xaml.Media.SolidColorBrush(Microsoft.UI.Colors.IndianRed), TextWrapping = TextWrapping.Wrap };
        var newPin = new Button { Content = "New PIN" };
        var copy = new Button { Content = "Copy address" };
        var details = new StackPanel { Spacing = 8, Visibility = Visibility.Collapsed };
        details.Children.Add(new TextBlock { Text = "Open this address in Safari", Opacity = 0.7 });
        details.Children.Add(address);
        details.Children.Add(new TextBlock { Text = "PIN", Opacity = 0.7, Margin = new Thickness(0, 6, 0, 0) });
        details.Children.Add(pin);
        details.Children.Add(new StackPanel { Orientation = Orientation.Horizontal, Spacing = 8, Children = { newPin, copy } });
        details.Children.Add(count);
        var canvas = new Canvas { Width = 222, Height = 222, HorizontalAlignment = HorizontalAlignment.Center,
                                  Background = new Microsoft.UI.Xaml.Media.SolidColorBrush(Microsoft.UI.Colors.White) };
        var link = new TextBlock { IsTextSelectionEnabled = true, TextWrapping = TextWrapping.Wrap, HorizontalAlignment = HorizontalAlignment.Center };
        var copyLink = new Button { Content = "Copy link", HorizontalAlignment = HorizontalAlignment.Center };
        var scan = new StackPanel { Spacing = 6, Visibility = Visibility.Collapsed };
        scan.Children.Add(canvas);
        scan.Children.Add(new TextBlock { Text = "Scan it with the camera: it opens the sliders and signs in.", Opacity = 0.7, HorizontalAlignment = HorizontalAlignment.Center });
        scan.Children.Add(link);
        scan.Children.Add(copyLink);
        var body = new StackPanel { Spacing = 12, Width = 440 };
        body.Children.Add(new TextBlock
        {
            TextWrapping = TextWrapping.Wrap,
            Text = "Use a tablet's browser as a box of sliders: move them, rate, and go back and forward, and watch the photo on this computer. It works on an iPad Air from 2013 on. "
                   + "The tablet must be on the same network as this computer. Only a browser that has the PIN can connect.",
        });
        body.Children.Add(on);
        body.Children.Add(scan);
        body.Children.Add(details);
        body.Children.Add(error);
        body.Children.Add(new TextBlock
        {
            TextWrapping = TextWrapping.Wrap, Opacity = 0.7, FontSize = 12,
            Text = "The connection is not encrypted, as on any home network page: use it on a network you trust. Windows may ask to allow Lighthouse through its firewall the first time: allow it on private networks.",
        });
        var dlg = new ContentDialog { Title = "iPad and tablet companion", XamlRoot = Content.XamlRoot, CloseButtonText = "Done", DefaultButton = ContentDialogButton.Close, Content = new ScrollViewer { Content = body } };

        CompanionStatus status = new(false, 0, "", [], 0);
        var quiet = true;
        void Show(CompanionStatus s)
        {
            status = s;
            quiet = true;
            on.IsOn = s.Running;
            quiet = false;
            details.Visibility = s.Running ? Visibility.Visible : Visibility.Collapsed;
            address.Text = s.Urls.Count > 0 ? string.Join("\n", s.Urls) : "This computer has no network address";
            pin.Text = s.Pin;
            count.Text = "Tablets connected: " + s.Clients;
            scan.Visibility = s.Running && s.Qr.Count > 0 ? Visibility.Visible : Visibility.Collapsed;
            link.Text = s.Link;
            DrawQr(canvas, s.Qr);
        }
        async Task Ask(string tool, JsonObject? args = null)
        {
            try
            {
                var r = await engine.CallAsync(tool, args);
                if (r.IsError) { error.Text = "The companion could not start: " + r.Text; Show(new(false, 0, "", [], 0)); settings = settings with { On = false }; settings.Save(CompanionFile); }
                else { error.Text = ""; Show(CompanionStatus.Parse(r.Text)); }
            }
            catch (EngineException ex) { error.Text = ex.Message; }
        }
        on.Toggled += async (_, _) =>
        {
            if (quiet) return;
            settings = CompanionSettings.Load(CompanionFile) with { On = on.IsOn };
            settings.Save(CompanionFile);
            if (on.IsOn) await Ask("remote_start", settings.StartArguments()); else await Ask("remote_stop");
        };
        newPin.Click += async (_, _) =>
        {
            settings = CompanionSettings.Load(CompanionFile) with { Pin = CompanionSettings.NewPin() };
            settings.Save(CompanionFile);
            await Ask("remote_stop");
            await Ask("remote_start", settings.StartArguments());
        };
        copy.Click += (_, _) =>
        {
            var package = new DataPackage();
            package.SetText(status.Urls.FirstOrDefault() ?? "");
            Clipboard.SetContent(package);
        };
        copyLink.Click += (_, _) =>
        {
            var package = new DataPackage();
            package.SetText(status.Link);
            Clipboard.SetContent(package);
        };
        if (turnOn)
        {
            settings = settings with { On = true };
            settings.Save(CompanionFile);
            await Ask("remote_start", settings.StartArguments());
        }
        else await Ask("remote_status");
        // tablets come and go while the window is open
        var timer = DispatcherQueue.CreateTimer();
        timer.Interval = TimeSpan.FromSeconds(3);
        timer.Tick += async (_, _) => { if (status.Running) await Ask("remote_status"); };
        timer.Start();
        try { await dlg.ShowInTurnAsync(); }
        finally { timer.Stop(); }
    }
}
