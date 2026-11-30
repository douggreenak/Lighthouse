<p align="center"><img src="data/pixmaps/scalable/darktable.svg" width="128" alt="Lighthouse logo"></p>

# Lighthouse

Lighthouse is a cross-platform (Linux, Windows, macOS) photo library and non-destructive raw editor, aimed at people who want a Lightroom Classic style workflow without a subscription. It is a standalone fork of [darktable](https://www.darktable.org/) 5.7 and is licensed under the GPLv3. It is not affiliated with, or endorsed by, Adobe or the darktable project.

![Darkroom with the Basic panel](doc/screenshots/darkroom.png)

![Library](doc/screenshots/library.png)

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

`tools/lrcat2xmp.py catalog.lrcat` reads a Lightroom Classic catalog and writes an XMP sidecar next to each photo with its star rating, color label, reject flag and keywords. Import the folders into Lighthouse afterwards and the sidecars are picked up. Use `--dry-run` to see what would be written and `--path-map OLD=NEW` if the photos moved. It never overwrites an existing sidecar and opens the catalog read-only. Develop settings, collections and virtual copies are not converted.

I tested this against a synthetic catalog, and confirmed that Lighthouse imports the resulting rating, label and keyword. It has not been tried on a real Lightroom catalog.

## Installing

Download a package from the [releases page](https://github.com/douggreenak/Photo-Editor/releases) when one is attached:

- Linux: the `.AppImage` (make it executable and run it)
- Windows: the `.exe` installer
- macOS: the `.dmg` (Apple Silicon, macOS 15 or newer)

## Building

Lighthouse builds like darktable. On Ubuntu:

```bash
sudo apt-get build-dep darktable        # needs deb-src enabled
sudo apt-get install ninja-build libpotrace-dev libarchive-dev
git clone --recurse-submodules https://github.com/douggreenak/Photo-Editor
cd Photo-Editor
./build.sh --build-type RelWithDebInfo --build-dir ../build
../build/bin/darktable
```

The binary and some internal names are still `darktable`. Full dependency lists for other systems, and notes on Windows (MSYS2) and macOS (Homebrew) builds, are in [doc/README-darktable.md](doc/README-darktable.md). The workflows in `.github/workflows` show exactly what CI installs on each platform.

## Development notes

- `dev-tools/make_brand.py` regenerates the logo and icon set; `dev-tools/screenshot.sh` takes a screenshot of the running app on a virtual display (needs `xvfb`, `xdotool` and `scrot`).
- Developer documentation inherited from darktable is in [dev-doc](dev-doc/README.md).
- Upstream credits are in [AUTHORS](AUTHORS). Lighthouse is a fork and is not submitted back to darktable.

## License

GPLv3, see [LICENSE](LICENSE).
