# Handoff: Windows client (for a Claude session running on Windows)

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
(`editor.py`) and `clients/macos`, built from `DevelopTable` (57 sliders in six
sections). Use `Develop.StackFor` and `ValuesFromHistory`; they are tested. Live
preview: ask for a small `preview` while a slider moves and a large one after it
stops (see `clients/linux/lighthouse_gtk/editor.py`).

Screenshots that go in this repo must show only `doc/sample-photos`, never other
people's images: the repo is public.

## Seen on a real Windows machine

Nothing yet.
