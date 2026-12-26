using Lighthouse.Core;
using Xunit;

namespace Lighthouse.Core.Tests;

public class CropFrameTests
{
    [Fact]
    public void LocksAShapeAndKeepsTheFrameOffEmptyCorners()
    {
        Assert.Equal("Original", CropGuides.Shape(CropFrame.Whole, 1.5).Name);
        Assert.Equal("16:9", CropGuides.Shape(new CropFrame(0, 0.078125, 1, 0.921875), 1.5).Name);
        Assert.Equal("Custom", CropGuides.Shape(new CropFrame(0, 0, 0.3, 1), 1.5).Name);
        Assert.Equal(1, CropGuides.Window(3000, 2000, 10, 1.5).Width);
        var w = CropGuides.Window(3000, 2000, 10, 3301.4 / 2490.6);
        Assert.True(w.Width < 1 && Math.Abs(w.X * 2 + w.Width - 1) < 1e-9);
    }

    private static readonly CropFrame Frame = new(0.2, 0.2, 0.8, 0.8);

    [Fact]
    public void MovingStopsAtTheEdgeAndKeepsTheSize()
    {
        var f = CropFrames.Drag(Frame, CropHandle.Move, (0.5, 0.5), (0.9, 0.5), null);
        Assert.Equal(1, f.R, 9);
        Assert.Equal(0.6, f.Width, 9);
        Assert.Equal(0.2, f.T, 9);
    }

    [Fact]
    public void AnEdgeMovesAloneAndCannotCrossTheOpposite()
    {
        var f = CropFrames.Drag(Frame, CropHandle.Right, (0.8, 0.5), (0.95, 0.5), null);
        Assert.Equal(0.95, f.R, 9);
        Assert.Equal(0.2, f.L, 9);
        f = CropFrames.Drag(Frame, CropHandle.Left, (0.2, 0.5), (0.9, 0.5), null);
        Assert.True(f.Width >= CropFrames.MinSide - 1e-9);
        Assert.Equal(0.8, f.R, 9);
    }

    [Fact]
    public void ACornerMovesTwoEdges()
    {
        var f = CropFrames.Drag(Frame, CropHandle.TopLeft, (0.2, 0.2), (0.0, 0.1), null);
        Assert.Equal(0, f.L, 9);
        Assert.Equal(0.1, f.T, 9);
        Assert.Equal(0.8, f.R, 9);
    }

    [Fact]
    public void AShapeIsKeptInsidethePicture()
    {
        var f = CropFrames.Drag(Frame, CropHandle.BottomRight, (0.8, 0.8), (1.5, 1.2), 1.5);
        Assert.Equal(1.5, f.Width / f.Height, 9);
        Assert.Equal(0.2, f.L, 9);
        Assert.True(f.R <= 1 + 1e-9 && f.B <= 1 + 1e-9);
        f = CropFrames.Drag(Frame, CropHandle.TopLeft, (0.2, 0.2), (0.05, 0.1), 1.0);
        Assert.Equal(f.Width, f.Height, 9);
        Assert.Equal(0.8, f.R, 9);
        f = CropFrames.Drag(Frame, CropHandle.Right, (0.8, 0.5), (0.95, 0.5), 1.5);
        Assert.Equal(1.5, f.Width / f.Height, 9);
        Assert.Equal(0.5, f.MidY, 9);
        f = CropFrames.Drag(Frame, CropHandle.Top, (0.5, 0.2), (0.5, 0.0), 1.5);
        Assert.Equal(1.5, f.Width / f.Height, 9);
        Assert.True(f.L >= -1e-9 && f.R <= 1 + 1e-9 && f.T >= -1e-9);
    }

    [Fact]
    public void FittingAShapeStaysInsideThePicture()
    {
        var f = CropFrames.Fit(0.5, new CropFrame(0.6, 0.1, 1, 0.5));
        Assert.Equal(0.5, f.Width / f.Height, 9);
        Assert.True(f.L >= -1e-9 && f.R <= 1 + 1e-9 && f.B <= 1 + 1e-9);
    }

    [Fact]
    public void HitTesting()
    {
        Assert.Equal(CropHandle.TopLeft, CropFrames.Hit(Frame, (0.21, 0.21), 0.03));
        Assert.Equal(CropHandle.Move, CropFrames.Hit(Frame, (0.5, 0.5), 0.03));
        Assert.Equal(CropHandle.Top, CropFrames.Hit(Frame, (0.5, 0.19), 0.03));
        Assert.Null(CropFrames.Hit(Frame, (0.05, 0.05), 0.03));
    }
}
