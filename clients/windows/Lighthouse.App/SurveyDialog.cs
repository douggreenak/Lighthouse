using System.Runtime.InteropServices.WindowsRuntime;
using Lighthouse.Core;
using Microsoft.UI;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Input;
using Microsoft.UI.Xaml.Media;
using Microsoft.UI.Xaml.Media.Imaging;
using System.Text.Json.Nodes;
using Windows.Storage.Streams;
using Windows.System;

namespace Lighthouse;

/// <summary>A few photos side by side, to choose between them. Click one or use the arrow keys to make it
/// current, then rate, reject or label it as in the grid; Delete drops it from the survey.</summary>
public sealed class SurveyDialog
{
    private const int Size = 900;
    private readonly MainWindow _window;
    private readonly EngineClient _engine;
    private readonly List<PhotoItem> _photos;
    private readonly Grid _row = new() { ColumnSpacing = 8 };
    private readonly Dictionary<int, ImageSource> _images = new();
    private ContentDialog _dialog = null!;
    private int _current;

    public SurveyDialog(MainWindow window, EngineClient engine, IEnumerable<PhotoItem> photos)
    {
        _window = window;
        _engine = engine;
        _photos = photos.Take(8).ToList();
    }

    public async Task ShowAsync(XamlRoot root)
    {
        var hint = new TextBlock
        {
            Text = "Click a photo, then 1-5 rate, X reject, 6-9 label, Delete drops it, Esc closes",
            Opacity = 0.7, Margin = new Thickness(0, 0, 0, 8),
        };
        var panel = new StackPanel { MinWidth = 1000, MinHeight = 520 };
        panel.Children.Add(hint);
        panel.Children.Add(_row);
        _dialog = new ContentDialog { Content = panel, CloseButtonText = "Done", XamlRoot = root, Title = "Survey" };
        _dialog.Resources["ContentDialogMaxWidth"] = 2400.0;
        _dialog.KeyDown += OnKey;
        Build();
        await _dialog.ShowAsync();
    }

    private void Build()
    {
        _row.Children.Clear();
        _row.ColumnDefinitions.Clear();
        for (var i = 0; i < _photos.Count; i++)
        {
            var photo = _photos[i];
            _row.ColumnDefinitions.Add(new ColumnDefinition());
            var image = new Image { Stretch = Stretch.Uniform, Height = 460 };
            if (_images.TryGetValue(photo.ImgId, out var src)) image.Source = src;
            else _ = LoadAsync(photo, image);
            var caption = new TextBlock { Text = $"{photo.Name}   {photo.Stars}", TextTrimming = TextTrimming.CharacterEllipsis };
            var stack = new StackPanel { Spacing = 4 };
            stack.Children.Add(image);
            stack.Children.Add(caption);
            var cell = new Border
            {
                Child = stack, Padding = new Thickness(6), BorderThickness = new Thickness(3), Tag = i,
                BorderBrush = new SolidColorBrush(i == _current ? Colors.DodgerBlue : Colors.Transparent),
                Background = new SolidColorBrush(Colors.Transparent),
            };
            var index = i;
            cell.Tapped += (_, _) => { _current = index; Refresh(); };
            Grid.SetColumn(cell, i);
            _row.Children.Add(cell);
        }
    }

    private void Refresh()
    {
        foreach (var child in _row.Children.OfType<Border>())
        {
            var i = (int)child.Tag;
            child.BorderBrush = new SolidColorBrush(i == _current ? Colors.DodgerBlue : Colors.Transparent);
            if (child.Child is StackPanel { Children: [_, TextBlock t] }) t.Text = $"{_photos[i].Name}   {_photos[i].Stars}";
        }
    }

    private async Task LoadAsync(PhotoItem photo, Image target)
    {
        try
        {
            var r = await _engine.CallAsync("preview", new JsonObject { ["imgid"] = photo.ImgId, ["size"] = Size });
            if (r.IsError || r.ImageBytes is not { } bytes) return;
            var bmp = new BitmapImage();
            using var stream = new InMemoryRandomAccessStream();
            await stream.WriteAsync(bytes.AsBuffer());
            stream.Seek(0);
            await bmp.SetSourceAsync(stream);
            _images[photo.ImgId] = bmp;
            target.Source = bmp;
        }
        catch (EngineException) { }
    }

    private async void OnKey(object sender, KeyRoutedEventArgs e)
    {
        switch (e.Key)
        {
            case VirtualKey.Left: _current = Math.Max(_current - 1, 0); Refresh(); e.Handled = true; return;
            case VirtualKey.Right: _current = Math.Min(_current + 1, _photos.Count - 1); Refresh(); e.Handled = true; return;
            case VirtualKey.Delete or VirtualKey.Back:
                e.Handled = true;
                if (_photos.Count > 1) { _photos.RemoveAt(_current); _current = Math.Min(_current, _photos.Count - 1); Build(); }
                else _dialog.Hide();
                return;
        }
        var c = e.Key switch
        {
            >= VirtualKey.Number0 and <= VirtualKey.Number9 => (char)('0' + (e.Key - VirtualKey.Number0)),
            >= VirtualKey.NumberPad0 and <= VirtualKey.NumberPad9 => (char)('0' + (e.Key - VirtualKey.NumberPad0)),
            VirtualKey.X => 'x',
            _ => '\0',
        };
        if (c != '\0' && Culling.ActionFor(c) is { } action)
        {
            e.Handled = true;
            await _window.CullAsync([_photos[_current]], action);
            Refresh();
        }
    }
}
