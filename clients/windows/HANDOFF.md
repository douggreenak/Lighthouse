# Handoff: Windows client (for a Claude session running on Windows)

**Old notes.** The current handoff for the whole project is [HANDOFF.md](../../HANDOFF.md); what follows records
what was seen on real Windows machines early on.

Status (1.0.31): the early notes below are kept for the record. The client is feature-complete with the Linux one (viewer, 81 sliders, local adjustments with Select subject, sky and background, spot removal, survey, map, slideshow, print, import presets, card detection) and has a real installer. The test PC has been offline since 1.0.24, so recent features are checked only by CI's "Lighthouse for Windows (native client)" job (build plus unit tests); the new icon and the sky and background buttons have not been seen on a Windows screen.

Written on a Linux machine with no .NET toolchain. `Lighthouse.Core` and its
tests are checked in CI (job `Windows_client_core`), and the app compiles in CI
(job `Windows_client_winui`). Nobody has launched the app. Everything below
"What to check" is unknown until someone does.

## Step 1: an engine

The client launches `lighthouse-engine.exe`. Build it in an MSYS2 UCRT64 shell
(see the Windows job in `.github/workflows/ci.yml` for the packages and
`README.md` for `build.sh`); the program is `build/bin/darktable-mcp.exe`, the
same binary. Run it from an installed tree (`ninja install`), not from
`build/bin`: on macOS an engine run straight from the build folder crashes on
thumbnails because it cannot find its data (issue #48), and Windows may too. Its
DLLs must be next to it or on PATH.

    set LIGHTHOUSE_ENGINE=C:\path\to\install\bin\lighthouse-engine.exe

## Step 2: build and run

    cd clients\windows
    dotnet test Lighthouse.Core.Tests
    dotnet run --project Lighthouse.App -r win-x64 -p:Platform=x64 -- --import-dir C:\path\to\photos

Needs the .NET 8 SDK. Use a copy of `doc/sample-photos`, not the folder itself:
Lighthouse writes sidecars next to the photos.

## What to check, and write down what you actually saw

1. The window opens with a Mica backdrop and the title bar merged into it, in
   light and dark mode.
2. The sidebar lists "All photos" and one entry per folder, each with a count.
3. Thumbnails appear, ratings show as stars, color labels as dots. Scroll a long
   library: thumbnails should load as they come into view.
4. Import (command bar) opens a folder picker and the photos appear.
5. A second copy of the app on the same `--configdir` says the library is
   already open instead of hanging.
6. What breaks. Fix it, add a test to `Lighthouse.Core.Tests` where the bug was
   in the core, and record it here.

## Then

The viewer and Basic panel are issue #29: the same layout as `clients/linux`
(`editor.py`) and `clients/macos`, built from `DevelopTable` (81 sliders in seven
sections). Use `Develop.StackFor` and `ValuesFromHistory`; they are tested. Live
preview: ask for a small `preview` while a slider moves and a large one after it
stops (see `clients/linux/lighthouse_gtk/editor.py`).

Screenshots that go in this repo must show only `doc/sample-photos`, never other
people's images: the repo is public.

## Seen on a real Windows machine

Run on 2026-12-02 on a Windows 11 PC (i7-6700, 16 GB) with the engine from the CI installer
(`Lighthouse-*-win64.exe`, installed to `C:\Lighthouse`), driven from Linux over SSH.

- The core tests pass there (48), including two against the real engine (set `LIGHTHOUSE_ENGINE` and
  `LIGHTHOUSE_PHOTO`): Lightroom sidecar edits land in the history, and a viewer session saves a slider edit and
  undoes a preset by cutting the history back.
- The library window shows the sample photos with thumbnails, stars and color labels. The viewer shows the live
  preview, the histogram with clip markers, 81 sliders in seven sections, undo and redo, and 1:1 zoom. An edit is
  written to the history and is there on the next launch. Applying a preset and then Undo returns the photo to its
  look before.
- **Found and fixed:** a fresh library took 94 s to start the engine, because OpenCL compiles every GPU program the
  first time, and the client gave up after 60 s. All three clients now start the engine with `--disable-opencl`
  (about 4 s); set `LIGHTHOUSE_OPENCL=1` to turn it back on.
- **Not checked by eye yet:** light mode, the filter flyout, the Presets flyout, export, Lightroom import from the
  menu, keyboard culling, and panning by drag. The code for them is written and the logic under them is tested;
  nobody has clicked them.

### Checking the UI without a screen

The app takes `--screenshot FILE.png [--screenshot-delay S]`, which draws its own content to a PNG and quits, so
no screen capture is needed. For driving it: `--open-first` opens the first photo, `--zoom`, `--set key=value`
(for example `exposure.exposure=1.2`), `--preset NAME`, `--undo`. A GUI program started over SSH has no desktop,
so start it through a scheduled task that runs in the logged-in user's session
(`schtasks /Create ... /RU <user> /IT`, then `schtasks /Run`).
