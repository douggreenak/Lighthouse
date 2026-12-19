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

## Status

All three clients exist and ship (see the root README and CHANGELOG.md). The gap list and order of work below are the original plan, kept for the reasoning; the gaps are closed (previews, thumbnails, module schemas, change events, masks, crops, curves), except as ROADMAP.md says.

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

The main development machine is Linux, with an Intel Mac and a Mac VM for macOS. Windows is checked in GitHub Actions (build and unit tests) and, when the Windows PC is online, by hand. Expect visual iteration on Windows to need screenshots from that machine.

## Honest scope

The native clients cover the Lightroom Classic workflow (library, develop panels, masks, healing, culling, export). Old darktable modules without a native control still run in the engine when a photo was edited elsewhere but have no sliders; see docs-site/content/limits.md.
