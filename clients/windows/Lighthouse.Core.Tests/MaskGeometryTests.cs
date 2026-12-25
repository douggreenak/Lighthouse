using Lighthouse.Core;
using Xunit;

namespace Lighthouse.Core.Tests;

public class MaskGeometryTests
{
    private static readonly MaskGeometry.Rect Box = new(0, 0, 300, 200);

    [Fact]
    public void FitsAPictureIntoItsView()
    {
        var r = MaskGeometry.Fit(400, 400, 300, 200);
        Assert.Equal(400, r.W, 6);
        Assert.Equal(400.0 * 200 / 300, r.H, 6);
        Assert.Equal((400 - r.H) / 2, r.Y, 6);
        Assert.Equal(0, MaskGeometry.Fit(0, 10, 3, 2).W);
    }

    [Fact]
    public void ADragDrawsANewMask()
    {
        var g = new LocalAdjustment(1, false);
        MaskGeometry.DrawOut(g, 50, 50, 53, 50, Box);
        Assert.True(MaskGeometry.Unplaced(g));                    // a click is not a drag
        MaskGeometry.DrawOut(g, 150, 20, 150, 120, Box);
        Assert.False(MaskGeometry.Unplaced(g));
        Assert.Equal((0.5, 0.35, 0.0), (g.X, g.Y, g.Rotation));   // full at the top, where the drag began
        var e = new LocalAdjustment(1, true);
        MaskGeometry.DrawOut(e, 150, 100, 210, 140, Box);
        Assert.Equal((0.5, 0.5, 0.2, 0.3), (e.X, e.Y, e.RadiusX, e.RadiusY));
        Assert.False(MaskGeometry.Unplaced(new LocalAdjustment(1, false, true)));
    }

    [Fact]
    public void GradientHandlesDragAndRotate()
    {
        var g = new LocalAdjustment(1, false);
        var h = MaskGeometry.Handles(g, Box);
        Assert.Equal(150, h["anchor"].X, 6);
        Assert.Equal(100 - MaskGeometry.RotateReach, h["rotate"].Y, 6);          // rotation 0 is full toward the top
        Assert.Equal("anchor", MaskGeometry.HitTest(g, Box, 152, 98));
        Assert.Null(MaskGeometry.HitTest(g, Box, 10, 10));
        MaskGeometry.Drag(g, "anchor", 30, 50, Box);
        Assert.Equal(0.1, g.X, 6);
        Assert.Equal(0.25, g.Y, 6);
        MaskGeometry.Drag(g, "anchor", -50, 900, Box);
        Assert.Equal((0.0, 1.0), (g.X, g.Y));                                    // clamped to the picture
        g.X = g.Y = 0.5;
        MaskGeometry.Drag(g, "rotate", 100, 100, Box);                           // pointer left of the anchor: full toward the left
        Assert.Equal(90, g.Rotation, 6);
        MaskGeometry.Drag(g, "rotate", 150, 150, Box);
        Assert.Equal(180, Math.Abs(g.Rotation), 6);
    }

    [Fact]
    public void EllipseHandlesDragAndTilt()
    {
        var e = new LocalAdjustment(1, true);                                    // radius 0.25 x 0.2, rotation 90
        var h = MaskGeometry.Handles(e, Box);
        Assert.Equal(150, h["rx"].X, 4);
        Assert.Equal(100 + 0.25 * 200, h["rx"].Y, 4);                            // rotation 90: the first radius runs down
        Assert.True(h["ry"].X < 150);
        MaskGeometry.Drag(e, "rx", 150, 180, Box);
        Assert.Equal(0.4, e.RadiusX, 6);
        Assert.Equal(90, e.Rotation, 6);
        MaskGeometry.Drag(e, "rx", 200, 150, Box);
        Assert.Equal(45, e.Rotation, 6);
        MaskGeometry.Drag(e, "ry", 210, 100, Box);
        Assert.Equal(60.0 / 200, e.RadiusY, 6);
    }
}
