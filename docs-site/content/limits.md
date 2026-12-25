# Known limits

Lighthouse 1.0 is a promise about what works, not about what is missing. The limits, stated up front:

- **Not signed.** macOS and Windows warn on first run. The install page says how to get past it.
- **Lightroom import is partial.** Ratings, labels, flags, keywords, collections, simple smart collections, virtual copies, crops, curves, color grading, HSL, the basic sliders, and brushes and radial filters from a catalog come across. Linear gradients, spot removal, the black and white mixer, AI masks and camera profiles do not; the import names them. See [Moving from Lightroom](lightroom.html).
- **Select sky can be fooled.** It uses a model trained on skies and finds blue, overcast, sunset and night skies. A blurred bright wall behind the subject can still pass for sky. What it gets wrong can be erased with the brush.
- **Accessibility is partly done.** Every control has an accessible name (on Linux, checked by walking the real accessibility tree: no unnamed controls in the library or the editor), thumbnails are read with their rating, label and flag on the Mac, and the sliders work from the keyboard. Painting with a brush and placing spots need a pointer; crops and masks can be moved from the keyboard. Nobody has yet used Orca, NVDA or VoiceOver by hand, or checked high contrast by eye on Windows and Mac (#57).
- **Preview speed.** Measured on Linux: once a photo is open, a preview takes about 14 ms at 512 px, 51 ms at 1024 px and 126 ms at 1600 px (a 24-megapixel raw-sized file); the first preview after opening takes under a second. A real compressed raw will take longer to decode the first time, and Windows has not been measured. Exports and thumbnails run in the background and do not hold up edits.
- **Tested by CI on all three systems; run by hand mostly on Linux, an Intel Mac and one Windows PC.** Apple Silicon is built and smoke-tested by CI but has had little hands-on testing.

## Compared with Lightroom Classic

Lighthouse does not have every Lightroom Classic feature. The full list is on [Compared with Lightroom Classic](comparison.html).

The old darktable modules without a control (filmic, channel mixer, color calibration, liquify and many more) still run when a photo was edited elsewhere, but have no sliders here.
