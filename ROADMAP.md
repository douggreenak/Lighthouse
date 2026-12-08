# Lighthouse roadmap

Goal: a cross-platform replacement for Lightroom Classic that looks and feels native on macOS, Windows and Linux. The architecture is in [doc/NATIVE_UI_PLAN.md](doc/NATIVE_UI_PLAN.md).

Work is tracked in [GitHub issues](https://github.com/douggreenak/Lighthouse/issues) and grouped into milestones. This file is the overview; the issues are the source of truth for status.

## Where we are

Lighthouse 1.0 is the first release that covers a Lightroom Classic workflow end to end on all three systems: import, cull, edit (including local adjustments, healing and subject selection), export, and bring a Lightroom catalog across. The latest release is on the [releases page](https://github.com/douggreenak/Lighthouse/releases); what changed in each is in [CHANGELOG.md](CHANGELOG.md).

- A native client for each system: GTK 4 + libadwaita on Linux, SwiftUI on macOS, WinUI 3 on Windows, over one headless engine with a documented API ([doc/ENGINE_API.md](doc/ENGINE_API.md)).
- Installers: a `.deb` and an AppImage for Linux, a `.dmg` for each Mac architecture, a Windows installer. None is signed or notarized, by choice.
- Documentation site: https://douggreenak.github.io/Lighthouse/

### What 1.0 means

Lighthouse 1.0 is a promise about what works, not about what is missing. The limits, stated up front:

- **Not signed.** macOS and Windows warn on first run. The install page says how to get past it.
- **Lightroom import is partial.** Ratings, labels, flags, keywords, collections, simple smart collections, virtual copies, crops, curves, color grading, HSL and the basic sliders come across. Local adjustments, spot removal, black and white, AI masks and camera profiles do not; the import names them. See [doc/MIGRATING_FROM_LIGHTROOM.md](doc/MIGRATING_FROM_LIGHTROOM.md).
- **Subject selection only.** Sky and background masks are not in (#53). Subject selection is not in the Intel Mac build.
- **Accessibility is partly done.** Every control has an accessible name and the sliders work from the keyboard, but painting a brush, placing spots and dragging crop or mask handles need a pointer, and no screen reader pass has been done (#45).
- **Preview speed.** About 0.1 s for a JPEG at 512 px; raw files and larger sizes are slower, and a full-resolution preview (up to 8192 px) takes longer (#46). Exports and thumbnails run in the background without holding up edits.
- **Tested by CI on all three systems; run by hand mostly on Linux, an Intel Mac and one Windows PC.** Apple Silicon is built and smoke-tested by CI but has had little hands-on testing.

## Milestones

| Milestone | Focus | Status |
|---|---|---|
| v0.3 to v0.6 | Engine API, the three native clients | done |
| v0.7 Lightroom migration | Develop settings, collections, presets, virtual copies | done as far as the notes above say |
| [v1.0 Lightroom parity](https://github.com/douggreenak/Lighthouse/milestone/6) | Masks, healing, batch edit, map, print, slideshow, culling | done |
| [v1.1 Polish](https://github.com/douggreenak/Lighthouse/milestone/7) | Sky and background masks, card detection, preview speed, screen reader pass | planned |

## Next up, in order

1. **Lightroom local adjustments on import.** The reason many people will try this and the largest gap in the importer. Needs a catalog that contains graduated filters, radial filters and brushes to build against.
2. **Preview speed (#46).** A persistent develop and pipe per open photo, or a smaller "smart preview" source while a slider moves. About 150 ms of each preview is fixed setup cost that only this removes. Also check Mac slider smoothness and the Windows filmstrip on real hardware.
3. **Accessibility (#45).** Keyboard operation of the picture-area tools, then a pass with Orca, NVDA and VoiceOver.
4. **Sky and background masks (#53)** and **card detection (#54).**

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
