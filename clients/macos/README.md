# Lighthouse for macOS

A native SwiftUI client for the Lighthouse engine, with Liquid Glass on
macOS 26 and later (a material before that). It does everything the GTK client
in `clients/linux` does: library with film rolls, thumbnail grid with ratings,
rejects and color labels, multi-select, folder import, the viewer with the
Basic panel, and export. Run on a Mac (macOS 27, Apple silicon); see
[HANDOFF.md](HANDOFF.md) for what was seen and what was not.

    swift build && swift test
    LIGHTHOUSE_ENGINE=/path/to/install/bin/lighthouse-engine \
        swift run Lighthouse [--configdir DIR] [--import-dir FOLDER] [--version]

`LIGHTHOUSE_ENGINE` must point at an engine with its data tree installed
(`ninja install`); one run straight from `build/bin` crashes on thumbnails.

## Keys

Cmd-Shift-I import, Cmd-Shift-E export, Cmd-A select all, click / Shift-click
(range) / Cmd-click in the grid, double-click to open. In the viewer: Escape goes
back, Left and Right move to the previous and next photo, double-click a slider
label to reset it.
