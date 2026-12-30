using System.Text.Json.Nodes;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Windows.Storage.Pickers;
using WinRT.Interop;

namespace Lighthouse;

/// <summary>Photos on paper and on the web: a PDF of print layouts, which any viewer prints, or a folder holding a web
/// gallery.</summary>
public sealed partial class MainWindow
{
    private List<int> LayoutTargets()
    {
        var photos = SelectedPhotos() is { Count: > 0 } picked ? picked : _photos.ToList();
        if (photos.Count == 0) ShowToast("No photos to use.", InfoBarSeverity.Informational);
        return photos.Select(p => p.ImgId).ToList();
    }

    private static ComboBox Choice(string header, params (string Key, string Name)[] items)
    {
        var box = new ComboBox { Header = header, HorizontalAlignment = HorizontalAlignment.Stretch };
        foreach (var (key, name) in items) box.Items.Add(new ComboBoxItem { Tag = key, Content = name });
        box.SelectedIndex = 0;
        return box;
    }

    private async void OnPrintLayouts(object sender, RoutedEventArgs e)
    {
        var ids = LayoutTargets();
        if (_engine is null || ids.Count == 0) return;
        var layout = Choice("Layout", ("full", "One a page"), ("two", "Two a page"), ("four", "Four a page"), ("nine", "Nine a page"),
                            ("contact", "Contact sheet (20 a page)"), ("package", "Picture package (nine of each)"));
        var paper = Choice("Paper", ("letter", "Letter"), ("a4", "A4"), ("4x6", "4 \u00d7 6 in"), ("5x7", "5 \u00d7 7 in"),
                           ("8x10", "8 \u00d7 10 in"), ("11x17", "11 \u00d7 17 in"));
        var captions = new CheckBox { Content = "File names under the photos" };
        if (!await AskLayoutAsync("Print layouts", "Save as PDF\u2026", ids.Count, layout, paper, captions)) return;
        var picker = new FileSavePicker { SuggestedStartLocation = PickerLocationId.DocumentsLibrary, SuggestedFileName = "Photos" };
        picker.FileTypeChoices.Add("PDF", [".pdf"]);
        InitializeWithWindow.Initialize(picker, WindowNative.GetWindowHandle(this));
        if (await picker.PickSaveFileAsync() is not { } file) return;
        await MakeAsync("make_pages", new JsonObject
        {
            ["imgids"] = Numbers(ids), ["path"] = file.Path, ["layout"] = (string)((ComboBoxItem)layout.SelectedItem).Tag,
            ["paper"] = (string)((ComboBoxItem)paper.SelectedItem).Tag, ["captions"] = captions.IsChecked == true,
        }, file.Path);
    }

    private async void OnWebGallery(object sender, RoutedEventArgs e)
    {
        var ids = LayoutTargets();
        if (_engine is null || ids.Count == 0) return;
        var title = new TextBox { Header = "Title" };
        var captions = new CheckBox { Content = "Show file names" };
        if (!await AskLayoutAsync("Web gallery", "Choose a folder\u2026", ids.Count, title, captions)) return;
        if (await PickFolderAsync() is not { } folder) return;
        await MakeAsync("make_gallery", new JsonObject
        {
            ["imgids"] = Numbers(ids), ["folder"] = folder, ["title"] = title.Text.Trim(), ["captions"] = captions.IsChecked == true,
        }, Path.Combine(folder, "index.html"));
    }

    private static JsonArray Numbers(List<int> ids) => new(ids.Select(i => (JsonNode)JsonValue.Create(i)!).ToArray());

    private async Task<bool> AskLayoutAsync(string title, string action, int photos, params UIElement[] choices)
    {
        var body = new StackPanel { Spacing = 12, MinWidth = 340 };
        body.Children.Add(new TextBlock { Text = $"{photos} photo{(photos == 1 ? "" : "s")}", Opacity = 0.7 });
        foreach (var choice in choices) body.Children.Add(choice);
        var dialog = new ContentDialog
        {
            Title = title, Content = body, XamlRoot = Content.XamlRoot, PrimaryButtonText = action, CloseButtonText = "Cancel",
            DefaultButton = ContentDialogButton.Primary,
        };
        return await dialog.ShowInTurnAsync() == ContentDialogResult.Primary;
    }

    /// <summary>Run the tool, then open what it made with whatever the computer opens it with.</summary>
    private async Task MakeAsync(string tool, JsonObject args, string result)
    {
        if (_engine is null) return;
        ShowToast("Making it\u2026", InfoBarSeverity.Informational);
        var r = await _engine.CallAsync(tool, args);
        if (r.IsError)
        {
            ShowToast("Could not make it: " + r.Text, InfoBarSeverity.Error);
            return;
        }
        ShowToast("Saved " + result, InfoBarSeverity.Success);
        try { await Windows.System.Launcher.LaunchFileAsync(await Windows.Storage.StorageFile.GetFileFromPathAsync(result)); }
        catch (Exception) { }      // saved all the same
    }
}
