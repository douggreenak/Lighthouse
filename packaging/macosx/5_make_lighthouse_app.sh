#!/bin/bash
#
# Turn the package made by 3_make_hb_darktable_package.sh into the Lighthouse app: the native SwiftUI
# client, with the headless engine and its libraries inside. The darktable window is not shipped.
#
# Run it after step 3 and before step 4 (which then builds the disk image of what is in the package folder).

set -e -o pipefail
export PATH="/usr/bin:/bin:$PATH"

scriptDir=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$scriptDir/../.." && pwd)
pkg="$repo/build/macosx/package"
app="$pkg/Lighthouse.app"

# the version of this build: the newest v* tag, without the v and anything after the numbers
full=$(cd "$repo" && git describe --tags --match 'v*' 2>/dev/null | sed 's/^v//' || true)
version=$(echo "${full:-0.0.0}" | sed -E 's/^([0-9]+(\.[0-9]+)*).*/\1/')

(cd "$repo/clients/macos" && swift build -c release)
client="$(cd "$repo/clients/macos" && swift build -c release --show-bin-path)/Lighthouse"
[ -x "$client" ] || { echo "the Swift client was not built"; exit 1; }

rm -rf "$app"
mv "$pkg/darktable.app" "$app"
macos="$app/Contents/MacOS"

# keep the engine and the command-line tools; drop the GTK window and what only it uses
rm -f "$macos/darktable" "$macos/darktable-chart" "$macos/darktable-cltest" "$macos/darktable-mcp"
cp "$client" "$macos/Lighthouse"
[ -x "$macos/lighthouse-engine" ] || { echo "lighthouse-engine is missing from the bundle"; exit 1; }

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

# the whole bundle again: its seal covers the new executable
codesign --deep --force --preserve-metadata=entitlements,requirements,flags,runtime \
    -i "io.github.douggreenak.Lighthouse" -s - "$app"

# it must be the Lighthouse app, not darktable's window
[ ! -e "$macos/darktable" ] || { echo "the darktable window is still in the bundle"; exit 1; }
"$macos/Lighthouse" --version
echo "built $app"
