## Install

One download per system. Pick yours from the files below (the Linux AppImage is a portable alternative, see below).

| System | Download |
|---|---|
| Windows 10 and 11 | `Lighthouse-X.Y.Z-win64-setup.exe` |
| macOS 15 or newer, Apple Silicon and Intel | `Lighthouse-X.Y.Z-macos.dmg` |
| Linux, any distribution (64-bit Intel/AMD) | `Lighthouse-X.Y.Z-linux-x86_64.run` |

### Windows

1. Download `Lighthouse-X.Y.Z-win64-setup.exe` and run it.
2. Choose whether to install just for you (no administrator needed) or for everyone on the PC, then follow the steps.
3. Open Lighthouse from the Start menu.

The installer is not signed, so Windows may say "Windows protected your PC". Choose **More info**, then **Run anyway**.

### macOS

1. Download `Lighthouse-X.Y.Z-macos.dmg` and double-click it.
2. Drag **Lighthouse** onto **Applications** in the window that opens.
3. Eject the disk image, then open Lighthouse from Applications or Launchpad.

The app is not signed or notarized, so macOS refuses to open it the first time. Control-click (right-click) Lighthouse, choose **Open**, then **Open** again. If that does not work, open **System Settings > Privacy & Security**, scroll down and choose **Open Anyway**. You only do this once.

### Linux

1. Download `Lighthouse-X.Y.Z-linux-x86_64.run`.
2. Make it runnable: in a terminal, `chmod +x Lighthouse-*.run`, or right-click the file, open Properties and turn on **Allow executing file as program**.
3. Double-click it (or run `./Lighthouse-*.run`). A setup window opens: press **Install**, then **Open Lighthouse**.

It installs for your account only, so no password is needed, and puts Lighthouse in your applications menu. Remove it from the menu entry's **Uninstall Lighthouse** action, or run `python3 ~/.local/share/lighthouse/uninstall.py --uninstall`. Your photos and library are never touched. Without a desktop (or with `--silent`) it installs from the terminal.

Prefer something portable? `Lighthouse-X.Y.Z-x86_64.AppImage` needs no installation: `chmod +x` it and run it. If it does not start, install FUSE 2 (`sudo apt install libfuse2` on Ubuntu and Debian), or run it with `--appimage-extract-and-run`.

### Updating

Lighthouse checks for a new release and offers it. Say yes and it downloads, installs and restarts by itself. Your photos and library are never touched. Copies older than 1.0.22 on Mac and Windows need one manual install of the newest release first. An AppImage keeps updating itself as an AppImage; a copy made by the Linux installer updates by running the newer installer.
