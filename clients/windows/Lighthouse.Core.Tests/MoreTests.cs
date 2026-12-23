using Lighthouse.Core;
using Xunit;

namespace Lighthouse.Core.Tests;

public class MoreTests
{
    [Fact]
    public void TurnedFrameKeepsItsPixels()
    {
        var t = CropGuides.Turned(new CropFrame(0.25, 0.25, 0.75, 0.75), 6000, 4000);
        Assert.Equal(2000, t.Width * 6000, 0.5);
        Assert.Equal(3000, t.Height * 4000, 0.5);
    }

    [Fact]
    public void ReleaseNotesArePlain() =>
        Assert.Equal("\u2022 Bold and code wrapped", ReleaseNotes.Plain("## What's new\n\n- **Bold** and `code`\n  wrapped\n\n## Install\nsteps"));
}
