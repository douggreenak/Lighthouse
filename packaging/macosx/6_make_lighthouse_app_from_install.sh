#!/bin/bash
#
# Make Lighthouse.app and its disk image from a plain engine install, with no GTK window and no darktable build.
# This is how the Intel Mac disk image is made: Homebrew no longer has Intel bottles, so CI cannot build one
# in time, but a Mac that already has the libraries can.
#
#   6_make_lighthouse_app_from_install.sh INSTALL_DIR OUT_DIR
#
# INSTALL_DIR is a `ninja install` of a -DBUILD_GUI=OFF build. The result is OUT_DIR/Lighthouse-VERSION-ARCH.dmg.

set -e -o pipefail
export PATH="/usr/bin:/bin:/usr/sbin:/sbin:/usr/local/bin:$PATH"
inst=$(cd "$1" && pwd); mkdir -p "$2"; out=$(cd "$2" && pwd)
scriptDir=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$scriptDir/../.." && pwd)
full=$(cd "$repo" && git describe --tags --match 'v*' 2>/dev/null | sed 's/^v//' || true)
version=$(echo "${full:-0.0.0}" | sed -E 's/^([0-9]+(\.[0-9]+)*).*/\1/')
arch=$(uname -m)

(cd "$repo/clients/macos" && swift build -c release)
client="$(cd "$repo/clients/macos" && swift build -c release --show-bin-path)/Lighthouse"
[ -x "$client" ] || { echo "the Swift client was not built"; exit 1; }

app="$out/Lighthouse.app"
rm -rf "$app"; mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
"$scriptDir/bundle_engine.py" "$inst" "$app"
cp "$client" "$app/Contents/MacOS/Lighthouse"
cp "$scriptDir/Icons.icns" "$app/Contents/Resources/Icons.icns"

cat > "$app/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
	<key>CFBundleDevelopmentRegion</key><string>English</string>
	<key>CFBundleExecutable</key><string>Lighthouse</string>
	<key>CFBundleIconFile</key><string>Icons.icns</string>
	<key>CFBundleIdentifier</key><string>io.github.douggreenak.Lighthouse</string>
	<key>CFBundleInfoDictionaryVersion</key><string>6.0</string>
	<key>CFBundleName</key><string>Lighthouse</string>
	<key>CFBundleDisplayName</key><string>Lighthouse</string>
	<key>CFBundlePackageType</key><string>APPL</string>
	<key>CFBundleShortVersionString</key><string>${version}</string>
	<key>CFBundleVersion</key><string>${version}</string>
	<key>LSMinimumSystemVersion</key><string>14.0</string>
	<key>NSHighResolutionCapable</key><true/>
	<key>NSPrincipalClass</key><string>NSApplication</string>
</dict>
</plist>
PLIST
printf 'APPLLTHS' > "$app/Contents/PkgInfo"
codesign --deep --force -i "io.github.douggreenak.Lighthouse" -s - "$app"
# a machine with no window session (a headless VM) cannot start the app even for --version: it blocks in AppKit
if [ -z "${LIGHTHOUSE_SKIP_VERSION_CHECK:-}" ]; then
  "$app/Contents/MacOS/Lighthouse" --version
fi

dmg="$out/Lighthouse-${version}-${arch}.dmg"
rm -f "$dmg"
stage=$(mktemp -d); cp -R "$app" "$stage/"; ln -s /Applications "$stage/Applications"
hdiutil create -volname "Lighthouse" -srcfolder "$stage" -ov -format UDZO "$dmg"
rm -rf "$stage"
echo "built $dmg"
