# Install

Download the package for your system from the [releases page](https://github.com/douggreenak/Lighthouse/releases). The newest release is at the top.

## Windows

Run `Lighthouse-X.Y.Z-win64-setup.exe`. You choose whether to install just for you (no administrator needed) or for all users. It adds a Start menu entry and an uninstaller.

`Lighthouse-native-win64.zip` is the same app as a folder: unzip it anywhere and run `Lighthouse.exe`.

The installer is not signed, so Windows may show a "Windows protected your PC" notice the first time. Choose *More info*, then *Run anyway*.

## macOS

Open the `.dmg` for your Mac: `arm64` for Apple Silicon, `x86_64` for Intel. macOS 15 or newer. Drag Lighthouse to the Applications folder.

The app is not signed or notarized, so macOS will refuse to open it at first. Control-click (right-click) the app, choose *Open*, then *Open* again. If it still refuses, open *System Settings > Privacy & Security* and choose *Open Anyway*.

## Linux

Download the `.AppImage`, make it executable and run it:

```bash
chmod +x Lighthouse-*.AppImage
./Lighthouse-*.AppImage
```

## Updates

Lighthouse checks GitHub for a newer release and offers to download it. The download is checked against GitHub's checksum before it is installed. Your photos and library are not touched.

## Building from source

See the [README](https://github.com/douggreenak/Lighthouse#building) for the build steps.
