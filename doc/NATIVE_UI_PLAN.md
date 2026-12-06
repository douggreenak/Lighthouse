# Native front ends for Lighthouse

Goal: on each platform Lighthouse should look and behave like a native app,
not a themed GTK app.

| Platform | UI toolkit | Look |
|---|---|---|
| macOS 26+ | SwiftUI + AppKit | Liquid Glass, system menu bar, SF font, accent color |
| Windows 11 | WinUI 3 (Windows App SDK) | Fluent, Mica, Segoe UI Variable |
| Linux | GTK 4 + libadwaita | GNOME HIG, system accent color and dark mode |

## Architecture

The engine stays C: the pixelpipe, the 100+ processing modules, the SQLite
library, XMP sidecars, import and export. It runs as a headless process,
`darktable-mcp` (`src/mcp/`), which already speaks JSON-RPC 2.0 over stdio and
offers: import, film rolls, image listing, ratings and color labels, metadata,
history, styles, module schemas, rendering to PNG and export.

Each native app is a thin client: it launches the engine as a child process and
talks JSON-RPC. No GTK in the engine path, so each UI is written once, natively.

```
 SwiftUI app  --\
 WinUI 3 app  ---+-- JSON-RPC over stdio --> lighthouse-engine (the engine library)
 GTK4 app     --/
```

The existing GTK 3 app stays as the full-featured editor until the native apps
catch up, and is the fallback on all platforms.

## Known gaps in the engine API (to build first)

1. **Thumbnails**: a fast cached thumbnail call (`render` works but is slow per image).
2. **Live preview**: a render call that takes slider values and returns a small
   preview quickly, with cancellation of stale requests.
3. **Module panels from schema**: `module_schema` gives field names, types and
   ranges, so sliders can be generated; labels and grouping need a curated map.
4. **Events**: the server only answers requests; a change feed is needed for
   multi-window consistency.
5. **Masks, crops, curves**: no API yet. These need dedicated protocol work.

## Order of work

1. Engine API gaps 1 and 2 (testable on Linux).
2. GTK 4 + libadwaita client (can be run and screenshotted here).
3. SwiftUI client: library grid, viewer, Basic panel, Liquid Glass chrome.
4. WinUI 3 client: same scope, Mica.
5. Per-platform packaging, CI build jobs for each client.
6. Grow each client toward the GTK 3 app: more modules, masks, export, print.

## What can be verified where

This development machine is Linux. Windows and macOS clients can only be built
and compile-checked in GitHub Actions; nobody has looked at them on a real
Windows or Mac display. Expect visual iteration to need the owner's testing and
screenshots from those machines.

## Honest scope

A full replacement of the darkroom (masks, curves, 100+ module panels) in three
native toolkits is a multi-month effort. The first native milestone is the
library plus a Basic-panel editor; everything else remains in the GTK 3 app until
ported.
