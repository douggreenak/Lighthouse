using System.Text.Json.Nodes;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media.Imaging;
using Windows.Storage;
using Windows.Storage.FileProperties;

namespace Lighthouse;

/// <summary>The video files beside the project's photos, played by the computer's own player. They are never developed.</summary>
public sealed partial class MainWindow
{
    private async void OnVideos(object sender, RoutedEventArgs e)
    {
        if (_engine is not { } engine) return;
        var said = new TextBlock { Text = "Looking for videos\u2026", TextWrapping = TextWrapping.Wrap };
        var list = new StackPanel { Spacing = 10 };
        var body = new StackPanel { Spacing = 10, Width = 480 };
        body.Children.Add(said);
        body.Children.Add(new ScrollViewer { Content = list, Height = 440, Padding = new Thickness(0, 0, 14, 0) });
        var dialog = new ContentDialog { Title = "Videos", Content = body, XamlRoot = Content.XamlRoot, CloseButtonText = "Done" };
        var closed = false;
        dialog.Closed += (_, _) => closed = true;
        dialog.Opened += async (_, _) =>
        {
            var r = await engine.CallAsync("list_videos");
            if (r.IsError || r.Json is not JsonArray videos)
            {
                said.Text = "Could not look for videos: " + r.Text;
                return;
            }
            said.Text = videos.Count == 0
                ? "No videos were found. Videos in the folders of your photos are listed here, and \u201cImport with copy\u201d brings them over from a card."
                : "";
            said.Visibility = videos.Count == 0 ? Visibility.Visible : Visibility.Collapsed;
            foreach (var video in videos.OrderByDescending(v => v!["modified"]!.GetValue<long>()).Take(500))
            {
                if (closed) return;
                var path = video!["path"]!.GetValue<string>();
                var row = new Grid { ColumnSpacing = 10 };
                foreach (var width in new[] { new GridLength(80), new GridLength(1, GridUnitType.Star), GridLength.Auto })
                    row.ColumnDefinitions.Add(new ColumnDefinition { Width = width });
                var picture = new Image { Width = 80, Height = 48 };
                row.Children.Add(picture);
                var day = DateTimeOffset.FromUnixTimeSeconds(video["modified"]!.GetValue<long>()).LocalDateTime.ToShortDateString();
                var middle = new StackPanel { VerticalAlignment = VerticalAlignment.Center };
                middle.Children.Add(new TextBlock { Text = Path.GetFileName(path), TextTrimming = TextTrimming.CharacterEllipsis });
                middle.Children.Add(new TextBlock
                {
                    Text = $"{day} \u00b7 {video["size"]!.GetValue<long>() / 1e6:F0} MB \u00b7 {Path.GetFileName(Path.GetDirectoryName(path))}",
                    Opacity = 0.7, FontSize = 12, TextTrimming = TextTrimming.CharacterEllipsis,
                });
                Grid.SetColumn(middle, 1);
                row.Children.Add(middle);
                var play = new Button { Content = "Play", VerticalAlignment = VerticalAlignment.Center };
                play.Click += async (_, _) =>
                {
                    try { await Windows.System.Launcher.LaunchFileAsync(await StorageFile.GetFileFromPathAsync(path)); }
                    catch (Exception ex) { said.Text = "Could not play it: " + ex.Message; said.Visibility = Visibility.Visible; }
                };
                Grid.SetColumn(play, 2);
                row.Children.Add(play);
                list.Children.Add(row);
                try
                {
                    var file = await StorageFile.GetFileFromPathAsync(path);
                    using var thumb = await file.GetThumbnailAsync(ThumbnailMode.VideosView, 160);
                    if (thumb is not null)
                    {
                        var bitmap = new BitmapImage();
                        await bitmap.SetSourceAsync(thumb);
                        picture.Source = bitmap;
                    }
                }
                catch (Exception) { }      // no picture of it: the name says which it is
            }
        };
        await dialog.ShowInTurnAsync();
        closed = true;
    }
}
