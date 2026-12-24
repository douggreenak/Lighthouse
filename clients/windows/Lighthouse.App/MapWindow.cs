using System.Runtime.InteropServices.WindowsRuntime;
using System.Text.Json.Nodes;
using Lighthouse.Core;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;

namespace Lighthouse;

/// <summary>The photos that have a position as pins on OpenStreetMap (Leaflet in a WebView2). Select photos in the
/// library, press Place, and click the map where they were taken; a pin selects its photo.</summary>
public sealed class MapWindow : Window
{
    private readonly EngineClient _engine;
    private readonly Func<List<int>> _selected;
    private readonly Action<List<int>> _select;
    private readonly WebView2 _web = new();
    private readonly TextBlock _status = new() { Margin = new Thickness(12, 6, 12, 6) };
    private bool _ready;

    public MapWindow(EngineClient engine, Func<List<int>> selected, Action<List<int>> select)
    {
        _engine = engine; _selected = selected; _select = select;
        Title = "Map";
        var place = new Button { Content = "Place selected photos…" };
        var clear = new Button { Content = "Remove position", Margin = new Thickness(8, 0, 0, 0) };
        place.Click += (_, _) => Place();
        clear.Click += async (_, _) => await SetAsync(clear: true);
        var bar = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(8) };
        bar.Children.Add(place); bar.Children.Add(clear);
        var saved = new Button { Content = "Saved places", Margin = new Thickness(8, 0, 0, 0) };
        ToolTipService.SetToolTip(saved, "Name a spot once, then give it to other photos");
        var list = new StackPanel { Spacing = 4, MinWidth = 260 };
        var flyout = new Flyout { Content = list };
        flyout.Opening += (_, _) => FillPlaces(list, flyout);
        saved.Flyout = flyout;
        bar.Children.Add(saved);
        var root = new Grid();
        root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        root.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
        root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        Grid.SetRow(_web, 1); Grid.SetRow(_status, 2);
        root.Children.Add(bar); root.Children.Add(_web); root.Children.Add(_status);
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(_web, "Map of photo locations");
        Content = root;
        AppWindow.Resize(new Windows.Graphics.SizeInt32(1100, 760));
        Activate();
        _ = StartAsync();
    }

    private async Task StartAsync()
    {
        await _web.EnsureCoreWebView2Async();
        // OpenStreetMap's tile servers refuse a client that does not say what it is
        _web.CoreWebView2.Settings.UserAgent += " Lighthouse/" + (typeof(MapWindow).Assembly.GetName().Version?.ToString(3) ?? "0") + " (photo library; https://github.com/douggreenak/Lighthouse)";
        _web.CoreWebView2.WebMessageReceived += (_, e) => OnMessage(e.TryGetWebMessageAsString());
        // a page with a real origin sends a Referer, which the tile servers also look for (a string page has none)
        var dir = Path.Combine(Path.GetTempPath(), "LighthouseMap");
        Directory.CreateDirectory(dir);
        File.WriteAllText(Path.Combine(dir, "map.html"), Location.MapHtml());
        _web.CoreWebView2.SetVirtualHostNameToFolderMapping("lighthouse.map", dir, Microsoft.Web.WebView2.Core.CoreWebView2HostResourceAccessKind.Allow);
        _web.CoreWebView2.Navigate("https://lighthouse.map/map.html");
    }

    /// <summary>For screenshots: the map as a PNG file, once it has had time to load its tiles.</summary>
    public async Task CaptureAsync(string path, int waitMs)
    {
        await Task.Delay(waitMs);
        using var fs = File.Create(path);
        await _web.CoreWebView2.CapturePreviewAsync(Microsoft.Web.WebView2.Core.CoreWebView2CapturePreviewImageFormat.Png, fs.AsRandomAccessStream());
    }

    private async void OnMessage(string text)
    {
        var m = JsonNode.Parse(text);
        if (m?["ready"] is not null) { _ready = true; await ReloadAsync(); }
        else if (m?["pin"] is JsonArray ids) _select(ids.Select(i => i!.GetValue<int>()).ToList());
        else if (m?["place"] is JsonArray ll) await SetAsync(ll[0]!.GetValue<double>(), ll[1]!.GetValue<double>());
    }

    private readonly Places _places = new(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "Lighthouse", "places.json"));
    private List<Location> _rows = [];

    private void FillPlaces(StackPanel list, Flyout flyout)
    {
        list.Children.Clear();
        foreach (var p in _places.Items())
        {
            var row = new StackPanel { Orientation = Orientation.Horizontal, Spacing = 4 };
            var use = new Button { Content = p.Name, Width = 200 };
            ToolTipService.SetToolTip(use, "Give the selected photos this position");
            use.Click += async (_, _) =>
            {
                flyout.Hide();
                if (_selected().Count == 0) _status.Text = "Select the photos to place first";
                else await SetAsync(p.Latitude, p.Longitude);
            };
            var forget = new Button { Content = "\u2715" };
            Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(forget, "Forget " + p.Name);
            forget.Click += (_, _) => { _places.Remove(p.Name); FillPlaces(list, flyout); };
            row.Children.Add(use); row.Children.Add(forget);
            list.Children.Add(row);
        }
        var name = new TextBox { PlaceholderText = "Name the selected photo's spot" };
        var save = new Button { Content = "Save place" };
        save.Click += (_, _) =>
        {
            if (name.Text.Trim().Length == 0) return;
            var picked = _selected();
            if (_rows.FirstOrDefault(r => picked.Contains(r.Id)) is not { } at) _status.Text = "Select a photo that has a position, then name its spot";
            else { _places.Save(new Place(name.Text, at.Latitude, at.Longitude)); _status.Text = "Saved place " + name.Text.Trim(); }
            flyout.Hide();
        };
        list.Children.Add(name); list.Children.Add(save);
    }

    private async void Place()
    {
        if (_selected().Count == 0) { _status.Text = "Select the photos to place first"; return; }
        _status.Text = "Click the map where the selected photos were taken";
        await _web.CoreWebView2.ExecuteScriptAsync("setPlacing(true)");
    }

    private async Task SetAsync(double lat = 0, double lon = 0, bool clear = false)
    {
        var ids = _selected();
        if (ids.Count == 0) return;
        var args = new JsonObject { ["imgids"] = new JsonArray(ids.Select(i => (JsonNode)JsonValue.Create(i)!).ToArray()) };
        if (clear) args["clear"] = true; else { args["latitude"] = lat; args["longitude"] = lon; }
        await _engine.CallAsync("set_location", args);
        await ReloadAsync();
    }

    private async Task ReloadAsync()
    {
        if (!_ready) return;
        var r = await _engine.CallAsync("list_locations");
        if (r.IsError) { _status.Text = "Could not read the locations"; return; }
        var rows = Location.Parse(r.Text);
        _rows = rows;
        _status.Text = rows.Count == 0 ? "No photo has a position yet. Select some, press Place, and click the map."
                                       : $"{rows.Count} photo{(rows.Count == 1 ? "" : "s")} with a position";
        await _web.CoreWebView2.ExecuteScriptAsync("setPins(" + r.Text + ")");
    }
}
