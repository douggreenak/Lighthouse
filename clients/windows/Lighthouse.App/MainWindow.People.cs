using System.Text.Json.Nodes;
using Lighthouse.Core;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media.Imaging;
using Windows.Storage.Streams;

namespace Lighthouse;

/// <summary>People: faces found on this computer, grouped by who they look like. A name given to a group becomes the keyword
/// people|name on its photos, so a person's photos are found the same way as anything else.</summary>
public sealed partial class MainWindow
{
    private async void OnPeople(object sender, RoutedEventArgs e)
    {
        if (_engine is not { } engine) return;
        var said = new TextBlock { TextWrapping = TextWrapping.Wrap, HorizontalAlignment = HorizontalAlignment.Center };
        var bar = new ProgressBar { Maximum = 1, Visibility = Visibility.Collapsed };
        var get = new Button { Content = "Download", HorizontalAlignment = HorizontalAlignment.Center, Visibility = Visibility.Collapsed };
        var list = new StackPanel { Spacing = 10 };
        var body = new StackPanel { Spacing = 14, Width = 480 };
        foreach (UIElement child in new UIElement[] { said, bar, get }) body.Children.Add(child);
        body.Children.Add(new ScrollViewer { Content = list, Height = 440, Padding = new Thickness(0, 0, 14, 0) });
        var dialog = new ContentDialog { Title = "People", Content = body, XamlRoot = Content.XamlRoot, CloseButtonText = "Done" };
        var closed = false;
        dialog.Closed += (_, _) => closed = true;
        string? show = null;

        async Task<JsonNode> Ask(JsonObject args)
        {
            var r = await engine.CallAsync("faces", args);
            return !r.IsError && r.Json is { } answer ? answer : throw new EngineException(r.Text);
        }

        async Task Read()
        {
            var groups = (JsonArray)await Ask(new JsonObject { ["action"] = "groups" });
            list.Children.Clear();
            said.Text = groups.Count == 0 ? "No faces were found in these photos." : "";
            said.Visibility = groups.Count == 0 ? Visibility.Visible : Visibility.Collapsed;
            bar.Visibility = Visibility.Collapsed;
            foreach (var group in groups.Take(200))
            {
                var faces = (JsonArray)group!["faces"]!;
                var row = new Grid { ColumnSpacing = 10 };
                foreach (var width in new[] { new GridLength(164), new GridLength(1, GridUnitType.Star), GridLength.Auto })
                    row.ColumnDefinitions.Add(new ColumnDefinition { Width = width });
                var pictures = new StackPanel { Orientation = Orientation.Horizontal, Spacing = 4 };
                foreach (var face in faces.Where(f => f?["thumb"] is not null).Take(3))
                {
                    var picture = new BitmapImage();
                    using var stream = new InMemoryRandomAccessStream();
                    using (var writer = new DataWriter(stream.GetOutputStreamAt(0)))
                    {
                        writer.WriteBytes(Convert.FromBase64String(face!["thumb"]!.GetValue<string>()));
                        await writer.StoreAsync();
                    }
                    await picture.SetSourceAsync(stream);
                    pictures.Children.Add(new Image { Source = picture, Width = 52, Height = 52 });
                }
                row.Children.Add(pictures);
                var name = group["name"]!.GetValue<string>();
                var ids = faces.Select(f => f!["face"]!.GetValue<int>()).ToList();
                var photos = faces.Select(f => f!["imgid"]!.GetValue<int>()).Distinct().Count();
                var box = new TextBox { Text = name, PlaceholderText = "Who is this?" };
                Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(box, "Name of this person");
                box.KeyDown += async (_, k) =>
                {
                    if (k.Key != Windows.System.VirtualKey.Enter) return;
                    k.Handled = true;
                    try
                    {
                        await Ask(new JsonObject
                        {
                            ["action"] = "name", ["name"] = box.Text.Trim(),
                            ["faces"] = new JsonArray(ids.Select(i => (JsonNode)JsonValue.Create(i)!).ToArray()),
                        });
                        await Read();
                        await RefreshAsync(keepPlace: true);
                    }
                    catch (EngineException ex) { said.Text = "Could not save the name: " + ex.Message; said.Visibility = Visibility.Visible; }
                };
                var middle = new StackPanel { Spacing = 3, VerticalAlignment = VerticalAlignment.Center };
                middle.Children.Add(box);
                middle.Children.Add(new TextBlock { Text = $"{photos} photo{(photos == 1 ? "" : "s")}", Opacity = 0.7 });
                Grid.SetColumn(middle, 1);
                row.Children.Add(middle);
                var open = new Button { Content = "Show", IsEnabled = name.Length > 0, VerticalAlignment = VerticalAlignment.Center };
                ToolTipService.SetToolTip(open, name.Length > 0 ? "Show this person's photos" : "Give a name first");
                open.Click += (_, _) => { show = "people|" + name; dialog.Hide(); };
                Grid.SetColumn(open, 2);
                row.Children.Add(open);
                list.Children.Add(row);
            }
        }

        async Task Look(bool download)
        {
            try
            {
                said.Visibility = Visibility.Visible;
                said.Text = download ? "Downloading the face models\u2026" : "Looking for faces\u2026";
                if (download) await Ask(new JsonObject { ["action"] = "download" });
                else if ((await Ask(new JsonObject { ["action"] = "status" }))["ready"]?.GetValue<bool>() != true)
                {
                    said.Text = "Lighthouse can find the faces in your photos and group them by person. This happens on this computer: nothing is sent anywhere. It needs two small models (37 MB), downloaded once.";
                    get.Visibility = Visibility.Visible;
                    return;
                }
                var all = await engine.CallAsync("list_images");
                var ids = all.Json is JsonArray images ? images.Select(i => i!["imgid"]!.GetValue<int>()).ToList() : [];
                bar.Visibility = Visibility.Visible;
                for (var start = 0; start < ids.Count; start += 4)     // a few at a time: thumbnails are served in between
                {
                    if (closed) return;
                    said.Text = $"Looking for faces: {start} of {ids.Count} photos";
                    bar.Value = (double)start / ids.Count;
                    await Ask(new JsonObject
                    {
                        ["action"] = "scan",
                        ["imgids"] = new JsonArray(ids.Skip(start).Take(4).Select(i => (JsonNode)JsonValue.Create(i)!).ToArray()),
                    });
                }
                await Read();
            }
            catch (EngineException ex)
            {
                said.Visibility = Visibility.Visible;
                said.Text = "Could not look for faces: " + ex.Message;
                bar.Visibility = Visibility.Collapsed;
            }
        }

        get.Click += async (_, _) => { get.Visibility = Visibility.Collapsed; await Look(true); };
        dialog.Opened += async (_, _) => await Look(false);
        await dialog.ShowInTurnAsync();
        closed = true;
        if (show is null) return;
        _roll = null; _view = null; _tag = show;
        TitleText.Text = show["people|".Length..];
        await LoadPhotosAsync();
    }
}
