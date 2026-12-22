# Feature parity: Linux, macOS, Windows

Audited 2026-12-21 against v1.0.53 sources (engine tools called by each client, menu and button labels, source search).
The engine is shared, so every engine feature exists everywhere; the gaps are in the three clients.
"Yes" means the code is there. It does not mean it was looked at on a real machine (see each client's HANDOFF.md).

| Feature | Linux | macOS | Windows |
|---|---|---|---|
| Projects (new, open, recent) | yes | yes | yes |
| Project on a network share (work copy, push back, no freeze) | yes | no | no |
| Folder opens in the background with progress | yes | no | no |
| Photos not found: one window, locate each folder, "all in one folder" | yes | single alert, one folder | single prompt, one folder |
| Rename folders in the sidebar (Lighthouse only) | yes | no | no |
| Write XMP files on request (Photo menu) | yes | no | no |
| HDR / panorama merge | yes | yes | yes |
| Merge settings window, make the merge again, keep or hide sources | yes | no | no |
| Filter bar, sort, quick filters with counts, grid size | yes | yes | yes |
| Cull keys, Undo in the grid, invert selection | yes | no grid undo, no invert | no grid undo, no invert |
| Import: folder, copy/rename/preset, camera card, drag and drop | yes | yes | yes |
| Import individual pictures (not a folder) | yes | yes | not found |
| Lightroom catalog and sidecar import, Lightroom presets | yes | yes | yes |
| Library check, backup, restore | yes | yes | yes |
| Survey, map, slideshow, print | yes | yes | yes |
| In-app update | yes | yes | yes |
| Photo info panel | yes | yes | not found |
| Keyboard shortcuts window | yes | no | no |
| Develop panels, tone curve, crop, spot removal, local adjustments | yes | yes | yes |
| Brush: erase with Alt, strengthen by overlapping, edge feather | yes | partly (feather; erase and overlap not checked) | partly (feather; erase not checked) |
| Select subject / sky / background | yes | yes | yes |
| AI Remove | yes | no | no |
| Before/after, clipping, histogram, 1:1 and wheel zoom, filmstrip | yes | yes | yes |
| Interim preview while a photo loads, picture cache on disk | yes | no | no |
| Engine stops: restarts itself, reopens the same photo | yes | no | no |
| Engine crash: error window with the crash trace | yes | alert only | alert only |
| Own error log (uncaught errors) | yes | no | no |
