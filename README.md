<p align="center"><img src="data/pixmaps/scalable/darktable.svg" width="128" alt="Lighthouse logo"></p>

# Lighthouse

Lighthouse is a cross-platform (Linux, Windows, macOS) photo library and non-destructive raw editor, aimed at people who want a Lightroom Classic style workflow without a subscription. It is a standalone fork of [darktable](https://www.darktable.org/) 5.7 and is licensed under the GPLv3. It is not affiliated with, or endorsed by, Adobe or the darktable project.

![Lighthouse for Windows, editing](doc/screenshots/win_native_editor.jpg)

![Lighthouse for GNOME, library](doc/screenshots/linux_native_library.jpg)

## Screenshots

All screenshots use public-domain and CC0 landscape photos, credited in [doc/screenshots/CREDITS.md](doc/screenshots/CREDITS.md).

**Library**: a grid with star ratings, color labels, file names and EXIF, read from XMP sidecars.

![Library grid](doc/screenshots/01_library.jpg)

With the collections, image information, metadata editor and tagging panels open:

![Library with panels](doc/screenshots/02_library_panels.jpg)

**Culling**: compare selected photos at a larger size.

![Culling view](doc/screenshots/09_culling.jpg)

**Darkroom**: the Basic panel on a fresh photo, then after a few adjustments (shadows +70, contrast 1.9, vibrance +45%).

![Darkroom, before](doc/screenshots/03_darkroom_basic.jpg)

![Darkroom, after](doc/screenshots/04_darkroom_edited.jpg)

The tone curve, color and detail tabs:

![Tone curve tab](doc/screenshots/05_darkroom_tone.jpg)

![Color tab](doc/screenshots/06_darkroom_color.jpg)

![Detail tab](doc/screenshots/07_darkroom_detail.jpg)

A very different subject, a night sky with the Basic panel:

![Night sky](doc/screenshots/08_darkroom_night.jpg)

See the [roadmap](ROADMAP.md) for where the project is headed.

## Why "Lighthouse"?

Lightroom is a room. A lighthouse is bigger than a room: it stands on its own, can be seen from a long way off, and helps you find your way. That is the idea behind the name. The goal is a photo library and editor that is not boxed in by a subscription or a single company, and that you can read, change and keep.

## Native clients

Lighthouse looks like a native app on each system. The engine runs as its own process, `lighthouse-engine`, and each platform has a native front end on top of it. See [doc/NATIVE_UI_PLAN.md](doc/NATIVE_UI_PLAN.md).

All three clients do the same things: a welcome screen with recent projects; a library grid with ratings, color labels, search by file name, filters, sorting and drag-and-drop import; a viewer with the Basic panel (81 sliders in seven panels), a live histogram, undo and redo, zoom to 1600%, before and after, a clipping overlay and crop shapes; presets with undo; copy and paste settings between photos, all or one panel at a time, or auto sync across a selection; culling by keyboard, with a survey view to choose between a few photos side by side, zoomed and panned together; import with copy, rename, a second copy, a preset and keywords, saved as named import presets; export; slideshow (full screen, shuffle, speed); print (on Windows it opens the system print dialog); a map of the photos that have a GPS position, where you can also place photos by a click (Apple Maps on macOS, OpenStreetMap elsewhere); library backups and restore; local adjustments (up to six linear gradients, radial masks painted brush strokes or a subject the AI outlines when you click it (the model, a few hundred MB, is downloaded from GitHub the first time and runs on your own computer), each with exposure, contrast, highlights, shadows, saturation, clarity and texture, set with sliders); spot removal that heals or clones a blemish; a tone curve; and import of Lightroom develop settings, crops and collections from XMP sidecars or a catalog. Each one has been run against the real engine on its own system (GNOME on Linux, an Intel Mac, a Windows 11 PC). The macOS and Windows releases are the native app (see Installing), and they are not signed. They are not a replacement for the full darktable editor below, which is still the one to use for parametric masks, other AI tools, curves beyond the tone curve and the many modules the native clients do not show.

**Linux, GTK 4 + libadwaita** ([clients/linux](clients/linux/README.md))

![Lighthouse for GNOME, library](doc/screenshots/linux_native_library.jpg)

![Lighthouse for GNOME, editing](doc/screenshots/linux_native_editor.jpg)

**macOS, SwiftUI with Liquid Glass** ([clients/macos](clients/macos/README.md))

![Lighthouse for macOS, library](doc/screenshots/mac_native_library.jpg)

![Lighthouse for macOS, editing a photo whose Lightroom settings were imported](doc/screenshots/mac_native_editor.jpg)

**Windows, WinUI 3** ([clients/windows](clients/windows/README.md))

![Lighthouse for Windows, library](doc/screenshots/win_native_library.jpg)

![Lighthouse for Windows, editing](doc/screenshots/win_native_editor.jpg)

The full editor described above is still the classic GTK 3 app and remains the one to use for real work.

## What is different from darktable

- **Lighthouse theme**: navy-slate panels with an amber accent. The area around the photo stays neutral grey so colors are judged accurately.
- **"Classic basic" Develop layout** (default): the darkroom opens on a Basic panel with temperature, tint, exposure, contrast, highlights, shadows, whites, blacks, texture, clarity, dehaze, vibrance and saturation, followed by tabs for basic, tone curve, color, detail, lens and geometry, and effects. The panel groups sliders by module in processing order rather than in a fixed order. The older layouts are still available under the module groups presets.
- **New name, logo and settings folders** (`~/.config/lighthouse`), so Lighthouse never touches an existing darktable library.
- **Packaging** for the three platforms built by GitHub Actions.

Everything else, including the raw engine, masks, tethering, map, print and slideshow views, Lua scripting and the optional AI tools, is darktable's.

## Lightroom Classic to Lighthouse

| Lightroom Classic | Lighthouse |
|---|---|
| Library module | Lighttable view |
| Develop module | Darkroom view |
| Basic panel | Basic quick access panel (first tab) |
| Tone Curve | Tone curve tab (rgb curve, tone curve, levels) |
| HSL / Color | Color tab (color equalizer, color zones, color balance rgb) |
| Detail, Noise Reduction | Detail tab (sharpen, denoise (profiled), diffuse or sharpen) |
| Lens Corrections, Transform | Lens and geometry tab |
| Presets | Styles and presets |
| Collections, Folders | Collections module (left panel) |
| Keywords | Tagging module |
| Metadata panel | Metadata editor and image information |
| Snapshots | Snapshots (left panel in the darkroom) |
| Map, Print, Slideshow | Map, print and slideshow views |
| Tethered capture | Tethering view |

Press `h` over the image to see the active keyboard shortcuts. Ratings are `1` to `5` and reject is `r`.

### Importing from Lightroom

See the [migration guide](doc/MIGRATING_FROM_LIGHTROOM.md) for the whole path: steps, what comes across and what does not.

To automate Lighthouse, script the engine from any language: see [Scripting Lighthouse](doc/SCRIPTING.md) and the examples in `examples/scripts`.

`tools/lrcat2xmp.py catalog.lrcat` reads a Lightroom Classic catalog and writes an XMP sidecar next to each photo with its star rating, color label, reject flag and keywords. Import the folders into Lighthouse afterwards and the sidecars are picked up. Use `--dry-run` to see what would be written and `--path-map OLD=NEW` if the photos moved. It never overwrites an existing sidecar and opens the catalog read-only. Develop settings and virtual copies are brought in by the clients' Lightroom import; collections are not converted.

I tested this against a synthetic catalog, and confirmed that Lighthouse imports the resulting rating, label and keyword. It has not been tried on a real Lightroom catalog.

## Installing

Download a package from the [releases page](https://github.com/douggreenak/Lighthouse/releases) when one is attached:

- Linux: the `.AppImage` (make it executable and run it). A Flatpak is built by the `Flatpak` workflow (download `Lighthouse-flatpak` from its run and `flatpak install --user Lighthouse.flatpak`); it is not on Flathub yet
- Windows: `Lighthouse-X.Y.Z-win64-setup.exe`, a normal installer (you choose: just for you, no administrator needed, or for all users; Start menu entry and an uninstaller). `Lighthouse-native-win64.zip` is the same app as a folder you can unzip anywhere. Either one updates itself from the app
- macOS: the `.dmg` for your Mac (`arm64` for Apple Silicon, `x86_64` for Intel; macOS 15 or newer). It holds the native Lighthouse app, not darktable's window.

## Building

Lighthouse builds like darktable. On Ubuntu:

```bash
sudo apt-get build-dep darktable        # needs deb-src enabled
sudo apt-get install ninja-build libpotrace-dev libarchive-dev
git clone --recurse-submodules --depth 1 https://github.com/douggreenak/Lighthouse
cd Lighthouse
./build.sh --build-type RelWithDebInfo --build-dir ../build
../build/bin/darktable
```

The clone is a few hundred MB at most. The regression-test images (`src/tests/integration`, over 4 GB with history) are skipped by default; fetch them only if you run the integration tests: `git submodule update --init --depth 1 src/tests/integration`.

The binary and some internal names are still `darktable`. Full dependency lists for other systems, and notes on Windows (MSYS2) and macOS (Homebrew) builds, are in [doc/README-darktable.md](doc/README-darktable.md). The workflows in `.github/workflows` show exactly what CI installs on each platform.

## Development notes

- `dev-tools/make_brand.py` regenerates the logo and icon set; `dev-tools/screenshot.sh` takes a screenshot of the running app on a virtual display (needs `xvfb`, `xdotool` and `scrot`).
- Developer documentation inherited from darktable is in [dev-doc](dev-doc/README.md).
- Upstream credits are in [AUTHORS](AUTHORS). Lighthouse is a fork and is not submitted back to darktable.

## License

GPLv3, see [LICENSE](LICENSE).
