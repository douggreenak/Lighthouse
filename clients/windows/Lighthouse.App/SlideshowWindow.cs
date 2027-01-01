using System.Runtime.InteropServices.WindowsRuntime;
using System.Text.Json.Nodes;
using Lighthouse.Core;
using Microsoft.UI;
using Microsoft.UI.Windowing;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Input;
using Microsoft.UI.Xaml.Media;
using Microsoft.UI.Xaml.Media.Imaging;
using Windows.Storage.Streams;
using Windows.System;

namespace Lighthouse;

/// <summary>The chosen photos full screen, one after another. Space plays and pauses, the arrow keys move,
/// + and - change the speed, Escape leaves.</summary>
public sealed class SlideshowWindow : Window
{
    private const int Size = 2000;     // a preview that is sharp on most screens and quick to make
    private readonly EngineClient _engine;
    private readonly SlideshowState<PhotoItem> _show;
    private readonly Image _image = new() { Stretch = Stretch.Uniform };
    private readonly TextBlock _caption = new() { Foreground = new SolidColorBrush(Colors.White), Margin = new Thickness(16, 0, 0, 12), HorizontalAlignment = HorizontalAlignment.Left, VerticalAlignment = VerticalAlignment.Bottom };
    private readonly TextBlock _help = new() { Text = "Space play/pause   \u2190 \u2192 move   + - speed   Esc leave", Foreground = new SolidColorBrush(Colors.White), Opacity = 0.7, Margin = new Thickness(0, 0, 16, 12), HorizontalAlignment = HorizontalAlignment.Right, VerticalAlignment = VerticalAlignment.Bottom };
    private readonly Dictionary<int, ImageSource> _images = new();
    private readonly DispatcherTimer _timer = new();
    private int _token;

    public SlideshowWindow(EngineClient engine, IEnumerable<PhotoItem> photos, bool shuffle)
    {
        _engine = engine;
        _show = new SlideshowState<PhotoItem>(photos, shuffle: shuffle);
        Title = "Slideshow";
        var root = new Grid { Background = new SolidColorBrush(Colors.Black), IsTabStop = true };
        root.Children.Add(_image);
        root.Children.Add(_caption);
        root.Children.Add(_help);
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(_image, "Slideshow photo");
        root.KeyDown += OnKey;
        root.Tapped += (_, _) => Step(1);
        Content = root;
        _timer.Tick += (_, _) => { _timer.Stop(); if (_show.Next()) Go(); else SetCaption(); };
        Closed += (_, _) => _timer.Stop();
        AppWindow.SetPresenter(AppWindowPresenterKind.FullScreen);
        Activate();
        root.Focus(FocusState.Programmatic);
        Go();
    }

    private void SetCaption() => _caption.Text = $"{_show.Current?.Name}   {_show.Position}{(_show.Playing ? "" : "   (paused)")}";

    private void Arm()
    {
        _timer.Stop();
        if (!_show.Playing) return;
        _timer.Interval = TimeSpan.FromSeconds(_show.Interval);
        _timer.Start();
    }

    private async void Go()
    {
        if (_show.Current is not { } photo) return;
        var token = ++_token;
        SetCaption();
        if (_images.TryGetValue(photo.ImgId, out var cached)) { _image.Source = cached; Arm(); }
        else
        {
            await FetchAsync(photo);
            if (token != _token) return;           // the user moved on while it was loading
            if (_images.TryGetValue(photo.ImgId, out var src)) _image.Source = src;
            Arm();                                  // a photo that could not be made is skipped by the timer like any other
        }
        if (_show.Upcoming() is { } next && !_images.ContainsKey(next.ImgId)) _ = FetchAsync(next);
        var keep = new[] { photo.ImgId, _show.Upcoming()?.ImgId ?? -1 };
        foreach (var k in _images.Keys.Where(k => !keep.Contains(k)).ToList()) _images.Remove(k);
    }

    private async Task FetchAsync(PhotoItem photo)
    {
        try
        {
            var r = await _engine.CallAsync("preview", ScreenColor.For(new JsonObject { ["imgid"] = photo.ImgId, ["size"] = Size, ["format"] = "jpeg" }));
            if (r.IsError || r.ImageBytes is not { } bytes) return;
            var bmp = new BitmapImage();
            using var stream = new InMemoryRandomAccessStream();
            await stream.WriteAsync(bytes.AsBuffer());
            stream.Seek(0);
            await bmp.SetSourceAsync(stream);
            _images[photo.ImgId] = bmp;
        }
        catch (EngineException) { }
    }

    private void Step(int direction)
    {
        if (direction > 0 ? _show.Next() : _show.Prev()) Go();
    }

    private void OnKey(object sender, KeyRoutedEventArgs e)
    {
        switch (e.Key)
        {
            case VirtualKey.Escape: Close(); break;
            case VirtualKey.Space: _show.Toggle(); SetCaption(); Arm(); break;
            case VirtualKey.Right or VirtualKey.Down or VirtualKey.PageDown: Step(1); break;
            case VirtualKey.Left or VirtualKey.Up or VirtualKey.PageUp: Step(-1); break;
            case VirtualKey.Add or (VirtualKey)187: _show.Faster(); Arm(); break;
            case VirtualKey.Subtract or (VirtualKey)189: _show.Slower(); Arm(); break;
            default: return;
        }
        e.Handled = true;
    }
}
