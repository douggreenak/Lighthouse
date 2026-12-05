# Lighthouse roadmap

Goal: a cross-platform replacement for Lightroom Classic that looks and feels native on macOS, Windows and Linux. The architecture is in [doc/NATIVE_UI_PLAN.md](doc/NATIVE_UI_PLAN.md).

Work is tracked in [GitHub issues](https://github.com/douggreenak/Lighthouse/issues) and grouped into milestones. This file is the overview; the issues are the source of truth for status.

## Where we are

Released: v0.4.0 (HSL panel, copy and paste settings, library health, faster previews). Before that, v0.3.0 (native clients for Linux, macOS and Windows), v0.2.0 and v0.1.0.

- The engine has cached thumbnails, a live `preview` that skips stale requests, and refuses a second engine on one library. Preview is about 0.5 s at 512 px, short of the 100 ms goal (#46).
- A GTK 4 + libadwaita client for Linux: library, viewer, seven edit panels with 81 sliders, undo and redo, histogram, culling keys, filters, presets, 100% zoom and pan, export.
- A SwiftUI client for macOS, run and driven on a real Mac: the same, plus filters, histogram, presets with undo, and Lightroom import.
- A WinUI 3 client for Windows with the same features as the other two (library, viewer with 81 sliders, histogram, undo, presets, zoom, culling keys, filters, export, Lightroom import). Run on a real Windows PC against the real engine; light mode and clicking through the menus are still unchecked.

Still true of v0.2.0:

- The full darktable editor under the Lighthouse name, theme and icon, with a Lightroom-style Basic panel.
- `tools/lrcat2xmp.py` carries ratings, labels and keywords over from a Lightroom catalog (tested on a synthetic catalog only).
- Installers for Linux, Windows and macOS, built by CI and never installed on a real machine yet.

## Milestones

| Milestone | Focus | Status |
|---|---|---|
| [v0.3 Foundations](https://github.com/douggreenak/Lighthouse/milestone/1) | Engine API (thumbnails, live preview, events), CI and tests, install testing | in progress |
| [v0.4 Linux native client](https://github.com/douggreenak/Lighthouse/milestone/2) | GTK 4 + libadwaita: library, viewer, edit panels, export, Flatpak | client done, packaging left |
| [v0.5 macOS native client](https://github.com/douggreenak/Lighthouse/milestone/3) | SwiftUI with Liquid Glass, same scope | client done, signing left |
| [v0.6 Windows native client](https://github.com/douggreenak/Lighthouse/milestone/4) | WinUI 3 with Mica, same scope | started, never run |
| [v0.7 Lightroom migration](https://github.com/douggreenak/Lighthouse/milestone/5) | Develop settings, collections, presets, virtual copies | planned |
| [v1.0 Lightroom parity](https://github.com/douggreenak/Lighthouse/milestone/6) | Masks, healing, batch edit, map, print, tether, sync | planned |

## Next up, in order

1. **Get the clients into people's hands.** Nothing native can be installed yet: Flatpak (#19), signed and notarized macOS build (#25), Windows installer (#30), and an install test of what CI already builds (#8).
2. **Finish the native clients.** Windows and macOS are run on real machines against the real engine (issues #26 to #29 closed). Left: light mode and menu flyouts on Windows, signing and installers (#25, #30), and a macOS build for Intel as well as arm64.
3. **Preview speed (#46).** About 0.5 s at 512 px against a 100 ms goal. The cost is rebuilding the pixelpipe on every call; keeping one pipe per open photo and changing only the modules that moved is the way to get there.
4. **Lightroom migration (#31 to #35).** The reason most people will try this. Develop settings first, because a catalog without its edits is not a migration.
5. **Local adjustments and healing (#36, #38).** The largest functional gap in daily use. darktable has masks and retouch; the work is a native editing surface for them. Local adjustments (#36) are in: gradient and radial masks driven by sliders in all three clients. Still to do: dragging masks on the photo, brush masks, and healing (#38).

## Ideas for making it better

Grouped by what they buy. None of these is promised; the ones that earn an issue move up.

### Speed, because Lightroom's weak spot is waiting

- Keep a live pipe per open photo (above), and a smaller one for the neighbors so Left and Right arrows are instant.
- Render previews from a half-size internal proxy while a slider moves, and the full-size result only when it settles. The Linux client already does this with two sizes; the engine could do it itself.
- Pre-generate thumbnails and 1:1 previews during import, in the background, ordered by what is on screen.
- Use the GPU (OpenCL) from the engine by default, with a clear fallback and a visible indicator of which path ran.
- A benchmark in CI that fails when preview latency or import rate regresses, so speed is guarded like correctness.

### The catalog, because that is what Lightroom Classic really is

- Smart collections and saved searches that survive between sessions, with a query language that is also usable from the engine API.
- Keyword hierarchies, synonyms and metadata presets applied at import.
- Stacks, virtual copies and snapshots (#34), with a proper compare view.
- Find duplicates and near-duplicates; flag bursts and suggest the sharpest frame.
- Catalog health: a verify-and-repair command, scheduled backups of the library database, and a "photos whose files moved" screen with a one-click relink.
- ~~Projects: a welcome screen with recent projects, and a project file you save where you like with its library beside it.~~ Done in all three clients.
- Plain files first: every edit and rating also lives in an XMP sidecar, so the catalog can be rebuilt from the photo folders. This is already how it behaves and should be stated as a promise.

### Culling and review

- ~~Survey and compare views, side by side with synchronized zoom and pan.~~ Done: zoom with + and -, pan together, F to fit.
- ~~A cull mode that shows only unrated photos and moves on after a decision.~~ Done: a switch in the filter; a decided photo leaves the list and the open editor moves to the next undecided one.
- Loupe overlays: focus peaking, highlight and shadow clipping, and a focus-check that jumps to the sharpest point.

### Develop

- Subject, sky and background masks from local models. The engine already ships an AI subsystem; expose it through the same API so all three clients get it at once.
- Denoise and raw-quality improvements through the same route.
- Before/after in split, side-by-side and swipe forms; snapshots to compare any two states.
- A history panel with named, branchable edit states rather than a linear list.
- Lens correction, perspective and crop with a proper on-image tool (#36 covers masks; these are separate).
- Soft proofing and an out-of-gamut warning, with a visible display profile per monitor.
- Auto-settings: one button that proposes exposure, contrast and white balance, always as ordinary slider moves you can undo.

### Import and export

- ~~Ingest presets: rename, add keywords and a develop preset, copy to a second drive, all in one pass.~~ Done as "Import with copy, rename and preset" (engine tool `ingest_images`); saving the settings as a named preset is not done.
- Detect a card or phone and offer to import only what is new.
- Export presets with output sharpening, watermarks, size limits and per-destination naming; a queue that survives a restart.
- Publish targets as plugins, not built in: folders, SFTP, and the services people actually use.

### Beyond Lightroom Classic

- **No subscription and no lock-in.** Open file formats (XMP, DNG, the library database) mean a user can leave at any time; that is a feature to say out loud.
- **A headless engine with a stable API.** Batch jobs, scripted exports, a command line, and a server mode on a NAS are all possible because the engine is not tied to a window. A documented, versioned API (#44) turns this into a plugin story: scripts in any language.
- **Linux as a first-class platform,** which Lightroom has never offered.
- **Local-only AI.** Tagging, face grouping and masks that run on the user's machine and never upload photos.
- **Optional sync** (#43) of the catalog and edits between machines through storage the user already owns, rather than a vendor cloud.

### Trust and quality

- Golden-image tests: a fixed set of photos and edits whose output is compared in CI, per platform, so a change that alters everyone's images cannot merge unseen.
- Real-catalog tests for the Lightroom importer (#7); a synthetic catalog proves little.
- Accessibility (#45): screen reader labels, keyboard-only operation, and high-contrast checks, built in rather than added at the end.
- Translations through the existing catalogs; strings in the native clients should come from the same place.
- Crash and data-loss safety: the app must never lose an edit; an autosave and an undo history that outlives a crash.
- No telemetry by default. If usage data is ever wanted, it is opt-in and documented.

### Project health

- A short, honest contributor guide for the native clients, since the engine side has its own.
- A public sample-photo set and an automated screenshot job, so docs never show an old UI.
- A release checklist that includes install tests on a clean machine for each platform.

## Rules of the road

- The GTK 3 app stays as the full editor on every platform until a native client matches it.
- Windows and macOS clients can only be compiled in CI from the Linux dev machine. Issues labeled `needs-device-testing` need someone with that hardware.
- Dates are not promised. Milestones are ordered by dependency, not by calendar.

## Open questions

- Apple Developer account for signing and notarization (issue #25).
- Windows code signing certificate (issue #30).
- Whether to offer any library sync (issue #43).
