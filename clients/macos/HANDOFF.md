# Handoff: macOS client (for a Claude session running on a Mac)

Written on a Linux machine with no Swift toolchain. It now **compiles with
Xcode 26.3 and its 5 unit tests pass in CI** (job `macOS_client_swift`), but
**it has never been run**: nobody has seen a window. The engine test is skipped
in CI. The owner has your Mac; this Linux session has no way to see macOS.

## What this is

A SwiftUI client for the Lighthouse engine, matching the working GTK 4 client
in `clients/linux` (library grid, viewer with a Basic panel, export). Goal: it
should look like a native macOS app, with **Liquid Glass on macOS 26** (Tahoe)
and Apple conventions: system sidebar, unified toolbar, inspector, menu bar
commands, SF font, system accent color. Read `doc/NATIVE_UI_PLAN.md` first.

- `Sources/LighthouseCore`: engine connection (`Engine.swift`, async, many
  requests outstanding) and the slider-to-module mapping (`Basic.swift`, a
  port of `clients/linux/lighthouse_gtk/basic.py`; keep them in step).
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
- `AGENTS.md` at the repo root is darktable's upstream guidance for the C code;
  where it says humans commit, the owner's standing instruction above wins.
- Keep user-visible text honest: do not claim Liquid Glass or anything else
  works until you have seen it.

## Known gaps (same as the Linux client)

No zoom or pan, no undo, no temperature/tint, no import preview, no engine
restart after a crash, and each saved edit appends history entries. Not tested
with raw files or large libraries.
