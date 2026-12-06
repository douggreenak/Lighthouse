namespace Lighthouse.Core;

/// <summary>Which photo a slideshow shows and when it moves on. The same rules as the Linux client's slideshow_state.py.</summary>
public sealed class SlideshowState<T>
{
    public static readonly int[] Intervals = [2, 3, 5, 8, 12];     // seconds a photo stays up

    private readonly List<T> _items;

    public SlideshowState(IEnumerable<T> items, int interval = 5, bool shuffle = false, bool loop = true, int? seed = null)
    {
        _items = items.ToList();
        if (shuffle)
        {
            var rng = seed is { } s ? new Random(s) : new Random();
            for (var i = _items.Count - 1; i > 0; i--) { var j = rng.Next(i + 1); (_items[i], _items[j]) = (_items[j], _items[i]); }
        }
        Loop = loop;
        Interval = Array.IndexOf(Intervals, interval) >= 0 ? interval : 5;
    }

    public int Index { get; private set; }
    public bool Loop { get; }
    public bool Playing { get; private set; } = true;
    public int Interval { get; set; }
    public IReadOnlyList<T> Items => _items;
    public T? Current => _items.Count > 0 ? _items[Index] : default;

    /// <summary>Move on one photo; false when a show that does not loop was already on its last.</summary>
    public bool Next()
    {
        if (_items.Count == 0) return false;
        if (Index + 1 < _items.Count) { Index++; return true; }
        if (Loop) { Index = 0; return true; }
        Playing = false;
        return false;
    }

    public bool Prev()
    {
        if (_items.Count == 0) return false;
        if (Index > 0) Index--;
        else if (Loop) Index = _items.Count - 1;
        return true;
    }

    public bool Toggle() => Playing = !Playing;

    public int Faster() => Interval = Intervals[Math.Max(Array.IndexOf(Intervals, Interval) - 1, 0)];
    public int Slower() => Interval = Intervals[Math.Min(Array.IndexOf(Intervals, Interval) + 1, Intervals.Length - 1)];

    /// <summary>The photo after this one, to fetch ahead of time; null at the end of a show that does not loop.</summary>
    public T? Upcoming() =>
        _items.Count == 0 ? default
        : Index + 1 < _items.Count ? _items[Index + 1]
        : Loop && _items.Count > 1 ? _items[0] : default;

    public string Position => _items.Count > 0 ? $"{Index + 1} / {_items.Count}" : "0 / 0";
}
