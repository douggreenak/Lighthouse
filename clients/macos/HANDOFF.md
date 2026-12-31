# Handoff: macOS client (for a Claude session running on a Mac)

**Old notes.** The current handoff for the whole project is [HANDOFF.md](../../HANDOFF.md); what follows records
what was seen on real macOS machines early on.

Status (1.0.31): everything below was written early on and is kept for the record of what was seen. The client now has all seven panels, local adjustments, spot removal, survey, map, slideshow, print, import presets and card detection, and is tested on an Intel Mac and a Mac VM. The release `.dmg` is universal and is assembled by hand on a Mac from the CI Apple Silicon build (`packaging/macosx/make_universal.sh`). Sky and background selection built and passed unit tests but has not been driven by hand on a Mac.

Written on a Linux machine with no Swift toolchain, then built, run and driven
on a real Mac (macOS 27.2, Apple silicon, Xcode 27). It compiles in CI (job
`macOS_client_swift`; the engine test is skipped there). See "Seen on a real Mac"
at the end for what was and was not looked at.

The engine had to be built from source and installed (`ninja install`):
`lighthouse-engine` crashes on thumbnails when run straight from `build/bin`,
because it looks for `share/darktable` next to itself. Use
`install/bin/lighthouse-engine`.

## What this is

A SwiftUI client for the Lighthouse engine, matching the working GTK 4 client
in `clients/linux` (library grid, viewer with a Basic panel, export). Goal: it
should look like a native macOS app, with **Liquid Glass on macOS 26** (Tahoe)
and Apple conventions: system sidebar, unified toolbar, inspector, menu bar
commands, SF font, system accent color. Read `doc/NATIVE_UI_PLAN.md` first.

- `Sources/LighthouseCore`: engine connection (`Engine.swift`, async, many
  requests outstanding) and the slider-to-module mapping (`Develop.swift`: the full
  catalog of develop panels; `Basic` of the Linux client is a subset of it).
- `Sources/Lighthouse`: the app. `Glass.swift` has `lighthouseGlass()`, which
  uses `glassEffect` on macOS 26 and a material before.
- `Tests/LighthouseCoreTests`: unit tests; `EngineTests` runs against a real
  engine when `LIGHTHOUSE_ENGINE` and `LIGHTHOUSE_TEST_IMAGE` are set.

## Step 1: get an engine

The client launches `lighthouse-engine` (the C program; same protocol as
`darktable-mcp`). You need a macOS build of it:

- Build from source on the Mac: see the macOS job in `.github/workflows/ci.yml`
  for the Homebrew packages, then `./build.sh` (see README). The engine ends
  up at `build/bin/lighthouse-engine` (or `darktable-mcp`, the same program).
- Or take it from a release or CI build of Lighthouse.app, if one has it:
  `Lighthouse.app/Contents/MacOS/`. v0.2.0 predates the `lighthouse-engine`
  name; if only `darktable-mcp` is there, point `LIGHTHOUSE_ENGINE` at it.

Then `export LIGHTHOUSE_ENGINE=/path/to/lighthouse-engine`.

## Step 2: build and test

    cd clients/macos
    swift build
    swift test           # BasicTests need nothing; EngineTests need the engine
    LIGHTHOUSE_TEST_IMAGE=/path/to/some.jpg swift test
    swift run Lighthouse

Needs Xcode 26 (the SDK with `glassEffect`). `swift run` gives a window without
a proper app bundle, which is fine for a first look. Making a real `.app`
(icon, Info.plist, embedding the engine and its dylibs) is part of issue #25.

## Step 3: check what matters and report

Import a folder of photos (Cmd-Shift-I), then verify, and write down what you
actually saw rather than what the code suggests:

1. Thumbnails appear; ratings and color labels show (XMP sidecars carry them).
2. Double-click opens the viewer; move the sliders; the picture updates.
3. Quit and reopen the photo: do the slider values come back? (They are read
   from the image's history via the engine's `get_history`.)
4. Export (Cmd-Shift-E): files appear and include the edits.
5. **Look and feel**: is it convincingly native? On macOS 26 do the toolbar,
   sidebar and the floating busy indicator and toast show Liquid Glass? Dark
   mode and light mode both. Take screenshots with `screencapture -x file.png`
   and save the good ones to `doc/screenshots/mac_*.jpg` (JPEG, about 90).
   **Screenshots that go in this repo must show only `doc/sample-photos`** (CC0
   or public domain, no people). Never Apple wallpapers, stock images or
   anything else you have not checked the license of: the repo is public.
6. Anything that feels un-Mac-like: list it as issues rather than guessing.

## Reporting

Comment on the GitHub issues: #21 skeleton, #22 engine connection, #23 library
grid with Liquid Glass, #24 viewer and Basic panel, #25 signing and bundling.
Say what was verified on a real Mac and what was not. Do not close an issue
for something you did not see working.

## Repo conventions

- The owner has authorized committing and pushing to `main` without asking,
  and wants releases at good milestones. Subject lowercase with an area prefix
  (`macos client: ...`); end the message with the Co-Authored-By trailer your
  harness gives you. Every commit should build. Never push to the `upstream`
  remote (it is push-disabled); use `gh ... -R douggreenak/Lighthouse`.
- `AGENTS.md` at the repo root is upstream's guidance for the C code;
  where it says humans commit, the owner's standing instruction above wins.
- Keep user-visible text honest: do not claim Liquid Glass or anything else
  works until you have seen it.

## Beyond the Linux client

The Mac client goes further than `clients/linux`: filter bar (stars, color,
rejects, file name), sort, grid size, sidebar quick filters, 0-5, X and 6-9
keys, a Photo menu, context menu, drag-and-drop import, Show in Finder, a
filmstrip, 100% zoom, before/after (`\`), clipping overlay (J), histogram,
photo info, undo/redo, presets (styles: apply, save, import),
copy/paste settings, reset, and the Basic, Tone Equalizer, Color Grading,
Detail, Effects and Geometry panels (crop aspect presets included).

Seen on the Mac this session: rating, reject and labels by key with sidebar
counts updating; Return opens the viewer; histogram, filmstrip and rating
bar render; Exposure at +4.15 EV blows the picture out and updates the
filmstrip thumbnail; Undo restores it. **Not yet looked at:** the other
panels' effect on the picture, presets, copy/paste, 100% zoom, clipping
overlay, drag-and-drop, filter bar behavior, light mode. `Develop.swift` is
checked against the engine's module schemas by `EngineTests`.

## Known gaps

No import preview, no temperature tint (the engine has none), no crop by
dragging on the picture, no engine restart after a crash, and each saved edit
appends history entries. Not tested with raw files or large libraries.

## Seen on a real Mac (macOS 27.2, arm64, `swift run`, synthetic JPEGs)

Parity with `clients/linux`: every feature of the GTK client has a Mac
counterpart (viewer neighbors and Escape, shift/cmd range selection, select
all, rejected label, error alert, Quit on engine failure, visible-first
thumbnail loader, thumbnail refresh after an edit, `--configdir`,
`--import-dir`, `--version`, quit with the window).

Seen working, by driving the real app and looking at its window: engine
starts; `--import-dir` into a fresh `--configdir`; thumbnails (edits in the XMP
sidecar show); star ratings, "rejected" and color-label dots; sidebar folder
count; shift-click range selection; double-click opens the viewer; Exposure
slider changes the picture; edit survives quit and relaunch (quit by SIGTERM);
the grid thumbnail updates after an edit with no relaunch; Escape and
Left/Right in the viewer (stopping at both ends); Cmd-Shift-E opens the export
sheet and Return exports; Cmd-Shift-I opens the folder picker; export writes
files and the edited one is brighter; toast; inspector toggle; closing the
window ends the app and the engine; Liquid Glass on toolbar buttons and
sidebar, dark and light.

Fixed on the way: no window came to the front under `swift run` (activation
policy); no Liquid Glass because SwiftPM linked against SDK 14.0; the viewer's
Export offered all photos instead of the open one; a thumbnail went blank after
an edit until relaunch.

The engine reports a reject as `"rejected": true` with the stars kept in
`rating`, so `rating < 0` never happens and the Linux client's "rejected" label
never shows. The Mac client shows it for either. Worth fixing in `app.py`.

Not checked: Cmd-A and the Format picker in the export sheet (code only), the
"Exporting…" state (too brief to catch), the engine-failure alert, raw files,
large libraries, Intel Macs, macOS 14 to 25, a real `.app` bundle (#25).
Seen but not fixed: a second instance on a locked library shows only "The
engine stopped."
