using System.Runtime.InteropServices.WindowsRuntime;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Media;
using Microsoft.UI.Xaml.Media.Imaging;
using Windows.Graphics.Imaging;
using Windows.Storage;

namespace Lighthouse;

public sealed partial class MainWindow
{
    private DispatcherTimer? _snapTimer;

    /// <summary>For UI tests: a file DIR\NAME.snap asks for DIR\NAME.png, and one more picture for each open menu or dialog, their places in DIR\NAME.places; close-menus.snap closes menus.
    /// DIR\ask.do has commands, one a line, and is deleted when they are done:
    ///   select NAME ...   the photos whose file names start so; `open NAME` opens one, `library` goes back to the grid
    ///   rate KEYS         rating, flag and label keys for the selected photos
    ///   set KEY VALUE     a slider of the open photo, as in exposure.exposure 0.5; `mset` is one of the selected mask
    ///   add KIND          gradient, radial, brush, luminance, combined or spot
    ///   crop SHAPE        opens the crop tool with that shape, as in 16:9; `curve` a gentle S; `reset` takes every edit away; `pick X Y` clicks the subject, in fractions of the photo</summary>
    private void WatchForSnaps(string dir)
    {
        var busy = false;
        _snapTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(200) };
        _snapTimer.Tick += async (_, _) =>
        {
            if (busy) return;
            busy = true;
            try
            {
                var lines = Path.Combine(dir, "ask.do");
                if (File.Exists(lines))
                {
                    foreach (var line in File.ReadAllLines(lines)) await DoAsync(line.Trim());
                    File.Delete(lines);
                }
                foreach (var ask in Directory.GetFiles(dir, "*.snap"))
                {
                    if (Path.GetFileName(ask) == "close-menus.snap")
                    {
                        foreach (var menu in VisualTreeHelper.GetOpenPopupsForXamlRoot(Content.XamlRoot))
                            if (menu.Child is Microsoft.UI.Xaml.Controls.MenuFlyoutPresenter or Microsoft.UI.Xaml.Controls.FlyoutPresenter) menu.IsOpen = false;
                        File.Delete(ask);
                        continue;
                    }
                    var name = Path.Combine(dir, Path.GetFileNameWithoutExtension(ask));
                    await DrawAsync(Content, name + ".png");
                    var n = 0;
                    var places = "";
                    foreach (var popup in VisualTreeHelper.GetOpenPopupsForXamlRoot(Content.XamlRoot))
                        if (popup.Child is FrameworkElement { ActualWidth: > 1, ActualHeight: > 1 } shown)
                        {
                            var child = shown;
                            // a flyout's own frame cannot be drawn to a picture, what is in it can
                            if (child is Microsoft.UI.Xaml.Controls.FlyoutPresenter { Content: FrameworkElement inner }) child = inner;
                            var at = child.TransformToVisual(null).TransformPoint(new Windows.Foundation.Point(0, 0));
                            places += $"{n} {(int)(at.X)} {(int)at.Y} {(int)popup.HorizontalOffset} {(int)popup.VerticalOffset} {child.GetType().Name}\n";
                            await DrawAsync(child, $"{name}-pop{n++}.png");
                        }
                    File.WriteAllText(name + ".places", places);
                    File.Delete(ask);
                }
            }
            catch (Exception e) { File.WriteAllText(Path.Combine(dir, "snap-error.txt"), e.ToString()); }
            finally { busy = false; }
        };
        _snapTimer.Start();
    }

    private async Task DoAsync(string line)
    {
        var words = line.Split(' ', StringSplitOptions.RemoveEmptyEntries);
        if (words.Length == 0) return;
        PhotoItem? Named(string name) => _photos.FirstOrDefault(p => Path.GetFileName(p.Path).StartsWith(name, StringComparison.OrdinalIgnoreCase));
        switch (words[0])
        {
            case "select":
                PhotoGrid.SelectedItems.Clear();
                foreach (var name in words[1..]) if (Named(name) is { } p) PhotoGrid.SelectedItems.Add(p);
                break;
            case "open": if (Named(words[1]) is { } one) OpenEditor(one); break;
            case "library": if (_editor is not null) await _editor.CloseAsync(); break;
            case "rate": foreach (var key in words[1]) if (Lighthouse.Core.Culling.ActionFor(key) is { } action) await CullAsync(SelectedPhotos().ToList(), action); break;
            default: if (_editor is not null) await _editor.DoForScreenshotAsync(words); break;
        }
    }

    private static async Task DrawAsync(UIElement what, string path)
    {
        var target = new RenderTargetBitmap();
        await target.RenderAsync(what);
        if (target.PixelWidth == 0) return;
        var pixels = await target.GetPixelsAsync();
        File.WriteAllBytes(path, []);
        var file = await StorageFile.GetFileFromPathAsync(path);
        using var stream = await file.OpenAsync(FileAccessMode.ReadWrite);
        var encoder = await BitmapEncoder.CreateAsync(BitmapEncoder.PngEncoderId, stream);
        encoder.SetPixelData(BitmapPixelFormat.Bgra8, BitmapAlphaMode.Premultiplied,
            (uint)target.PixelWidth, (uint)target.PixelHeight, 96, 96, pixels.ToArray());
        await encoder.FlushAsync();
    }
}
