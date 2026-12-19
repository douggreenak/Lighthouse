# Lighthouse for macOS

A native SwiftUI client for the Lighthouse engine, with Liquid Glass on
macOS 26 and later (a material before that). It does everything the GTK client
in `clients/linux` does: library with film rolls, thumbnail grid with ratings,
rejects and color labels, multi-select, folder import, the viewer with all seven
panels (81 sliders), local adjustments including Select subject, sky and background, and export. Run on an Intel Mac and a Mac VM (macOS 26) and
built on Apple silicon by CI; see
[HANDOFF.md](HANDOFF.md) for what was seen and what was not.

    swift build && swift test
    LIGHTHOUSE_ENGINE=/path/to/install/bin/lighthouse-engine \
        swift run Lighthouse [--configdir DIR] [--import-dir FOLDER] [--version]

The release is a universal `.dmg` (Apple Silicon and Intel). `LIGHTHOUSE_ENGINE` must point at an engine with its data tree installed
(`ninja install`); one run straight from `build/bin` crashes on thumbnails.

## Keys

Cmd-Shift-I import, Cmd-Shift-E export, Cmd-A select all, click / Shift-click
(range) / Cmd-click in the grid, double-click to open. In the viewer: Escape goes
back, Left and Right move to the previous and next photo, double-click a slider
label to reset it.

## Driving it without a person (screenshots and checks against a real engine)

`--screenshot FILE.png` saves a picture of the window and quits (no Screen Recording
permission is needed, so it works over SSH). With any of these options the picture is
taken after they have run, in this order. Write each as `--option=value`, and put `--screenshot` and `--screenshot-delay` before the others (the window did not appear with them last):

    --import-lightroom=PATH   a folder of XMP sidecars, or a .lrcat catalog
    --cull=3x                 rating keys typed on the first photo
    --open-first              open the first photo in the viewer
    --reset                   reset its edits
    --zoom                    100% view
    --set=exposure.exposure=1.0   set a slider (op.field)
    --section=hsl             open this develop panel (basic, tone, hsl, grading, detail, effects, geometry)
    --save-preset=NAME / --preset=NAME   save or apply a preset
    --undo                    undo the last step

Checked on the Intel Mac against a real engine: library, viewer, slider edit, preset
apply and its undo, and Lightroom sidecar import (see the shared Lightroom notes in the root README).
