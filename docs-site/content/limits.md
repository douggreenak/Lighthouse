# Known limits

Lighthouse 1.0 is a promise about what works, not about what is missing. The limits, stated up front:

- **Not signed.** macOS and Windows warn on first run. The install page says how to get past it.
- **Lightroom import is partial.** Ratings, labels, flags, keywords, collections, simple smart collections, virtual copies, crops, curves, color grading, HSL and the basic sliders come across. Local adjustments, spot removal, black and white, AI masks and camera profiles do not; the import names them. See [Moving from Lightroom](lightroom.html).
- **Subject selection only.** Sky and background masks are not in (#53). Subject selection is not in the Intel Mac build.
- **Accessibility is partly done.** Every control has an accessible name and the sliders work from the keyboard, but painting a brush, placing spots and dragging the crop frame or mask handles need a pointer (the crop sliders in the Geometry panel do the same from the keyboard), and no screen reader pass has been done (#45).
- **Preview speed.** About 0.1 s for a JPEG at 512 px; raw files and larger sizes are slower, and a full-resolution preview (up to 8192 px) takes longer still (#46). Exports and thumbnails run in the background and no longer hold up edits.
- **Tested by CI on all three systems; run by hand mostly on Linux, an Intel Mac and one Windows PC.** Apple Silicon is built and smoke-tested by CI but has had little hands-on testing.

## Compared with Lightroom Classic and the old darktable window

Lighthouse does not yet match every feature of either. What is known to be missing (checked against the code of all three apps):

- **Masks:** no luminance or colour range masks and no sky or background mask; masks cannot be added, subtracted or intersected yet.
- **Merge:** no panorama or HDR merge.
- **Library:** no delete or move of photos from inside the app, no virtual copies you can make yourself (they only arrive with a Lightroom import), no filter by camera, lens or date, no export presets, no watermark.
- **Develop:** no history list to step back through, no snapshots on macOS and Windows, no soft proofing, no red-eye or chromatic-aberration tool, no readout of the colour under the pointer.
- **Old darktable modules** without a control (filmic, channel mixer, color calibration, retouch, liquify and many more) still run in the engine when a photo was edited elsewhere, but have no sliders here.

These are the next things to build, roughly in this order: masks, library management, then merge.

The plan for what comes next is in the [roadmap](https://github.com/douggreenak/Lighthouse/blob/main/ROADMAP.md).
