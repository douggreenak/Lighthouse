# Troubleshooting

## "Lighthouse could not start its engine"

The engine is the program inside Lighthouse that reads photos and develops them. It reports why it stopped when it can.

- **"The library is already open in another Lighthouse window"**: close the other window and try again.

::: mac
- **"The engine stopped" on an Apple Silicon Mac with an older release** (0.9.1 or earlier): update to the newest release. Older builds could not find part of the engine.
:::


::: mac
## Linux: the icon bounces and nothing opens

Run `lighthouse` in a terminal and see what it prints. A start from the applications menu is written to
`~/.local/state/lighthouse/start.log` (installer and .deb), and errors inside the app to
`~/.local/state/lighthouse/gtk-errors.log`. Send both with a report.

The new interface needs libadwaita 1.6 or newer (on Ubuntu, the packages `python3-gi` and `gir1.2-adw-1`); without it
the classic editor starts instead.

## macOS says the app cannot be opened

The app is not signed. Control-click it and choose *Open*, or use *System Settings > Privacy & Security > Open Anyway*.
:::

::: windows
## Windows shows "Windows protected your PC"

The installer is not signed. Choose *More info*, then *Run anyway*.
:::

::: mac
## Lighthouse says an update is available when I have the newest

Releases 0.9.0 and 0.9.1 for macOS compared against a wrong version number. Install the newest release.
:::

## Select subject says it is not available

The first use needs an internet connection to download the model. On an Intel Mac, install 1.0.81 or newer: earlier versions did not include it there. Select sky and Select background use the same model.

## Select sky says no sky was found

Small patches of sky between branches, and skies that look like a plain surface, can be missed. Press *Subject* and click the sky instead, or paint it with the brush.

## A busy wheel stays on screen

A spinner shows during slow jobs (checking the library, a backup restore, applying edits to many photos, selecting a subject, printing). It stops when the job ends. If one never stops, report it with what you were doing.

## Imported Lightroom edits look different

Lighthouse's engine is not Adobe's, so the same slider value gives a similar but not identical look. See [Moving from Lightroom](lightroom.html).

## The tablet cannot open the page

Check that both are on the same network, that the companion is switched on, and that the computer's firewall allows Lighthouse on your local network. Guest networks often keep devices apart.

## The tablet does not follow the computer

Pick the photo again on the tablet, or move a slider: that opens it on the computer. A photo inside a closed stack needs the stack opened first (Linux and Windows). If the page was left open across an update, reload it.

## Report a problem

Open an issue at [github.com/douggreenak/Lighthouse/issues](https://github.com/douggreenak/Lighthouse/issues). Say which system and release you have and what you did.
