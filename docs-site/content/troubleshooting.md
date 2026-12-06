# Troubleshooting

## "Lighthouse could not start its engine"

The engine is the program inside Lighthouse that reads photos and develops them. It reports why it stopped when it can.

- **"The library is already open in another Lighthouse window"**: close the other window and try again.
- **"The engine stopped" on an Apple Silicon Mac with an older release** (0.9.1 or earlier): update to the newest release. Older builds could not find part of the engine.

## macOS says the app cannot be opened

The app is not signed. Control-click it and choose *Open*, or use *System Settings > Privacy & Security > Open Anyway*.

## Windows shows "Windows protected your PC"

The installer is not signed. Choose *More info*, then *Run anyway*.

## Lighthouse says an update is available when I have the newest

Releases 0.9.0 and 0.9.1 for macOS compared against a wrong version number. Install the newest release.

## Select subject says it is not available

The Intel Mac app does not include it. Other builds do, and the first use needs an internet connection to download the model.

## Imported Lightroom edits look different

Lighthouse's engine is not Adobe's, so the same slider value gives a similar but not identical look. See [Moving from Lightroom](lightroom.html).

## Report a problem

Open an issue at [github.com/douggreenak/Lighthouse/issues](https://github.com/douggreenak/Lighthouse/issues). Say which system and release you have and what you did.
