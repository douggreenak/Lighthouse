using System.ComponentModel;
using System.Runtime.InteropServices.WindowsRuntime;
using System.Text.Json.Nodes;
using Lighthouse.Core;
using Microsoft.UI;
using Microsoft.UI.Xaml.Media;
using Microsoft.UI.Xaml.Media.Imaging;
using Windows.Storage.Streams;

namespace Lighthouse;

/// <summary>The grid's photos. A whole new list is one change: adding thousands one at a time froze the window.</summary>
public sealed class PhotoList : System.Collections.ObjectModel.ObservableCollection<PhotoItem>
{
    public void ReplaceAll(IReadOnlyList<PhotoItem> photos)
    {
        if (this.SequenceEqual(photos)) return;
        Items.Clear();
        foreach (var p in photos) Items.Add(p);
        OnPropertyChanged(new PropertyChangedEventArgs(nameof(Count)));
        OnPropertyChanged(new PropertyChangedEventArgs("Item[]"));
        OnCollectionChanged(new System.Collections.Specialized.NotifyCollectionChangedEventArgs(
            System.Collections.Specialized.NotifyCollectionChangedAction.Reset));
    }
}

/// <summary>One photo in the grid: what the engine knows about it, and its thumbnail once loaded.</summary>
public sealed class PhotoItem : INotifyPropertyChanged
{
    internal const int ThumbSize = 256;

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
        Flagged = info["flagged"]?.GetValue<bool>() ?? false;
        Taken = info["taken"]?.GetValue<long>() ?? 0;
        Version = info["version"]?.GetValue<int>() ?? 0;
        Stack = info["stack"]?.GetValue<int>() ?? 0;
        Labels = (info["color_labels"] as JsonArray ?? new JsonArray())
            .Select(l => l?.GetValue<string>()?.ToLowerInvariant() ?? "")
            .Where(LabelColors.ContainsKey).ToList();
    }

    public int ImgId { get; }
    public long Taken { get; private set; }  // when it was taken, only for ordering; 0 when the file does not say
    public int Version { get; }            // above 0 for a virtual copy
    public int Place { get; set; }          // where it comes in the grid's order
    public int Stack { get; private set; }  // the top photo of the stack it is in, 0 for none
    private int _stackCount;
    /// <summary>Above 0: this tile stands for, or heads, a stack of that many.</summary>
    public int StackCount
    {
        get => _stackCount;
        set
        {
            if (_stackCount == value) return;
            _stackCount = value;
            foreach (var n in new[] { nameof(StackText), nameof(StackShown) }) PropertyChanged?.Invoke(this, new(n));
        }
    }
    public string StackText => $"\u29c9 {StackCount}";
    public Microsoft.UI.Xaml.Visibility StackShown => StackCount > 0 ? Microsoft.UI.Xaml.Visibility.Visible : Microsoft.UI.Xaml.Visibility.Collapsed;
    public string Path { get; }
    public int Rating { get; private set; }
    public bool Rejected { get; private set; }
    public bool Flagged { get; private set; }
    public IReadOnlyList<string> Labels { get; private set; }

    public IReadOnlyList<Brush> LabelBrushes => Labels.Select(LabelBrush).ToList();

    internal static Brush LabelBrush(string label) => new SolidColorBrush(LabelColors[label]);

    /// <summary>What culling needs to know about this photo.</summary>
    public PhotoState State => new(ImgId, Rating, Rejected, Labels, Flagged);

    /// <summary>Show a new rating, reject flag and labels at once, before the engine has been asked.</summary>
    public void Apply(PhotoState state)
    {
        Rating = state.Rating;
        Rejected = state.Rejected;
        Flagged = state.Flagged;
        Labels = state.Labels.Where(LabelColors.ContainsKey).ToList();
        foreach (var n in new[] { nameof(Rating), nameof(Rejected), nameof(Flagged), nameof(Stars), nameof(LabelBrushes), nameof(AccessibleName) })
            PropertyChanged?.Invoke(this, new(n));
    }

    /// <summary>The same photo as a new listing has it: take over what changed, and have the thumbnail checked again.</summary>
    public void Refresh(PhotoItem listed)
    {
        Taken = listed.Taken;
        Stack = listed.Stack;
        if (Rating != listed.Rating || Rejected != listed.Rejected || Flagged != listed.Flagged || !Labels.SequenceEqual(listed.Labels))
            Apply(listed.State);
        _requested = false;
        _failed = false;
    }

    /// <summary>A thumbnail shown before for this photo: on screen at once, and still asked for again in case it changed.</summary>
    public void Reuse(ImageSource seen) => Thumbnail = seen;

    /// <summary>The picture changed: forget the thumbnail so the next scroll into view loads a new one.</summary>
    public void Invalidate() { _requested = false; _failed = false; PropertyChanged?.Invoke(this, new(nameof(Loading))); }

    /// <summary>Let a thumbnail that could not be made be asked for again, once its folder is back.</summary>
    public void Retry()
    {
        if (!_failed) return;
        _failed = _requested = false;
        PropertyChanged?.Invoke(this, new(nameof(Loading)));
    }

    private void Fail() { _failed = true; PropertyChanged?.Invoke(this, new(nameof(Loading))); }

    public string Name => System.IO.Path.GetFileName(Path);

    /// <summary>Five stars, or "rejected": the engine keeps the stars of a rejected photo.</summary>
    public string Stars => (Version > 0 ? $"\u29c9{Version} " : "") + (Flagged ? "\u2691 " : "") + (Rejected || Rating < 0 ? "rejected"
        : new string('★', Rating) + new string('☆', 5 - Rating));

    /// <summary>What a screen reader says for the thumbnail: "name, 3 stars, red label".</summary>
    public string AccessibleName =>
        string.Join(", ", new[] { Name, Rejected || Rating < 0 ? "rejected" : Rating == 0 ? "no stars" : $"{Rating} star{(Rating == 1 ? "" : "s")}" }
            .Concat(Labels.Select(l => l + " label")).Concat(Flagged ? ["flagged"] : []));

    public string CaptionTooltip => "Keys 0-5 rate, P flags, X rejects, 6-9 label";

    public ImageSource? Thumbnail
    {
        get => _thumbnail;
        private set { _thumbnail = value; PropertyChanged?.Invoke(this, new(nameof(Thumbnail))); PropertyChanged?.Invoke(this, new(nameof(Loading))); }
    }

    private bool _failed;

    /// <summary>True while the thumbnail has not arrived (and the engine has not said it cannot make one): the tile shows a wheel.</summary>
    public bool Loading => _thumbnail is null && !_failed;

    public event PropertyChangedEventHandler? PropertyChanged;

    /// <summary>Ask the engine for the thumbnail, once. Call on the UI thread.</summary>
    public async Task LoadThumbnailAsync(EngineClient engine)
    {
        if (_requested) return;
        _requested = true;
        try
        {
            var r = await engine.CallAsync("thumbnail", new JsonObject { ["imgid"] = ImgId, ["size"] = ThumbSize });
            if (r.IsError || r.ImageBytes is not { } bytes) { Fail(); return; }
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
