# Install

Download the package for your system from the [releases page](https://github.com/douggreenak/Lighthouse/releases). The newest release is at the top.

::: linux
## Linux

Download `Lighthouse-X.Y.Z-linux-x86_64.run`, make it runnable and open it:

```bash
chmod +x Lighthouse-*.run
./Lighthouse-*.run
```

A setup window opens; press **Install**, then **Open Lighthouse**. It installs for your account only (no password), adds Lighthouse to your applications menu, and the menu entry has an **Uninstall Lighthouse** action. Without a desktop, or with `--silent`, it installs from the terminal.

If you would rather not install anything, `Lighthouse-X.Y.Z-x86_64.AppImage` runs from wherever you put it on any distribution (`chmod +x`, then run it). It needs libadwaita 1.6 or newer (with `python3-gi` and `gir1.2-adw-1`) for the Lighthouse interface; on an older system it opens the classic editor.
:::

::: mac
## macOS

Open `Lighthouse-X.Y.Z-macos.dmg`. It is one app for both Apple Silicon and Intel Macs (macOS 15 or newer). Drag Lighthouse to the Applications folder.

The app is not signed or notarized, so macOS will refuse to open it at first. Control-click (right-click) the app, choose *Open*, then *Open* again. If it still refuses, open *System Settings > Privacy & Security* and choose *Open Anyway*.
:::

::: windows
## Windows

Run `Lighthouse-X.Y.Z-win64-setup.exe`. You choose whether to install just for you (no administrator needed) or for all users. It adds a Start menu entry and an uninstaller.

The installer is not signed, so Windows may show a "Windows protected your PC" notice the first time. Choose *More info*, then *Run anyway*.
:::

For another system, choose it at the top of this page.

## Updates

Lighthouse checks GitHub for a newer release and offers to download it, then installs it and restarts. {mac: The app replaces itself. // windows: The installer runs quietly over the existing install. // linux: A copy made by the installer runs the newer installer over itself; an AppImage is replaced whole.} Everything downloaded is checked against GitHub's checksum before it is installed. Your photos and library are not touched.
