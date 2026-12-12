# Install

Download the package for your system from the [releases page](https://github.com/douggreenak/Lighthouse/releases). The newest release is at the top.

## Windows

Run `Lighthouse-X.Y.Z-win64-setup.exe`. You choose whether to install just for you (no administrator needed) or for all users. It adds a Start menu entry and an uninstaller.

The installer is not signed, so Windows may show a "Windows protected your PC" notice the first time. Choose *More info*, then *Run anyway*.

## macOS

Open `Lighthouse-X.Y.Z-macos.dmg`. It is one app for both Apple Silicon and Intel Macs (macOS 15 or newer). Drag Lighthouse to the Applications folder.

The app is not signed or notarized, so macOS will refuse to open it at first. Control-click (right-click) the app, choose *Open*, then *Open* again. If it still refuses, open *System Settings > Privacy & Security* and choose *Open Anyway*.

## Linux

Download `Lighthouse-X.Y.Z-x86_64.AppImage`. It needs no installation and works on any distribution:

```bash
chmod +x Lighthouse-*.AppImage
./Lighthouse-*.AppImage
```

## Updates

Lighthouse checks GitHub for a newer release and offers to download it, then installs it and restarts: the Mac app replaces itself, the Windows installer runs quietly over the existing install, and the Linux AppImage is replaced whole. Everything downloaded is checked against GitHub's checksum before it is installed. Your photos and library are not touched.
