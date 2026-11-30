# Lighthouse roadmap

Goal: a cross-platform replacement for Lightroom Classic that looks and feels native on macOS, Windows and Linux. The architecture is in [doc/NATIVE_UI_PLAN.md](doc/NATIVE_UI_PLAN.md).

Work is tracked in [GitHub issues](https://github.com/douggreenak/Lighthouse/issues) and grouped into milestones. This file is the overview; the issues are the source of truth for status.

## Where we are (v0.2.0)

- The full darktable editor under the Lighthouse name, theme and icon, with a Lightroom-style Basic panel.
- `tools/lrcat2xmp.py` carries ratings, labels and keywords over from a Lightroom catalog (tested on a synthetic catalog only).
- Installers for Linux, Windows and macOS, built by CI and never installed on a real machine yet.

## Milestones

| Milestone | Focus | Status |
|---|---|---|
| [v0.3 Foundations](https://github.com/douggreenak/Lighthouse/milestone/1) | Engine API (thumbnails, live preview, events), CI and tests, install testing | next |
| [v0.4 Linux native client](https://github.com/douggreenak/Lighthouse/milestone/2) | GTK 4 + libadwaita: library, viewer, Basic panel, export, Flatpak | planned |
| [v0.5 macOS native client](https://github.com/douggreenak/Lighthouse/milestone/3) | SwiftUI with Liquid Glass, same scope | planned |
| [v0.6 Windows native client](https://github.com/douggreenak/Lighthouse/milestone/4) | WinUI 3 with Mica, same scope | planned |
| [v0.7 Lightroom migration](https://github.com/douggreenak/Lighthouse/milestone/5) | Develop settings, collections, presets, virtual copies | planned |
| [v1.0 Lightroom parity](https://github.com/douggreenak/Lighthouse/milestone/6) | Masks, healing, batch edit, map, print, tether, sync | planned |

## Rules of the road

- The GTK 3 app stays as the full editor on every platform until a native client matches it.
- Windows and macOS clients can only be compiled in CI from the Linux dev machine. Issues labeled `needs-device-testing` need someone with that hardware.
- Dates are not promised. Milestones are ordered by dependency, not by calendar.

## Open questions

- Apple Developer account for signing and notarization (issue #25).
- Windows code signing certificate (issue #30).
- Whether to offer any library sync (issue #43).
