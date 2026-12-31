# Handoff

For an agent (or person) taking over Lighthouse. Written 2026-12-30, at release 1.0.90. GitHub issues are the source of
truth for what is open; this file says how the work is done.

## Start here

1. Read this file, then [AGENTS.md](AGENTS.md) (darktable's rules for agents) with the exceptions below.
2. `gh issue list -R douggreenak/Lighthouse` for open work. Always pass `-R`: a clone with an `upstream` remote can
   otherwise talk to darktable.
3. `git log --oneline -30` and the top of [CHANGELOG.md](CHANGELOG.md) for what changed lately.

Machine names, how to log in to them and other details of the owner's computers are deliberately not in this public
repository. They are in the private repository `douggreenak/Lighthouse-devkit`, with the helper scripts that only work
on those computers.

## Where things stand

- **Released:** 1.0.90 (Linux `.run` and AppImage, Windows setup, macOS universal disk image).
- **Open issues:**

| Issue | What is left | What it needs |
|---|---|---|
| [#322](https://github.com/douggreenak/Lighthouse/issues/322) KDE: app sometimes does not open | cause unknown | the reporter's logs, or a Plasma Wayland machine |
| [#75](https://github.com/douggreenak/Lighthouse/issues/75) Painting and AI | generative Remove, selecting parts of people, reflection removal | an inpainting model with a permissive license, and a way to store its pixels in the edit |
| [#217](https://github.com/douggreenak/Lighthouse/issues/217) Assisted culling | closed eyes, sharpness of a face | test material; see "No pictures of people" below |
| [#210](https://github.com/douggreenak/Lighthouse/issues/210) HDR | HDR editing and output | an HDR display |
| [#63](https://github.com/douggreenak/Lighthouse/issues/63) Display color | wide-gamut output, showing the display profile | a wide-gamut display |
| [#57](https://github.com/douggreenak/Lighthouse/issues/57) Accessibility | a screen reader pass, high contrast on Windows and macOS | a person listening and looking |
| [#320](https://github.com/douggreenak/Lighthouse/issues/320) Network share loss | released; only a look on a real Windows screen | a Windows desktop |

- **Built but not looked at on screen:** on Windows and macOS, the screens added in 1.0.89 and 1.0.90 (printing
  layouts, gallery export, panel hiding and second window, smart previews, People, depth blur, hover selection) are
  compiled and unit tested by CI (macOS also built on an Intel Mac) but mostly not seen running. Treat them as unverified.
- **Known imperfections:** large AI removals can leave a patchy sky or a visible seam on textured ground (#75).
- **Skipped tests:** `test_faces.py` and `test_people_ui.py` need a `FACES` folder of portraits, which this project does
  not keep.

## The owner's standing instructions

These override AGENTS.md where they differ.

- **Commit and push every change to `main`** without asking. End commit messages with a `Co-Authored-By:` line naming
  the model; end PR descriptions with the Claude Code line. Everything else in AGENTS.md about commits applies (every
  commit builds, American English, ASCII punctuation, comments say why, stage only what you touched).
- **Release at milestones,** for all platforms. See [doc/RELEASING.md](doc/RELEASING.md).
- **Features go to all clients** (Linux, macOS, Windows, and the tablet page where it applies).
- **Friendlier than Lightroom Classic:** plain names, uncluttered screens, advanced things folded away. Cut what nearly
  nobody uses and say what was cut. Tethering and cloud sync are excluded. No code signing, no Flatpak.
- **Write a task down as a GitHub issue before doing a batch of work** (label `polish` for audit findings).
- **No pictures of people.** Do not search for, download or keep photos of people, not even public-domain ones for tests.
- **Never lock the owner out** and never encrypt anything; keep security measures modest.
- **The internet connection can be slow or metered:** no needless downloads (`release-mac-dmg.sh --low-data`, copy models
  between machines).
- **Public repository:** documentation pictures use only `doc/sample-photos` or CC0 landscapes, and show no file paths,
  addresses or codes from the owner's computers.
- **The tablet page is controls only** (no photo), with a reset on each slider, installable as a web app.
- **Sliders:** Highlights, Whites, Shadows and Blacks sit together but stay separate. In the editor, scrolling moves only
  the Roll slider of the crop tool.
- GPU (OpenCL) processing was not turned on by default; ask before doing so.

## How the project is put together

- `src/mcp`: the headless engine (`lighthouse-engine`), JSON-RPC over stdio. Tools are declared in
  `data/mcp_tools.json`; [doc/ENGINE_API.md](doc/ENGINE_API.md) is generated (`python3 tools/gen_engine_api.py`).
- `clients/linux` (GTK 4, Python), `clients/macos` (SwiftUI), `clients/windows` (WinUI 3 over `Lighthouse.Core`).
- `data/remote`: the tablet page.
- Generated files, checked by CI: `gen_engine_api.py`, `gen_develop_cs.py`, `gen_remote_sliders.py`,
  `gen_tracks_swift.py` (all in `tools/`, each with `--check`). Run them after changing sliders or tools.
- AI models are not in the repository. The engine downloads each one on first use after asking
  (`src/mcp/dt_bridge_matte.c`, `_models[]`, with checksums) into `~/.local/share/darktable/models`.
- GPL engine, permissive licenses only for added models and dependencies.

## Build and test (Linux)

```sh
git submodule update --init
cmake -S . -B ../build -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=ON    # a second tree with -DUSE_AI=ON for AI work
cmake --build ../build -j4
tools/run-linux-tests.sh                       # every client test, about 45 minutes
ENGINE=../build-ai/bin/lighthouse-engine MODELS=$HOME/.local/share/darktable/models \
  tools/run-linux-tests.sh test_depth_blur.py  # an AI test
```

- Engine, a large raw file or an AI model can take several GB. On a shared machine run them in a memory-capped scope
  (`systemd-run --user --scope -p MemoryMax=5G -p MemorySwapMax=0`, or set `WRAP=` for the test script), and no more than
  two engines at once. Uncapped runs have taken down the whole session before.
- Never start `Xvfb` on a fixed display number (another session may own it); the script uses `-displayfd`.
- Never `pkill -f` a pattern that also appears in your own command line.
- Changes under the pixelpipe or `src/iop` also need darktable's integration tests (see AGENTS.md).

## macOS and Windows

- CI builds and unit tests both clients; `swift test` needs Xcode, which CI has.
- **Windows C traps:** `near`, `far` and `small` are macros in Windows headers; do not use them as names in `src/mcp`.
- The C# client has no local toolchain on Linux, so read the CI result after every push that touches it, job by job.
- GitHub often has no free Apple Silicon runner: a macOS job shown as cancelled with no steps is not a failure;
  `gh run rerun RUN_ID --failed`.

## Release checklist

1. Notes under `## X.Y.Z` in `CHANGELOG.md`; full Linux tests pass; CI jobs on `main` read one by one.
2. `git tag vX.Y.Z && git push origin vX.Y.Z`.
3. Every push to `main` also starts a "Release packages" run that only duplicates CI: cancel it (`gh run cancel`).
4. When the tag's run has finished: `env -u TMPDIR tools/release-mac-dmg.sh --low-data vX.Y.Z RUN_ID`.
5. Check the release has all four downloads (`tools/verify-release.sh vX.Y.Z`).

## Ideas that were not asked for

[ROADMAP.md](ROADMAP.md) has them. Ask before adding a dependency, changing the database schema, or downloading a large
model.
