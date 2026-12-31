# Feature parity: Linux, macOS, Windows

Audited 2026-12-21 against v1.0.53 sources; the macOS and Windows gaps were closed in v1.0.54 (see the changelog) (engine tools called by each client, menu and button labels, source search).
The engine is shared, so every engine feature exists everywhere; the gaps are in the three clients.
"Yes" means the code is there. It does not mean it was looked at on a real machine (see [HANDOFF.md](../HANDOFF.md)).
The table has not been audited since v1.0.54; what was added later was built for all three clients, and the screens added
in 1.0.89 and 1.0.90 have mostly not been seen running on Windows or macOS.

| Feature | Linux | macOS | Windows |
|---|---|---|---|
| Projects (new, open, recent) | yes | yes | yes |
| Project on a network share (work copy, push back, no freeze) | yes | yes | yes |
| Folder opens in the background with progress | yes | no | no |
| Photos not found: one window, locate each folder, "all in one folder" | yes | yes | yes |
| Rename folders in the sidebar (Lighthouse only) | yes | yes | yes |
| Write XMP files on request (Photo menu) | yes | yes | yes |
| HDR / panorama merge | yes | yes | yes |
| Merge settings window, make the merge again, keep or hide sources | yes | yes | yes |
| Filter bar, sort, quick filters with counts, grid size | yes | yes | yes |
| Cull keys, Undo in the grid, invert selection | yes | yes | yes |
| Import: folder, copy/rename/preset, camera card, drag and drop | yes | yes | yes |
| Import individual pictures (not a folder) | yes | yes | yes |
| Lightroom catalog and sidecar import, Lightroom presets | yes | yes | yes |
| Library check, backup, restore | yes | yes | yes |
| Survey, map, slideshow, print | yes | yes | yes |
| In-app update | yes | yes | yes |
| Photo info panel | yes | yes | yes |
| Keyboard shortcuts window | yes | yes | yes |
| Develop panels, tone curve, crop, spot removal, local adjustments | yes | yes | yes |
| Brush: erase with Alt, strengthen by overlapping, edge feather | yes | yes | yes (erased strokes shown in blue, not cut out) |
| Select subject / sky / background | yes | yes | yes |
| AI Remove | yes | yes | yes |
| Before/after, clipping, histogram, 1:1 and wheel zoom, filmstrip | yes | yes | yes |
| Interim preview while a photo loads, picture cache on disk | yes | yes (engine's saved pictures) | yes (engine's saved pictures) |
| Engine stops: restarts itself, reopens the same photo | yes | yes | yes |
| Engine crash: error window with the crash trace | yes | yes (in the alert) | yes (in the dialog) |
| Own error log (uncaught errors) | yes | yes | yes |

## What is still different after v1.0.54

- "Folder opens in the background with progress": Linux shows the import percentage from the engine's progress messages; macOS and Windows
  show a busy indicator only.
- Everything listed as "yes" for macOS and Windows above was built and unit tested (macOS: built on the Intel VM, tests run by CI; Windows:
  built and tested on the PC) but not all of it was driven by hand in the running app. Rating-key undo, the dialogs and the sidebar menus
  deserve a look by someone using the app.
