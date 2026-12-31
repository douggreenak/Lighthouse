<p align="center"><img src="packaging/icons/lighthouse-128.png" width="128" alt="Lighthouse logo"></p>

# Lighthouse

[![CI](https://github.com/douggreenak/Lighthouse/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/douggreenak/Lighthouse/actions/workflows/ci.yml)

Lighthouse is a cross-platform (Linux, Windows, macOS) photo library and non-destructive raw editor, aimed at people who want a Lightroom Classic style workflow without a subscription. It is licensed under the GPLv3 and is not affiliated with, or endorsed by, Adobe.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs-site/images/mac/editor.dark.webp"><img src="docs-site/images/mac/editor.light.webp" alt="Lighthouse for macOS, editing"></picture>

Working on it? Start with [HANDOFF.md](HANDOFF.md). See the [roadmap](ROADMAP.md) for where the project is headed and the [release notes](CHANGELOG.md) for what changed in each version.

## Native clients

The screenshots use public-domain and CC0 landscape photos, credited in [doc/screenshots/CREDITS.md](doc/screenshots/CREDITS.md).

Lighthouse looks like a native app on each system. The engine runs as its own process, `lighthouse-engine`, and each platform has a native front end on top of it. See [doc/NATIVE_UI_PLAN.md](doc/NATIVE_UI_PLAN.md).

**Made to feel instant.** The engine keeps the open photo's pipeline between slider moves and re-runs only the modules a slider touches, so a draft takes 3 to 15 milliseconds in the engine. On macOS a screen-size picture of every photo is made in the background, so opening or flipping to a photo reads a file; the picture is a near lossless JPEG (quality 98, every color sample) that is never smaller than the first one shown. Updates on macOS and Windows download only the files that changed.

All three clients do the same things: a welcome screen with recent projects; a library grid with ratings, color labels, a pick flag (the P key, as in Lightroom), search by file name, filters, sorting and drag-and-drop import; a viewer with the Basic panel (81 sliders in seven panels), a live histogram, undo and redo, zoom to 1600%, before and after, a clipping overlay and crop shapes; presets with undo; copy and paste settings between photos, all or one panel at a time, or auto sync across a selection; culling by keyboard, with a survey view to choose between a few photos side by side, zoomed and panned together; import with copy, rename, a second copy, a preset and keywords, saved as named import presets, with an offer to import when a camera card is inserted; export; slideshow (full screen, shuffle, speed); print (on Windows it opens the system print dialog); a map of the photos that have a GPS position, where you can also place photos by a click (Apple Maps on macOS, OpenStreetMap elsewhere); library backups and restore; local adjustments (up to six linear gradients, radial masks painted brush strokes or a subject, the sky or the background the AI outlines for you (Select subject, Select sky, Select background; the model, a few hundred MB, is downloaded from GitHub the first time and runs on your own computer), each with exposure, contrast, highlights, shadows, saturation, clarity and texture, set with sliders); spot removal that heals or clones a blemish, and Paint to remove, which heals away whatever you paint over; HDR merge of an exposure bracket and panorama stitching of overlapping photos (the HDR and Pano buttons in the editor's top bar, on all three clients); a tone curve; a spinner for every slow action; a web page that turns an iPad (or any tablet) into a box of sliders with next and previous buttons, installable as a web app (see doc/COMPANION.md); and import of Lightroom develop settings, crops and collections from XMP sidecars or a catalog. Each one has been run against the real engine on its own system (GNOME on Linux, an Intel Mac, a Windows 11 PC). The macOS and Windows releases are the native app (see Installing), and they are not signed. 

**Linux, GTK 4 + libadwaita** ([clients/linux](clients/linux/README.md))

<picture><source media="(prefers-color-scheme: dark)" srcset="docs-site/images/linux/library_grid.dark.webp"><img src="docs-site/images/linux/library_grid.light.webp" alt="Lighthouse for GNOME, library"></picture>

<picture><source media="(prefers-color-scheme: dark)" srcset="docs-site/images/linux/editor.dark.webp"><img src="docs-site/images/linux/editor.light.webp" alt="Lighthouse for GNOME, editing"></picture>

**macOS, SwiftUI with Liquid Glass** ([clients/macos](clients/macos/README.md))

<picture><source media="(prefers-color-scheme: dark)" srcset="docs-site/images/mac/library_grid.dark.webp"><img src="docs-site/images/mac/library_grid.light.webp" alt="Lighthouse for macOS, library"></picture>

<picture><source media="(prefers-color-scheme: dark)" srcset="docs-site/images/mac/editor.dark.webp"><img src="docs-site/images/mac/editor.light.webp" alt="Lighthouse for macOS, editing"></picture>

**Windows, WinUI 3** ([clients/windows](clients/windows/README.md))

<picture><source media="(prefers-color-scheme: dark)" srcset="docs-site/images/windows/library_grid.dark.webp"><img src="docs-site/images/windows/library_grid.light.webp" alt="Lighthouse for Windows, library"></picture>

<picture><source media="(prefers-color-scheme: dark)" srcset="docs-site/images/windows/editor.dark.webp"><img src="docs-site/images/windows/editor.light.webp" alt="Lighthouse for Windows, editing"></picture>


## Lightroom Classic to Lighthouse

| Lightroom Classic | Lighthouse |
|---|---|
| Library module | The library grid, with folders, collections and quick filters in the sidebar |
| Develop module | The editor: the picture, a filmstrip and the develop panels on the right |
| Basic panel | Basic: white balance, tone and presence sliders |
| Tone Curve | Tone curve: RGB and per-channel curves |
| HSL / Color | HSL and Color Grading |
| Detail, Noise Reduction | Detail: sharpening and noise reduction |
| Lens Corrections, Transform | Geometry: crop, rotate, lens and perspective |
| Graduated, Radial and Brush masks | Local adjustments: gradients, radial masks, brush strokes and Select subject, sky and background |
| Spot Removal | Spot removal: heal or clone |
| Presets | Presets, plus copy and paste of settings |
| Collections, Folders, Keywords | The sidebar |
| Library filter bar | The rating, color label and flag filters above the grid |
| Survey and Compare | Side-by-side view with linked zoom, and cull mode for undecided photos |
| Map, Print, Slideshow | Map, print and slideshow |
| Tethered capture | Not planned |

The [keyboard shortcuts](https://douggreenak.github.io/Lighthouse/shortcuts.html) follow Lightroom where they can: `1` to `5` rate, `p` picks, `x` rejects.

### Importing from Lightroom

See the [migration guide](doc/MIGRATING_FROM_LIGHTROOM.md) for the whole path: steps, what comes across and what does not.

To automate Lighthouse, script the engine from any language: see [Scripting Lighthouse](doc/SCRIPTING.md) and the examples in `examples/scripts`.

`tools/lrcat2xmp.py catalog.lrcat` reads a Lightroom Classic catalog and writes an XMP sidecar next to each photo with its star rating, color label, reject flag and keywords. Import the folders into Lighthouse afterwards and the sidecars are picked up. Use `--dry-run` to see what would be written and `--path-map OLD=NEW` if the photos moved. It never overwrites an existing sidecar and opens the catalog read-only. Develop settings and virtual copies are brought in by the clients' Lightroom import; collections are not converted.

I tested this against a synthetic catalog, and confirmed that Lighthouse imports the resulting rating, label and keyword. It has not been tried on a real Lightroom catalog.

## Installing

Download a package from the [releases page](https://github.com/douggreenak/Lighthouse/releases) when one is attached:

- Linux: `Lighthouse-X.Y.Z-linux-x86_64.run` (make it executable and run it: a setup window installs it for your account), or the portable `Lighthouse-X.Y.Z-x86_64.AppImage`.
- Windows: `Lighthouse-X.Y.Z-win64-setup.exe`, a normal installer (you choose: just for you, no administrator needed, or for all users; Start menu entry and an uninstaller).
- macOS: `Lighthouse-X.Y.Z-macos.dmg`, one app for Apple Silicon and Intel Macs (macOS 15 or newer).

Each updates itself from inside the app.

## Building

On Ubuntu:

```bash
sudo apt-get build-dep darktable        # needs deb-src enabled
sudo apt-get install ninja-build libpotrace-dev libarchive-dev
git clone --recurse-submodules --depth 1 https://github.com/douggreenak/Lighthouse
cd Lighthouse
./build.sh --build-type RelWithDebInfo --build-dir ../build
../build/bin/lighthouse-engine --version
```

The clone is a few hundred MB at most. The regression-test images (`src/tests/integration`, over 4 GB with history) are skipped by default; fetch them only if you run the integration tests: `git submodule update --init --depth 1 src/tests/integration`.

The workflows in `.github/workflows` show exactly what CI installs on each platform.

## Development notes

- `packaging/icons/render.py` renders the app icon (`lighthouse.svg`) to the PNG sizes and `.ico`; the icon options that were considered are in `docs/icon-options`. `dev-tools/make_brand.py` makes the older darktable-based branding assets; `dev-tools/screenshot.sh` takes a screenshot of the running app on a virtual display (needs `xvfb`, `xdotool` and `scrot`).
- Developer documentation for the engine is in [dev-doc](dev-doc/README.md).

## License and credits

GPLv3, see [LICENSE](LICENSE). Lighthouse is built on [darktable](https://www.darktable.org/); credits are in [AUTHORS](AUTHORS).
