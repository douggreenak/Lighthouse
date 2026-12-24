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

    /// <summary>For UI tests: a file DIR\NAME.snap asks for DIR\NAME.png, and one more picture for each open menu or dialog; close-menus.snap closes menus.</summary>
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
                    foreach (var popup in VisualTreeHelper.GetOpenPopupsForXamlRoot(Content.XamlRoot))
                        if (popup.Child is FrameworkElement { ActualWidth: > 1, ActualHeight: > 1 } child) await DrawAsync(child, $"{name}-pop{n++}.png");
                    File.Delete(ask);
                }
            }
            catch (Exception e) { File.WriteAllText(Path.Combine(dir, "snap-error.txt"), e.ToString()); }
            finally { busy = false; }
        };
        _snapTimer.Start();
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
