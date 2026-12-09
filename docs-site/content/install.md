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

**Debian, Ubuntu, Linux Mint and other Debian-based systems:** download `Lighthouse-X.Y.Z-amd64.deb` and install it:

```bash
sudo apt install ./Lighthouse-*.deb
```

Or double-click the file and choose your software installer. Lighthouse appears in the application menu, and `lighthouse` starts it from a terminal. To remove it: `sudo apt remove lighthouse`.

The package carries the libraries it needs. It starts the new GTK 4 interface when the system has libadwaita 1.6 or newer (`sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1`, installed for you as recommended packages) and the classic editor otherwise. `lighthouse-classic` always starts the classic editor.

**Any other distribution:** download the `.AppImage`. It needs no installation:

```bash
chmod +x Lighthouse-*.AppImage
./Lighthouse-*.AppImage
```

## Updates

Lighthouse checks GitHub for a newer release and offers to download it. On macOS and Windows it compares the files you have with the new release and downloads only the ones that changed, which is usually a small part of the whole package (on Windows, about a quarter of it; on macOS about a tenth). If that is not possible, for example behind a proxy that does not pass partial downloads, it downloads the whole package. Everything fetched is checked before it is installed. On Linux the AppImage is replaced whole. Your photos and library are not touched.

## Building from source

See the [README](https://github.com/douggreenak/Lighthouse#building) for the build steps.
