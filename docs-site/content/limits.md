# Known limits

Lighthouse 1.0 is a promise about what works, not about what is missing. The limits, stated up front:

- **Not signed.** macOS and Windows warn on first run. The install page says how to get past it.
- **Lightroom import is partial.** Ratings, labels, flags, keywords, collections, simple smart collections, virtual copies, crops, curves, color grading, HSL and the basic sliders come across. Local adjustments, spot removal, black and white, AI masks and camera profiles do not; the import names them. See [Moving from Lightroom](lightroom.html).
- **Sky is a simple rule.** Select sky finds smooth blue or overcast areas that reach the top of the photo, using colour and position, not a sky-trained model. Night skies and aerial views usually report no sky, and a blob can leak onto a bright peak. It was tested with the real model on Linux; Mac and Windows build and pass their tests but have not had the new buttons driven by hand. Subject selection is not in the Intel Mac build.
- **Accessibility is partly done.** Every control has an accessible name (on Linux, checked by walking the real accessibility tree: no unnamed controls in the library or the editor), thumbnails are read with their rating, label and flag on the Mac, and the sliders work from the keyboard. Painting a brush, placing spots and dragging the crop frame or mask handles need a pointer (the crop sliders in the Geometry panel do the same from the keyboard). Nobody has yet used Orca, NVDA or VoiceOver by hand, or checked high contrast by eye on Windows and Mac (#57).
- **Preview speed.** Measured on Linux: once a photo is open, a preview takes about 14 ms at 512 px, 51 ms at 1024 px and 126 ms at 1600 px (a 24-megapixel raw-sized file); the first preview after opening takes under a second. A real compressed raw will take longer to decode the first time, and Windows has not been measured. Exports and thumbnails run in the background and do not hold up edits.
- **Tested by CI on all three systems; run by hand mostly on Linux, an Intel Mac and one Windows PC.** Apple Silicon is built and smoke-tested by CI but has had little hands-on testing.

## Compared with Lightroom Classic and the old darktable window

Lighthouse does not yet match every feature of either. What is known to be missing (checked against the code of all three apps):

- **Masks:** no luminance or colour range masks; masks cannot be added, subtracted or intersected yet.
- **Merge:** HDR is exposure fusion (no raw merge into a 32-bit file); the panorama stitcher is automatic (no manual control points, no projection choice, no fill of the empty corners).
- **Library:** no delete or move of photos from inside the app, no virtual copies you can make yourself (they only arrive with a Lightroom import), no filter by camera, lens or date, no export presets, no watermark.
- **Develop:** no history list to step back through, no snapshots on macOS and Windows, no soft proofing, no red-eye or chromatic-aberration tool, no readout of the colour under the pointer.
- **Old darktable modules** without a control (filmic, channel mixer, color calibration, retouch, liquify and many more) still run in the engine when a photo was edited elsewhere, but have no sliders here.

These are the next things to build, roughly in this order: masks, library management, then merge.

The plan for what comes next is in the [roadmap](https://github.com/douggreenak/Lighthouse/blob/main/ROADMAP.md).
