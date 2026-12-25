# Tablet companion

The engine can serve a web page that works as a remote control for the project that is open: the develop sliders, each with its own
reset, next and previous, a library grid to pick from, undo and redo, Auto, Reset all, presets, stars, reject and color labels. It
shows no picture of the photo being edited; that is watched in the app.
It is made for an iPad Air 1st generation (Safari 12 on iOS 12.5) and works in any browser.

**Switch it on:** Photo menu, "iPad and tablet companion…" (Linux, macOS and Windows). The window shows a PIN and the addresses to open
(for example `http://192.168.1.20:8765/`). "Start it when this project opens" keeps it on. It is off until you switch it on.

**Working together:** slider values travel both ways as they move (`lighthouse/live` on stdio, `/api/live` over HTTP, where a browser's
question is held until there is news). Nothing is saved by this; whoever moves a slider saves it. Opening a photo on one side takes an
open editor or viewer on the other side to it, and a photo picked or changed on the tablet is opened in the app if it was not.
The connection that carries slider values is kept open, which saves a round trip for each value.

**Safety:** plain HTTP on your own network; do not forward the port to the internet. The PIN is needed to sign in; five wrong PINs lock
sign-in for 30 seconds. A signed-in tablet can use only these engine tools: list_images, list_film_rolls, get_history, get_metadata,
set_rating, set_color_label, list_styles, apply_style, keep_history, reset_history, auto_settings, commit_edit, list_tags, plus thumbnails.
It cannot export, import, or read files.

**Engine tools:** `remote_start {port?, pin?}`, `remote_stop`, `remote_status` (see ENGINE_API.md). The page itself is in
`data/remote/` (installed to `share/darktable/remote`); `sliders.js` is generated from the Linux client's slider table by
`tools/gen_remote_sliders.py` (`--check` says whether it is up to date). Everything in it is ES5 and is checked by
`clients/linux/test_remote.py`, which also drives it in a browser with touch emulation when Chromium is installed.

**As an app (PWA):** `manifest.webmanifest`, icons and a service worker (`sw.js`, served at `/sw.js`). Over plain HTTP a browser
ignores the service worker; "Add to Home Screen" still works. The page keeps the PIN it signed in with, to sign in again after the
engine restarts.

**Not tested:** on real iPad hardware, or installed from a real phone's browser.
