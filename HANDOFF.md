# Handoff

For an agent (or person) taking over Lighthouse. Written 2026-12-30, at release 1.0.90; open issues updated 2026-12-31. GitHub issues are the source of
truth for what is open; this file says how the work is done.

## Start here

1. Read this file, then [AGENTS.md](AGENTS.md) (darktable's rules for agents) with the exceptions below.
2. `gh issue list -R douggreenak/Lighthouse` for open work. Always pass `-R`: a clone with an `upstream` remote can
   otherwise talk to darktable.
3. `git log --oneline -30` and the top of [CHANGELOG.md](CHANGELOG.md) for what changed lately.

**You have this repository, GitHub and your own computer, nothing else.** The earlier work also used the owner's Macs and a
Windows PC; you have no access to them or to any of their logins, and nothing here assumes you do. What that changes:

- **Windows and macOS:** CI is your only compiler and test run for them, unless your computer is one. Do not say a screen
  works when it has only been compiled.
- **Releases:** you can release Linux and Windows. The Mac disk image needs an Intel Mac (below).
- **Looking at things:** if something can only be checked on hardware you do not have, say so and ask the owner to look.

## Where things stand

- **Released:** 1.0.90 (Linux `.run` and AppImage, Windows setup, macOS universal disk image).
- **On `main`, not yet released:** about sixty fixes noted under 1.0.91 in CHANGELOG.md. The Mac and Windows ones
  were made on Linux: they are compiled and unit tested by CI only, and none has been seen running.
- **Open issues:**

| Issue | What is left | What it needs |
|---|---|---|
| [#322](https://github.com/douggreenak/Lighthouse/issues/322) KDE: app sometimes does not open | cause unknown | the reporter's logs, or a Plasma Wayland machine |
| [#75](https://github.com/douggreenak/Lighthouse/issues/75) Painting and AI | generative Remove, selecting parts of people, reflection removal | an inpainting model with a permissive license, and a way to store its pixels in the edit |
| [#217](https://github.com/douggreenak/Lighthouse/issues/217) Assisted culling | closed eyes, sharpness of a face | test material; see "No pictures of people" below |
| [#210](https://github.com/douggreenak/Lighthouse/issues/210) HDR | HDR editing and output | an HDR display |
| [#63](https://github.com/douggreenak/Lighthouse/issues/63) Display color | wide-gamut output, showing the display profile | a wide-gamut display |
| [#57](https://github.com/douggreenak/Lighthouse/issues/57) Accessibility | a screen reader pass, high contrast on Windows and macOS | a person listening and looking |
| [#320](https://github.com/douggreenak/Lighthouse/issues/320) Network share loss | released; only a look on a real Windows screen | a Windows desktop, or the owner's eyes |

- **Built but not looked at on screen:** on Windows and macOS, the screens added in 1.0.89 and 1.0.90 (printing
  layouts, gallery export, panel hiding and second window, smart previews, People, depth blur, hover selection) are
  compiled and unit tested by CI but mostly not seen running. Treat them as unverified.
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
- **Public repository:** documentation pictures use only `doc/sample-photos` or CC0 landscapes, and show no file paths,
  addresses or codes from the owner's computers.
- **The tablet page is controls only** (no photo), with a reset on each slider, installable as a web app.
- **Sliders:** Highlights, Whites, Shadows and Blacks sit together but stay separate. In the editor, scrolling moves only
  the Roll slider of the crop tool.
- GPU (OpenCL) processing was not turned on by default; ask before doing so.

## Left out of Lightroom Classic on purpose

The owner was told of each. Tethered capture, cloud sync, books, publish services, plug-ins, the Painter tool, Quick
Develop, the parametric curve, custom drag order, reference view, navigator and loupe extras, spiral and triangle crop
overlays, emailing on export, vectorscope, per-camera defaults, convert to DNG, and panorama boundary warp, projection
choices and 32-bit DNG results.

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

The packages needed are the ones the Linux job in `.github/workflows/ci.yml` installs, plus `xvfb`, `python3-gi`,
`gir1.2-gtk-4.0` and `gir1.2-adw-1` (1.6 or newer) for the client tests.

```sh
git submodule update --init
cmake -S . -B ../build -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=ON    # a second tree with -DUSE_AI=ON for AI work
cmake --build ../build -j4
tools/run-linux-tests.sh                       # every client test, about 45 minutes
ENGINE=../build-ai/bin/lighthouse-engine MODELS=$HOME/.local/share/darktable/models \
  tools/run-linux-tests.sh test_depth_blur.py  # an AI test
```

- CI runs every one of these too, in four shares (`Linux_client_tests_1` to `4`), against the build of the same run. Try
  a branch with `gh workflow run ci.yml -R douggreenak/Lighthouse --ref BRANCH`. Tests that skip themselves are listed
  as skipped, not passed: AI tests always are there, as no models are downloaded, and so is the browser half of
  `test_remote.py`. A test that fails for an open bug goes in `.ci/known-test-failures.txt` with its issue.
- Engine, a large raw file or an AI model can take several GB. On a shared machine run them in a memory-capped scope
  (`systemd-run --user --scope -p MemoryMax=5G -p MemorySwapMax=0`, or set `WRAP=` for the test script), and no more than
  two engines at once. Uncapped runs have taken down the whole session before.
- Never start `Xvfb` on a fixed display number (another session may own it); the script uses `-displayfd`.
- Never `pkill -f` a pattern that also appears in your own command line.
- Changes under the pixelpipe or `src/iop` also need darktable's integration tests (see AGENTS.md).
- GTK can stall about 25 s at startup in a headless session on desktop-portal timeouts; the test script avoids it.
- Random clicking over the whole window found some of the worst bugs here; repeat something like it after big UI changes.

## macOS and Windows

- CI builds and unit tests both clients; `swift test` needs Xcode, which CI has. It also builds the engine on both
  systems, runs `tools/run-engine-tests.py` against it, and runs the Swift and C# engine tests. No screen is looked at.
- **Windows C traps:** `near`, `far` and `small` are macros in Windows headers; do not use them as names in `src/mcp`.
- The C# client has no local toolchain on Linux, so read the CI result after every push that touches it, job by job.
- GitHub often has no free Apple Silicon runner: a macOS job shown as cancelled with no steps is not a failure;
  `gh run rerun RUN_ID --failed`.

## Release checklist

1. Notes under `## X.Y.Z` in `CHANGELOG.md`; full Linux tests pass; CI jobs on `main` read one by one, never summarized
   by a script before tagging.
2. `git tag vX.Y.Z && git push origin vX.Y.Z`. CI builds and attaches the Linux and Windows downloads.
3. Every push to `main` also starts a "Release packages" run. It is not a copy of CI: it builds the packages, on an
   older Linux with an older compiler than CI's. Let it finish before tagging when C code or packaging changed.
4. Check what is attached: `gh release view vX.Y.Z --json assets`.

**The Mac disk image.** It holds Apple Silicon and Intel in one app. CI builds only the Apple Silicon half: Homebrew no
longer ships Intel libraries, so the Intel job builds everything from source and runs out of GitHub's six hours.
`tools/release-mac-dmg.sh` builds that half on an Intel Mac reached over ssh (`MAC_HOST`). Without one, publish Linux and
Windows and tell the owner the Mac image is missing. That is safe: the Mac app's updater passes over a release with no
Mac package (see [doc/RELEASING.md](doc/RELEASING.md)). Do not upload an Apple Silicon only image under the
`-macos.dmg` name, which Intel Macs would install. `tools/verify-release.sh` will report the Mac image as missing.

## Ideas that were not asked for

[ROADMAP.md](ROADMAP.md) has them. Ask before adding a dependency, changing the database schema, or downloading a large
model.
