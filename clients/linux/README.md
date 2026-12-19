# Lighthouse for GNOME

A native GTK 4 + libadwaita client for the Lighthouse engine. It follows the
system dark mode, accent color and window controls. Written in Python
(PyGObject); the engine is the C program `lighthouse-engine`.

Status: in daily use, and the reference client for the other two. The library (film rolls, a thumbnail grid with ratings,
color labels and pick flags, search, filters, collections), folder import with options, a viewer with live preview, seven edit panels (Basic,
Tone Equalizer, HSL, Color Grading, Detail, Effects, Geometry, 81 sliders in all), local adjustments (gradients, radial, brush, Select subject, Select sky, Select background), spot removal, culling and survey, map, slideshow, print and
export. The slider table is shared in spirit with the macOS client
(`clients/macos/.../Develop.swift`); keep the two in step. Undo and redo (Ctrl+Z, Ctrl+Shift+Z) group slider drags into one step. Z, the 1:1 button or a double-click zooms to 100% and a drag pans; the same again returns to fit. The Presets button applies a style (the camera styles, or your own) and saves the current edits as a new one; undo takes the whole preset back, including modules that have no slider, and redo applies it again.
A live RGB histogram sits above the panels, with markers for clipped
shadows and highlights. Keys, in the grid (on the selected photos) and in the viewer: 0-5 stars,
X reject (again to undo it), 6-9 red, yellow, green, blue (again to remove).
A filter button in the grid header limits the view by rating, color label or
rejected, and sorts by import order, name or rating; it lights up while photos
are hidden. The roadmap at the repository root says what is planned.

Sharpening and noise reduction scale with the output size, so they show only
once the slider stops and the large preview arrives.

## Run from a build tree

    # needs: python3-gi, python3-gi-cairo, gir1.2-gtk-4.0, gir1.2-adw-1
    LIGHTHOUSE_ENGINE=build/bin/lighthouse-engine \
        clients/linux/lighthouse-gtk [PROJECT.lighthouse] [--configdir DIR] [--import-dir FOLDER]

With no arguments the welcome screen opens: recent projects, New project (you
choose where the `.lighthouse` file is saved; its library folder is created
beside it) and Open project. A project file names a library folder next to it,
so moving the two together moves the project. `--configdir` opens a library
folder at once, with no welcome screen. An older library at
`~/.config/lighthouse-native` is offered on the welcome screen as "Previous
library". It is separate from the classic app's, so the two never fight over a
library lock.

## Layout

- `lighthouse_gtk/engine.py`: the engine connection. `Engine.call(tool, **args)`
  returns a Future, so many requests can be outstanding.
- `lighthouse_gtk/app.py`: the window. `editor.py`: the viewer and its panels.
- `lighthouse_gtk/develop.py`: every slider and how it maps to an engine module.
- `test_engine.py`: tests the connection against a real engine
  (`test_engine.py /path/to/lighthouse-engine image.jpg`).
- `test_filters.py`: the filter's query and sort order.
- `test_culling.py [ENGINE PHOTO]`: what each rating key asks of the engine; with
  an engine, checks the plans against what it really does.
- `test_develop.py`, `test_histogram.py`: the slider mapping and the histogram,
  no engine needed.
- `test_subject_page.py`: drives the local adjustments page in a real window, including Select subject, sky and background (needs a display and an AI-enabled engine with the model downloaded).
- `test_develop_engine.py ENGINE PHOTO`: moves each of the 81 sliders through a
  real engine and checks the picture changes and the edit reads back.

## Known gaps

- The engine is not restarted if it crashes; requests fail with an error.
- The picture-area tools (brush, spots, crop frame, mask handles) need a pointer; see issue #57.
- Headless machines without a session bus can stall for about 25 s at start on
  desktop-portal timeouts; run under `dbus-run-session` there.

## Installing

`cmake --install` on the main build also installs this client when the build is on Linux
(turn it off with `-DINSTALL_LIGHTHOUSE_GTK=OFF`): the package goes to `share/lighthouse/gtk`,
a `lighthouse-gtk` launcher to `bin`, and a desktop entry to `share/applications`. The launcher
finds `lighthouse-engine` in the same prefix. This is the base a Flatpak (#19) builds on.

## Lightroom develop settings

In the app, the menu button next to Export has "Import Lightroom edits" for a catalog or a folder of sidecars. The same thing is available as a command: `lr_develop.py` copies Lightroom's edits onto photos already imported into Lighthouse, from
Lightroom's XMP sidecars (`--folder`) or from a catalog (`--catalog`). Exposure, contrast,
highlights, shadows, whites, blacks, texture, clarity, dehaze, vibrance, saturation,
sharpening, noise reduction, vignette and grain carry over, because the sliders here use
Lightroom's ranges. Tone curves, HSL, split toning, calibration, crops and masks do not;
each photo's list of what was left out is printed. Photos that already have edits are left
alone unless `--force`. Tested on made-up sidecars and a made-up catalog only: the numbers
match, but whether the picture looks the same as in Lightroom has not been checked against
real Lightroom output.
