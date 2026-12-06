# Moving from Lightroom Classic to Lighthouse

This is the honest version: what comes across, what does not, and the order to do things in. Lighthouse
reads your catalog and sidecars and never writes to them, so you can try it without giving anything up.

## Before you start

- **Your photos stay where they are.** Lighthouse works on the original files and keeps its own library.
- **Back up the catalog** (`.lrcat`) anyway. The import opens it read-only, but a copy costs nothing.
- Save metadata to the files in Lightroom first (Photo > Save Metadata to Files, or `Ctrl+S` /
  `Cmd+S` on a selection). That writes ratings, labels and develop settings into `.xmp` sidecars next to
  the photos, which is the most reliable source for the import.

## The steps

1. **Import the folders** into Lighthouse (Import in the toolbar). If the sidecars hold star ratings,
   color labels, reject flags or keywords, Lighthouse picks them up as it imports.
2. **Bring the edits across.** In the library window choose *Import Lightroom edits from a catalog…*
   (pick the `.lrcat`) or *from sidecars…* (pick the folder). Photos are matched by their path.
   - Photos that already have edits in Lighthouse are skipped, so an import never overwrites your work.
   - A virtual copy in the catalog becomes a new version of the photo in Lighthouse with that copy's
     settings. A photo that already has versions is left alone, so importing twice does not pile up copies.
   - A summary reports how many were applied, how many were already edited, and how many catalog
     entries are not in the library.
   - If the photos live somewhere else than the catalog says (a new drive, a new machine), the Python
     tool `tools/lrcat2xmp.py catalog.lrcat --path-map OLD=NEW` writes the ratings, labels and keywords
     as sidecars at the new location.
3. **Bring your presets.** *Photo > Apply a Lightroom preset…* reads a Lightroom `.xmp` or
   `.lrtemplate` preset and applies it to the selected photos.
4. **Learn the keys.** Ratings are `0`-`5`, reject is `X`, color labels are `6`-`9` (red, yellow, green,
   blue), `N` compares the selected photos side by side, and `Ctrl+Shift+C` / `Ctrl+Shift+V`
   (`Cmd+Shift+C` / `Cmd+Shift+V` on macOS) copy and paste settings.

## What comes across

| Lightroom | In Lighthouse |
|---|---|
| Star rating, color label, reject flag | Same, as sidecars or from the catalog |
| Keywords | Tags (sidecar import) |
| Virtual copies (catalog import) | Versions of the photo, each with its own edits |
| Exposure, Contrast, Highlights, Shadows, Whites, Blacks | Basic panel sliders, same ranges |
| Texture, Clarity, Dehaze, Vibrance, Saturation | Basic panel sliders |
| Temperature | White balance (raw files; a relative value on a JPEG is reported, not applied) |
| Sharpening amount and radius, noise reduction (luminance, color) | Detail panel |
| Vignette (amount, midpoint, feather), Grain (amount, size) | Effects panel |
| HSL: hue, saturation and luminance for eight colors | Color panel |

The sliders use Lightroom's own scales where there is a counterpart, so a value usually carries over one
to one. The engine is not Adobe's, though, and a module like Highlights or Dehaze is not the same algorithm
as Adobe's, so the same number will not look pixel-identical. Treat an imported edit as a starting point
and check it.

## What does not come across (yet)

These are reported by name in the import summary rather than dropped silently.

- **Masks and local adjustments** (brushes, gradients, radial filters, AI masks), healing and spot removal.
- **Tone curves** (parametric and point curves), color grading wheels, calibration, split toning.
- **Crop and rotation**, lens corrections and transform/upright.
- **Collections, smart collections and stacks**, and the catalog's folder structure.
- **Snapshots, history steps and soft proofing.**
- **Develop presets with these features** apply only the part that maps.

The engine can do more than these clients show (parametric masks, curves beyond the tone curve and many
modules); that editor is still in the application.

## Things to know

- Import works from a real catalog only as far as it has been tested: the catalog reader is checked
  against a catalog built to Lightroom's schema, and has not yet been run on a large real catalog
  (see issue #7). Try it on a copy of the catalog and report what breaks.

## Where things are

| Lightroom Classic | Lighthouse |
|---|---|
| Library module | Library window |
| Develop module | Viewer with the Basic panel |
| Survey / Compare | Survey view (`N`) |
| Copy / Paste settings | Photo menu, `Ctrl+Shift+C` / `Ctrl+Shift+V` |
| Presets | Presets button in the viewer; Photo > Apply a Lightroom preset |
| Export | Export in the toolbar |
| Catalog > Find missing photos | Photo > Check library for missing photos |
