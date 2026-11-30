using System.ComponentModel;
using System.Runtime.InteropServices.WindowsRuntime;
using System.Text.Json.Nodes;
using Lighthouse.Core;
using Microsoft.UI;
using Microsoft.UI.Xaml.Media;
using Microsoft.UI.Xaml.Media.Imaging;
using Windows.Storage.Streams;

namespace Lighthouse;

/// <summary>One photo in the grid: what the engine knows about it, and its thumbnail once loaded.</summary>
public sealed class PhotoItem : INotifyPropertyChanged
{
    private const int ThumbSize = 256;

    private static readonly Dictionary<string, Windows.UI.Color> LabelColors = new()
    {
        ["red"] = Colors.Red, ["yellow"] = Colors.Gold, ["green"] = Colors.LimeGreen,
        ["blue"] = Colors.DodgerBlue, ["purple"] = Colors.MediumPurple,
    };

    private ImageSource? _thumbnail;
    private bool _requested;

    public PhotoItem(JsonNode info)
    {
        ImgId = info["imgid"]!.GetValue<int>();
        Path = info["path"]?.GetValue<string>() ?? "";
        Rating = info["rating"]?.GetValue<int>() ?? 0;
        Rejected = info["rejected"]?.GetValue<bool>() ?? false;
        LabelBrushes = (info["color_labels"] as JsonArray ?? new JsonArray())
            .Select(l => l?.GetValue<string>()?.ToLowerInvariant() ?? "")
            .Where(LabelColors.ContainsKey)
            .Select(l => (Brush)new SolidColorBrush(LabelColors[l]))
            .ToList();
    }

    public int ImgId { get; }
    public string Path { get; }
    public int Rating { get; }
    public bool Rejected { get; }
    public IReadOnlyList<Brush> LabelBrushes { get; }

    public string Name => System.IO.Path.GetFileName(Path);

    /// <summary>Five stars, or "rejected": the engine keeps the stars of a rejected photo.</summary>
    public string Stars => Rejected || Rating < 0 ? "rejected"
        : new string('★', Rating) + new string('☆', 5 - Rating);

    public ImageSource? Thumbnail
    {
        get => _thumbnail;
        private set { _thumbnail = value; PropertyChanged?.Invoke(this, new(nameof(Thumbnail))); }
    }

    public event PropertyChangedEventHandler? PropertyChanged;

    /// <summary>Ask the engine for the thumbnail, once. Call on the UI thread.</summary>
    public async Task LoadThumbnailAsync(EngineClient engine)
    {
        if (_requested) return;
        _requested = true;
        try
        {
            var r = await engine.CallAsync("thumbnail", new JsonObject { ["imgid"] = ImgId, ["size"] = ThumbSize });
            if (r.IsError || r.ImageBytes is not { } bytes) return;
            var bmp = new BitmapImage();
            using var stream = new InMemoryRandomAccessStream();
            await stream.WriteAsync(bytes.AsBuffer());
            stream.Seek(0);
            await bmp.SetSourceAsync(stream);
            Thumbnail = bmp;
        }
        catch (EngineException)
        {
            _requested = false;     // the engine went away; a later scroll may try again
        }
    }
}
