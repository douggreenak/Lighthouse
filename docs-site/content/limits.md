# Known limits

Lighthouse 1.0 is a promise about what works, not about what is missing. The limits, stated up front:

- **Not signed.** macOS and Windows warn on first run. The install page says how to get past it.
- **Lightroom import is partial.** Ratings, labels, flags, keywords, collections, simple smart collections, virtual copies, crops, curves, color grading, HSL and the basic sliders come across. Local adjustments, spot removal, black and white, AI masks and camera profiles do not; the import names them. See [Moving from Lightroom](lightroom.html).
- **Subject selection only.** Sky and background masks are not in (#53). Subject selection is not in the Intel Mac build.
- **Accessibility is partly done.** Every control has an accessible name and the sliders work from the keyboard, but painting a brush, placing spots and dragging the crop frame or mask handles need a pointer (the crop sliders in the Geometry panel do the same from the keyboard), and no screen reader pass has been done (#45).
- **Preview speed.** About 0.1 s for a JPEG at 512 px; raw files and larger sizes are slower, and a full-resolution preview (up to 8192 px) takes longer still (#46). Exports and thumbnails run in the background and no longer hold up edits.
- **Tested by CI on all three systems; run by hand mostly on Linux, an Intel Mac and one Windows PC.** Apple Silicon is built and smoke-tested by CI but has had little hands-on testing.

The plan for what comes next is in the [roadmap](https://github.com/douggreenak/Lighthouse/blob/main/ROADMAP.md).
