using System.Runtime.InteropServices.WindowsRuntime;
using System.Text.Json.Nodes;
using Lighthouse.Core;
using Microsoft.UI;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media;
using Microsoft.UI.Xaml.Media.Imaging;
using Windows.Storage.Streams;
using Windows.System;

namespace Lighthouse;

/// <summary>A second window with nothing but the photo being worked on, for another display. It follows the open or
/// selected photo and its edits; F11 fills the screen.</summary>
public sealed partial class MainWindow
{
    private Window? _secondScreen;

    private void OnSecondScreen(object sender, RoutedEventArgs e)
    {
        if (_secondScreen is not null) { _secondScreen.Activate(); return; }
        var window = new Window { Title = "Lighthouse: second screen" };
        var image = new Image { Stretch = Stretch.Uniform };
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(image, "The photo, large");
        var root = new Grid { Background = new SolidColorBrush(Colors.Black), IsTabStop = true };
        root.Children.Add(image);
        var timer = DispatcherQueue.CreateTimer();
        timer.Interval = TimeSpan.FromMilliseconds(1200);
        var busy = false;
        var shown = "";

        async void Look()
        {
            var photo = _editor?.Photo ?? SelectedPhotos().FirstOrDefault();
            if (busy || photo is null || _engine is not { } engine) return;
            busy = true;
            try
            {
                var history = await engine.CallAsync("get_history", new JsonObject { ["imgid"] = photo.ImgId });
                var state = $"{photo.ImgId} {history.Text}";
                if (state != shown)
                {
                    var r = await engine.CallAsync("preview", ScreenColor.For(new JsonObject { ["imgid"] = photo.ImgId, ["size"] = 2560, ["format"] = "jpeg" }));
                    if (!r.IsError && r.ImageBytes is { } bytes)
                    {
                        var bmp = new BitmapImage();
                        using var stream = new InMemoryRandomAccessStream();
                        await stream.WriteAsync(bytes.AsBuffer());
                        stream.Seek(0);
                        await bmp.SetSourceAsync(stream);
                        image.Source = bmp;
                        shown = state;
                    }
                }
            }
            catch (EngineException) { }      // the main window says what is wrong
            busy = false;
        }

        timer.Tick += (_, _) => Look();
        root.KeyDown += (_, k) =>
        {
            var full = window.AppWindow.Presenter.Kind == Microsoft.UI.Windowing.AppWindowPresenterKind.FullScreen;
            if (k.Key == VirtualKey.F11 || (k.Key == VirtualKey.Escape && full))
                window.AppWindow.SetPresenter(full ? Microsoft.UI.Windowing.AppWindowPresenterKind.Overlapped : Microsoft.UI.Windowing.AppWindowPresenterKind.FullScreen);
            else if (k.Key == VirtualKey.Escape) window.Close();
            else return;
            k.Handled = true;
        };
        window.Content = root;
        window.Closed += (_, _) => { timer.Stop(); _secondScreen = null; };
        _secondScreen = window;
        window.Activate();
        root.Focus(FocusState.Programmatic);
        timer.Start();
        Look();
    }
}
