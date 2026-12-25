using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Controls.Primitives;
using Microsoft.UI.Xaml.Markup;
using Microsoft.UI.Xaml.Media;
using Microsoft.UI.Xaml.Shapes;

namespace Lighthouse;

/// <summary>A tool of the row under the histogram: a picture with its name, and a dot when the photo was edited with it.</summary>
public sealed partial class ToolButton : ToggleButton
{
    private readonly List<Shape> _strokes = [], _fills = [];
    private readonly Ellipse _dot = new() { Width = 5, Height = 5, HorizontalAlignment = HorizontalAlignment.Right, VerticalAlignment = VerticalAlignment.Top, Visibility = Visibility.Collapsed };
    private readonly string _title;

    private static string Circle(double x, double y, double r) => FormattableString.Invariant($"M{x - r},{y} a{r},{r} 0 1 0 {2 * r},0 a{r},{r} 0 1 0 {-2 * r},0 ");

    // in a square of 18: what is drawn as lines, what is filled
    private static (string Lines, string Fill) Shapes(string name) => name switch
    {
        "Crop" => ("M5,1 V13 H17 M1,5 H13 V17", ""),
        "Heal" => ("M4.2,5.4 H13.8 A3.2,3.2 0 0 1 17,8.6 V9.4 A3.2,3.2 0 0 1 13.8,12.6 H4.2 A3.2,3.2 0 0 1 1,9.4 V8.6 A3.2,3.2 0 0 1 4.2,5.4 Z M6,5.4 V12.6 M12,5.4 V12.6",
                   Circle(8, 8, 0.6) + Circle(10, 8, 0.6) + Circle(8, 10, 0.6) + Circle(10, 10, 0.6)),
        "Masks" => (Circle(9, 9, 7.7), Circle(9, 9, 4.6)),
        "Curve" => ("M3,15 C8,14.5 9.5,3.5 15,3", Circle(3, 15, 1.9) + Circle(15, 3, 1.9)),
        "Color" => ("M9,1.6 C11,5 14.2,8 14.2,11.4 A5.2,5.2 0 0 1 3.8,11.4 C3.8,8 7,5 9,1.6 Z", "M4,10 H14 L14.2,11.4 A5.2,5.2 0 0 1 3.8,11.4 Z"),
        _ => (Circle(9, 6.2, 4.6) + Circle(6, 11.4, 4.6) + Circle(12, 11.4, 4.6), ""),
    };

    private static Microsoft.UI.Xaml.Shapes.Path Draw(string data) => new() { Data = (Geometry)XamlBindingHelper.ConvertValue(typeof(Geometry), data) };

    public ToolButton(string name, string title, string? key = null)
    {
        _title = title;
        Tag = title;
        Style = (Style)Application.Current.Resources["QuietToggle"];
        Padding = new Thickness(0, 5, 0, 4);
        HorizontalAlignment = HorizontalAlignment.Stretch;
        ToolTipService.SetToolTip(this, key is null ? title : $"{title} ({key})");
        var icon = new Grid { Width = 18, Height = 18 };
        var (lines, fill) = Shapes(name);
        var line = Draw(lines);
        line.StrokeThickness = 1.4;
        line.StrokeLineJoin = PenLineJoin.Round;
        line.StrokeStartLineCap = line.StrokeEndLineCap = PenLineCap.Round;
        if (name == "Masks")
        {
            line.StrokeStartLineCap = line.StrokeEndLineCap = PenLineCap.Flat;
            line.StrokeDashArray = [1.5, 1.38];         // twelve dashes, in line widths
        }
        _strokes.Add(line);
        icon.Children.Add(line);
        if (fill.Length > 0)
        {
            var solid = Draw(fill);
            _fills.Add(solid);
            icon.Children.Add(solid);
        }
        if (name == "Heal") icon.RenderTransform = new RotateTransform { Angle = -45, CenterX = 9, CenterY = 9 };
        _fills.Add(_dot);
        var stack = new StackPanel { Spacing = 3 };
        stack.Children.Add(icon);
        stack.Children.Add(new TextBlock { Text = name, FontSize = 11, FontWeight = Microsoft.UI.Text.FontWeights.SemiBold, HorizontalAlignment = HorizontalAlignment.Center });
        var all = new Grid { Width = 46 };
        all.Children.Add(stack);
        all.Children.Add(_dot);
        Content = all;
        Checked += (_, _) => Paint();
        Unchecked += (_, _) => Paint();
        Paint();
        SetEdited(false);
    }

    // shapes do not take the color of the text around them; the styles follow the theme
    private void Paint()
    {
        var on = IsChecked == true ? "On" : "";
        foreach (var s in _strokes) s.Style = (Style)Application.Current.Resources["ToolLine" + on];
        foreach (var s in _fills) s.Style = (Style)Application.Current.Resources[(s == _dot ? "ToolDot" : "ToolFill") + on];
    }

    /// <summary>Show whether the photo has edits made with this tool.</summary>
    public void SetEdited(bool on)
    {
        _dot.Visibility = on ? Visibility.Visible : Visibility.Collapsed;
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(this, on ? _title + ", has edits" : _title);
    }
}
