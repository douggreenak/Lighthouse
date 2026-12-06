using Lighthouse.Core;
using Xunit;

namespace Lighthouse.Core.Tests;

public class SlideshowTests
{
    [Fact]
    public void A_looping_show_comes_round()
    {
        var s = new SlideshowState<int>([1, 2, 3], interval: 3);
        Assert.Equal(1, s.Current);
        Assert.Equal("1 / 3", s.Position);
        Assert.Equal(3, s.Interval);
        Assert.Equal(2, s.Upcoming());
        Assert.True(s.Next()); Assert.True(s.Next());
        Assert.Equal(3, s.Current);
        Assert.Equal(1, s.Upcoming());
        Assert.True(s.Next());
        Assert.Equal(1, s.Current);
        Assert.True(s.Prev());
        Assert.Equal(3, s.Current);
    }

    [Fact]
    public void A_show_that_does_not_loop_stops_on_the_last_photo()
    {
        var s = new SlideshowState<int>([1, 2], loop: false);
        Assert.True(s.Next());
        Assert.Equal(2, s.Current);
        Assert.Equal(0, s.Upcoming());
        Assert.False(s.Next());
        Assert.False(s.Playing);
        Assert.True(s.Prev());
        Assert.Equal(1, s.Current);
        Assert.True(s.Toggle());
        Assert.False(s.Toggle());
    }

    [Fact]
    public void Shuffle_keeps_every_photo_and_repeats_with_the_same_seed()
    {
        var a = new SlideshowState<int>([1, 2, 3, 4, 5, 6], shuffle: true, seed: 7);
        Assert.Equal([1, 2, 3, 4, 5, 6], a.Items.OrderBy(x => x));
        Assert.NotEqual([1, 2, 3, 4, 5, 6], a.Items);
        Assert.Equal(a.Items, new SlideshowState<int>([1, 2, 3, 4, 5, 6], shuffle: true, seed: 7).Items);
    }

    [Fact]
    public void Speed_stays_within_the_choices()
    {
        var s = new SlideshowState<int>([1], interval: 99);
        Assert.Equal(5, s.Interval);
        Assert.Equal(0, s.Upcoming());
        s.Interval = SlideshowState<int>.Intervals[0];
        Assert.Equal(2, s.Faster());
        Assert.Equal(3, s.Slower());
        s.Interval = SlideshowState<int>.Intervals[^1];
        Assert.Equal(12, s.Slower());
        var e = new SlideshowState<int>([]);
        Assert.False(e.Next()); Assert.False(e.Prev());
        Assert.Equal("0 / 0", e.Position);
    }
}
