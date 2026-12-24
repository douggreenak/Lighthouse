using Lighthouse.Core;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;

namespace Lighthouse;

/// <summary>Every setting of an HDR merge or a panorama in one place, and the choice of what happens to the source photos.
/// It opens again from a merged photo, to change a setting and make the merge again.</summary>
public sealed class MergeDialog
{
    private readonly ContentDialog _dialog;
    private readonly string _mode;
    private readonly Dictionary<string, FrameworkElement> _inputs = [];
    private readonly ComboBox _after = new() { HorizontalAlignment = HorizontalAlignment.Stretch };

    public MergeDialog(XamlRoot root, string mode, int count, IReadOnlyDictionary<string, double>? settings, bool hide, bool redo)
    {
        _mode = mode;
        var values = MergeSettings.Merged(mode, settings);
        var body = new StackPanel { Spacing = 12, Width = 460 };
        body.Children.Add(new TextBlock
        {
            TextWrapping = TextWrapping.Wrap, Opacity = 0.75,
            Text = redo ? $"The merge is made again from the same {count} photos with these settings; the picture is replaced."
                        : $"{count} photos will be combined into one. The photos themselves are never changed; the result is kept in the project.",
        });
        foreach (var f in MergeSettings.Fields(mode))
        {
            if (f.IsSwitch)
            {
                var t = new ToggleSwitch { Header = f.Label, IsOn = values[f.Key] != 0 };
                ToolTipService.SetToolTip(t, f.Help);
                _inputs[f.Key] = t;
                body.Children.Add(t);
            }
            else
            {
                var s = new Slider { Header = Shown(f, values[f.Key]), Minimum = f.Low, Maximum = f.High, StepFrequency = f.Step, Value = values[f.Key] };
                s.ValueChanged += (_, e) => s.Header = Shown(f, e.NewValue);
                ToolTipService.SetToolTip(s, f.Help);
                _inputs[f.Key] = s;
                body.Children.Add(s);
            }
        }
        _after.Header = "After merging";
        _after.Items.Add("Keep them in view");
        _after.Items.Add("Hide them");
        _after.SelectedIndex = hide ? 1 : 0;
        body.Children.Add(_after);
        _dialog = new ContentDialog
        {
            Title = (mode == "hdr" ? "HDR merge" : "Panorama") + (redo ? " settings" : ""),
            XamlRoot = root, DefaultButton = ContentDialogButton.Primary,
            PrimaryButtonText = redo ? "Make the merge again" : (mode == "hdr" ? "Merge" : "Stitch"),
            SecondaryButtonText = "Reset settings", CloseButtonText = "Cancel",
            Content = new ScrollViewer { Content = body, MaxHeight = 520 },
        };
        // "Reset settings" puts the defaults back and keeps the window open
        _dialog.SecondaryButtonClick += (_, e) =>
        {
            e.Cancel = true;
            foreach (var f in MergeSettings.Fields(mode))
            {
                if (_inputs[f.Key] is ToggleSwitch t) t.IsOn = f.Initial != 0;
                else if (_inputs[f.Key] is Slider s) s.Value = f.Initial;
            }
        };
    }

    private static string Shown(MergeField f, double value) => $"{f.Label}: {value.ToString(f.Step < 0.1 ? "0.00" : f.Step < 1 ? "0.0" : "0")}";

    /// <summary>The settings and whether to hide the sources, or null when the user cancelled.</summary>
    public async Task<(Dictionary<string, double> Settings, bool Hide)?> AskAsync()
    {
        if (await _dialog.ShowInTurnAsync() != ContentDialogResult.Primary) return null;
        var chosen = new Dictionary<string, double>();
        foreach (var f in MergeSettings.Fields(_mode))
            chosen[f.Key] = _inputs[f.Key] switch { ToggleSwitch t => t.IsOn ? 1 : 0, Slider s => Math.Round(s.Value, 3), _ => f.Initial };
        return (MergeSettings.Merged(_mode, chosen), _after.SelectedIndex == 1);
    }
}
