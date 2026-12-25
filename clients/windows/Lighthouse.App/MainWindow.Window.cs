using Lighthouse.Core;
using Microsoft.UI.Input;
using Microsoft.UI.Windowing;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Input;
using Windows.System;

namespace Lighthouse;

/// <summary>A strip to drag, with the pointer that says so (an element's pointer can only be set from inside it).</summary>
public sealed partial class Grip : Grid
{
    public Grip() => ProtectedCursor = InputSystemCursor.Create(InputSystemCursorShape.SizeNorthSouth);
}

/// <summary>The window itself: its remembered size, the keys that work everywhere, and the height of the filmstrip.</summary>
public sealed partial class MainWindow
{
    // -- size --------------------------------------------------------------
    private void RestoreWindow()
    {
        var size = _windowSize ?? new Windows.Graphics.SizeInt32(1280, 800);
        var kept = Prefs.GetString("window").Split('x');
        if (_windowSize is null && kept.Length == 2 && int.TryParse(kept[0], out var w) && int.TryParse(kept[1], out var h) && w >= 640 && h >= 480)
        {
            var screen = DisplayArea.GetFromWindowId(AppWindow.Id, DisplayAreaFallback.Primary).WorkArea;
            size = new Windows.Graphics.SizeInt32(Math.Min(w, screen.Width), Math.Min(h, screen.Height));
        }
        AppWindow.Resize(size);
        if (_windowSize is null && Prefs.GetBool("maximized") && AppWindow.Presenter is OverlappedPresenter p) p.Maximize();
    }

    private void RememberWindow()
    {
        if (_screenshot is not null || AppWindow.Presenter is not OverlappedPresenter p || p.State == OverlappedPresenterState.Minimized) return;
        var big = p.State == OverlappedPresenterState.Maximized;
        Prefs.Set("maximized", big);
        if (!big) Prefs.Set("window", $"{AppWindow.Size.Width}x{AppWindow.Size.Height}");
    }

    // -- keys that work wherever the focus is --------------------------------
    private void ToggleFullScreen() =>
        AppWindow.SetPresenter(AppWindow.Presenter.Kind == AppWindowPresenterKind.FullScreen ? AppWindowPresenterKind.Default : AppWindowPresenterKind.FullScreen);

    private void OnFullScreenMenu(object sender, RoutedEventArgs e) => ToggleFullScreen();

    private static bool Held(VirtualKey key) =>
        InputKeyboardSource.GetKeyStateForCurrentThread(key).HasFlag(Windows.UI.Core.CoreVirtualKeyStates.Down);

    private bool _paneHidden;       // by Tab

    /// <summary>The folders step aside while editing in a smaller window, where the photo needs the room.</summary>
    private void FitPane() => Nav.IsPaneVisible = !_paneHidden && !(_editor is not null && Nav.ActualWidth < 1500);

    private async void OnWindowKey(object sender, KeyRoutedEventArgs e)
    {
        bool ctrl = Held(VirtualKey.Control), alt = Held(VirtualKey.Menu), shift = Held(VirtualKey.Shift);
        if (e.Key == VirtualKey.F11) { e.Handled = true; ToggleFullScreen(); return; }
        if (e.Key == VirtualKey.F1 || (ctrl && e.Key == (VirtualKey)191)) { e.Handled = true; OnShortcuts(this, e); return; }
        if (e.Key == VirtualKey.F8 && _editor is not null) { e.Handled = true; _editor.TogglePanel(); return; }
        if (ctrl || alt || Welcome.Visibility == Visibility.Visible) return;
        var focus = FocusManager.GetFocusedElement(Content.XamlRoot);
        if (focus is TextBox) return;
        if (_editor is not null)
        {
            if (e.Key == VirtualKey.Tab && !shift && focus is null or GridViewItem or GridView or ScrollViewer or EditorView)
            {
                e.Handled = true;
                _editor.TogglePanel();
            }
            // the arrows always change the photo, even right after a slider was dragged
            else if (!shift && focus is Slider && e.Key is VirtualKey.Left or VirtualKey.Right or VirtualKey.Up or VirtualKey.Down)
            {
                e.Handled = true;
                await _editor.StepAsync(e.Key is VirtualKey.Left or VirtualKey.Up ? -1 : 1);
            }
        }
        else if (e.Key == VirtualKey.Tab && !shift && focus is null or GridViewItem or GridView)
        {
            e.Handled = true;
            _paneHidden = Nav.IsPaneVisible;
            FitPane();
        }
    }

    public async Task<string?> PickPresetFileAsync()
    {
        var picker = new Windows.Storage.Pickers.FileOpenPicker { SuggestedStartLocation = Windows.Storage.Pickers.PickerLocationId.DocumentsLibrary };
        picker.FileTypeFilter.Add(".dtstyle");
        WinRT.Interop.InitializeWithWindow.Initialize(picker, WinRT.Interop.WindowNative.GetWindowHandle(this));
        return (await picker.PickSingleFileAsync())?.Path;
    }

    // -- the filmstrip's height ----------------------------------------------
    private const double StripMin = 70, StripMax = 340;
    private (double Y, double Width)? _gripFrom;

    private void FitStrip()
    {
        if (double.TryParse(Prefs.GetString("strip"), System.Globalization.CultureInfo.InvariantCulture, out var kept))
            StripTileWidth = Math.Clamp(kept, StripMin, StripMax);
        SizeStrip();
    }

    private void SizeStrip()
    {
        GridRow.Height = new GridLength(Math.Round(StripTileWidth * 2 / 3) + 64);      // the picture, its stars, the padding and the scroll bar
        foreach (var photo in _photos)
            if (PhotoGrid.ContainerFromItem(photo) is GridViewItem c) SizeTile(c);
    }

    private void OnStripGripPressed(object sender, PointerRoutedEventArgs e)
    {
        _gripFrom = (e.GetCurrentPoint(null).Position.Y, StripTileWidth);
        ((UIElement)sender).CapturePointer(e.Pointer);
        e.Handled = true;
    }

    private void OnStripGripMoved(object sender, PointerRoutedEventArgs e)
    {
        if (_gripFrom is not { } from) return;
        StripTileWidth = Math.Clamp(from.Width + (from.Y - e.GetCurrentPoint(null).Position.Y) * 1.5, StripMin, StripMax);
        SizeStrip();
    }

    private void OnStripGripReleased(object sender, PointerRoutedEventArgs e)
    {
        if (_gripFrom is null) return;
        _gripFrom = null;
        ((UIElement)sender).ReleasePointerCapture(e.Pointer);
        Prefs.Set("strip", Math.Round(StripTileWidth).ToString(System.Globalization.CultureInfo.InvariantCulture));
    }
}
