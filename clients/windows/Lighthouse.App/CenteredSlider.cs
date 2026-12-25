using Microsoft.UI;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media;
using Windows.UI;

namespace Lighthouse;

/// <summary>A slider whose colored bar grows from its neutral value. WinUI's starts at the left end, so one with its
/// neutral value in the middle looked half filled when nobody had touched it.</summary>
internal static class CenteredSlider
{
    private const double Thumb = 20;       // its middle stays this far / 2 from the ends of the track

    public static void GrowFrom(this Slider slider, double neutral)
    {
        if (neutral <= slider.Minimum || new Windows.UI.ViewManagement.AccessibilitySettings().HighContrast) return;
        // the track is drawn as plain, bar, plain: each piece begins and ends with a stop of its own color
        var stops = Enumerable.Range(0, 6).Select(_ => new GradientStop()).ToArray();
        var brush = new LinearGradientBrush { StartPoint = new Windows.Foundation.Point(0, 0), EndPoint = new Windows.Foundation.Point(1, 0) };
        foreach (var s in stops) brush.GradientStops.Add(s);
        stops[5].Offset = 1;
        var none = new SolidColorBrush(Colors.Transparent);
        foreach (var state in new[] { "", "PointerOver", "Pressed" })
        {
            slider.Resources["SliderTrackFill" + state] = brush;
            slider.Resources["SliderTrackValueFill" + state] = none;
        }

        double At(double value)
        {
            var part = (value - slider.Minimum) / (slider.Maximum - slider.Minimum);
            var width = slider.ActualWidth;
            return width > Thumb ? (Thumb / 2 + part * (width - Thumb)) / width : part;
        }
        void Move()
        {
            var (a, b) = (At(neutral), At(slider.Value));
            stops[1].Offset = stops[2].Offset = Math.Min(a, b);
            stops[3].Offset = stops[4].Offset = Math.Max(a, b);
        }
        void Paint()
        {
            var dark = slider.ActualTheme == ElementTheme.Dark;
            var plain = dark ? Color.FromArgb(0x8B, 255, 255, 255) : Color.FromArgb(0x72, 0, 0, 0);      // ControlStrongFillColorDefault
            var bar = (Color)Application.Current.Resources[dark ? "SystemAccentColorLight2" : "SystemAccentColorDark1"];
            for (var i = 0; i < stops.Length; i++) stops[i].Color = i is 2 or 3 ? bar : plain;
        }
        Paint();
        Move();
        slider.ActualThemeChanged += (_, _) => Paint();
        slider.SizeChanged += (_, _) => Move();
        slider.ValueChanged += (_, _) => Move();
    }
}
