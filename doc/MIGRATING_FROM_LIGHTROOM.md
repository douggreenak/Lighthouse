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
2. **Bring the edits across.** In the library window's import menu (on Linux the arrow beside
   *Import*, on the Mac too, or the *File* menu) choose *Lightroom edits from a catalog…* (pick the `.lrcat`) or
   *Lightroom edits from sidecars…* (pick the folder). Photos are matched by their path.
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
| Pick flag | The flag (`P`), written by the catalog tool as the tag `Lighthouse|Flagged` |
| Keywords | Tags, with the keyword tree as a hierarchy (catalog tool) |
| Caption, copyright, GPS position | Written into the sidecar by the catalog tool |
| Collections | Tags under "Lightroom collections", browsable in the sidebar |
| Smart collections (simple rules) | Evaluated when you import, then kept as ordinary collections; they do not update afterwards |
| Virtual copies (catalog import) | Versions of the photo, each with its own edits |
| Exposure, Contrast, Highlights, Shadows, Whites, Blacks | Basic panel sliders, same ranges |
| Texture, Clarity, Dehaze, Vibrance, Saturation | Basic panel sliders |
| Temperature | White balance (raw files; a relative value on a JPEG is reported, not applied) |
| Tone curves, combined and red, green, blue | Tone curve panel |
| HSL: hue, saturation and luminance for eight colors | Color panel |
| Color grading (shadows, midtones, highlights, global hue and saturation, shadow luminance) | Color balance sliders |
| Crop | Crop sliders (the crop angle is reported, not applied) |
| Sharpening amount and radius, noise reduction (luminance, color) | Detail panel |
| Vignette (amount, midpoint, feather), Grain (amount, size) | Effects panel |
| Black and white (the switch) | Saturation and chroma at -100; the black and white mixer is reported, not applied |
| Local adjustments: brush and radial filter (catalog import) | Local adjustments with the same sliders (exposure, contrast, highlights, shadows, saturation, clarity, texture); the brush size and the radial feather are approximate |
| Presets (`.xmp` and `.lrtemplate`) | Apply a Lightroom preset |

The sliders use Lightroom's own scales where there is a counterpart, so a value usually carries over one
to one. The engine is not Adobe's, though, and a module like Highlights or Dehaze is not the same algorithm
as Adobe's, so the same number will not look pixel-identical. Treat an imported edit as a starting point
and check it.

## What does not come across (yet)

The import summary lists by name the settings that have no counterpart, so nothing is dropped silently.
Settings you never touched (defaults, empty tables, switches that are off) are not listed.

- **Linear gradients** and local adjustments read from sidecars (only the catalog import reads brushes and
  radial filters), and local sliders beyond the seven listed above. Lighthouse has linear gradients, but the
  import has not been checked against a Lightroom linear gradient yet.
- **AI masks** (subject, sky, background) and Lightroom's **camera profiles**, Enhance and AI denoise.
  Lighthouse cannot reproduce these; a photo that uses them will look different. Lighthouse has its own
  Select subject.
- **Spot removal and healing**, the **black and white mixer** (the switch itself comes across), **white balance tint**, **perspective and
  upright**, **lens corrections**, **calibration**.
- **Smart collections with rules beyond rating, color label, flag, keywords, file type and capture or
  modification date**, **stacks**, and the catalog's folder structure.
- **Snapshots, history steps and soft proofing.**

## Things to know

- The catalog import has been run on two real Lightroom Classic 15 catalogs (small ones). It reads the
  catalog without changing it. Try it on a copy of a large catalog and report what breaks.
- A Lightroom pick flag arrives only through the catalog tool.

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
