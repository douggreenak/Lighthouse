# Preview accuracy

What you see while editing is what export writes.

Checked on 4 sample photos (Autumn beech, Glacier aerial, Milky Way fence, Coneflowers): every one of the 81 sliders moved alone to 35% of its range in each direction, plus 6 random all-slider settings per photo (620 runs). For each, the engine's full-size PNG preview was compared with the exported PNG at the same pixel size:

- **PNG preview vs export: identical in all 620 runs** (mean difference 0.000, maximum 0).
- **JPEG preview (what the editor draws) vs export:** within JPEG rounding. Before 1.0.37 the engine used 4:2:0 chroma at quality 90, which smeared colour on strongly saturated edits (mean error up to 10). The default is now quality 95 with full colour (error about 2 on the harshest test).
- While you drag, the picture is a smaller draft (640 px or more, adapted to speed), then it settles to the full-size picture. A draft is lower resolution by design; the settled picture is what export matches.
- The preview can be drawn larger than the photo's native size; export never upsamples.

`clients/linux/test_preview_accuracy.py ENGINE IMAGE` guards this.
