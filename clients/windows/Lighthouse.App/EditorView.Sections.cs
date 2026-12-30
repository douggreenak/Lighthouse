using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Windows.Storage;

namespace Lighthouse;

/// <summary>Fewer sections in the panel: one open at a time, and the unused ones hidden. Right-click a header.</summary>
public sealed partial class EditorView
{
    private readonly Dictionary<string, Expander> _expanders = [];

    private static readonly string ChoicesFile = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "Lighthouse", "sections.txt");

    /// <summary>"solo" and the ids of the hidden sections, one a line.</summary>
    private static HashSet<string> Choices()
    {
        try { return File.Exists(ChoicesFile) ? [.. File.ReadAllLines(ChoicesFile)] : []; }
        catch (IOException) { return []; }
    }

    private static void SaveChoices(HashSet<string> choices)
    {
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(ChoicesFile)!);
            File.WriteAllLines(ChoicesFile, choices);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { }      // not worth an error
    }

    private void AddSectionChoices(Expander expander, FrameworkElement header, string id, string title)
    {
        _expanders[id] = expander;
        expander.Visibility = Choices().Contains(id) ? Visibility.Collapsed : Visibility.Visible;
        expander.Expanding += (_, _) =>
        {
            if (!Choices().Contains("solo")) return;
            foreach (var other in _expanders.Values) if (other != expander) other.IsExpanded = false;
        };
        ToolTipService.SetToolTip(header, "Right-click to show fewer sections");
        var menu = new MenuFlyout();
        menu.Opening += (_, _) =>
        {
            menu.Items.Clear();
            var solo = new ToggleMenuFlyoutItem { Text = "One section at a time", IsChecked = Choices().Contains("solo") };
            solo.Click += (_, _) =>
            {
                var now = Choices();
                if (solo.IsChecked) now.Add("solo"); else now.Remove("solo");
                SaveChoices(now);
                if (solo.IsChecked) foreach (var other in _expanders.Values) other.IsExpanded = other == expander;
            };
            menu.Items.Add(solo);
            var hide = new MenuFlyoutItem { Text = "Hide " + title };
            hide.Click += (_, _) =>
            {
                var now = Choices();
                now.Add(id);
                SaveChoices(now);
                expander.Visibility = Visibility.Collapsed;
            };
            menu.Items.Add(hide);
            if (Choices().Any(c => c != "solo"))
            {
                var back = new MenuFlyoutItem { Text = "Show hidden sections" };
                back.Click += (_, _) =>
                {
                    SaveChoices(Choices().Contains("solo") ? ["solo"] : []);
                    foreach (var other in _expanders.Values) other.Visibility = Visibility.Visible;
                };
                menu.Items.Add(back);
            }
        };
        header.ContextFlyout = menu;
    }
}
