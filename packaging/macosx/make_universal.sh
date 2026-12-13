#!/bin/bash
# Merge the Apple Silicon and the Intel Lighthouse.app into one app that runs natively on both, and make its disk image.
#
#   make_universal.sh ARM_APP INTEL_APP OUT_DIR VERSION
#
# The arm app is the base. Every Mach-O file the two have under the same name (the client, the engine, the plug-ins and
# the libraries both builds bundle) becomes one fat file; a file only one build has (a library whose version differs
# between the two) is copied in, which is safe because each build's binaries name the files they load. Data files are
# the same in both. The slices keep their own signatures; the app is sealed again ad hoc, as the builds are.
set -euo pipefail
ARM="$1"; INTEL="$2"; OUT="$3"; VERSION="$4"
export PATH=/usr/bin:/bin:/usr/sbin:/sbin:/usr/local/bin
rm -rf "$OUT"; mkdir -p "$OUT"
APP="$OUT/Lighthouse.app"
ditto "$ARM" "$APP"

is_macho() { lipo -archs "$1" >/dev/null 2>&1; }

fat=0; copied=0
while IFS= read -r -d '' f; do
  rel="${f#"$INTEL"/}"
  if [ -L "$f" ]; then
    [ -e "$APP/$rel" ] || [ -L "$APP/$rel" ] || { mkdir -p "$(dirname "$APP/$rel")"; ditto "$f" "$APP/$rel"; copied=$((copied+1)); }
  elif [ -e "$APP/$rel" ] && [ ! -L "$APP/$rel" ]; then
    if is_macho "$f" && is_macho "$APP/$rel"; then
      lipo -create "$APP/$rel" "$f" -output "$APP/$rel.fat" 2>/dev/null && mv "$APP/$rel.fat" "$APP/$rel" && fat=$((fat+1)) \
        || { rm -f "$APP/$rel.fat"; echo "kept arm only: $rel"; }
    fi
  else
    mkdir -p "$(dirname "$APP/$rel")"; ditto "$f" "$APP/$rel"; copied=$((copied+1))
  fi
done < <(find "$INTEL" \( -type f -o -type l \) -not -path "*/_CodeSignature/*" -print0)
echo "fat files: $fat, files only in the Intel build: $copied"

# a slice keeps the signature it had (the arm64 linker signs what it writes), so only the bundle is sealed again
rm -rf "$APP/Contents/_CodeSignature"
codesign --deep --force -i "io.github.douggreenak.Lighthouse" -s - "$APP"
codesign --verify --deep --strict "$APP" && echo "signature ok"

DMG="$OUT/Lighthouse-$VERSION-macos.dmg"
# the disk image gets its window, background and icon places from dmgbuild, which writes them without a Finder session
HERE="$(cd "$(dirname "$0")" && pwd)"
python3 -m venv "$OUT/venv" && "$OUT/venv/bin/pip" -q install dmgbuild
tiffutil -cathidpicheck "$HERE/macos_install_background.png" "$HERE/macos_install_background@2x.png" -out "$OUT/background.tiff"
cat > "$OUT/dmg_settings.py" <<PY
application = "$APP"
format = "UDZO"
filesystem = "HFS+"
files = [application]
symlinks = {"Applications": "/Applications"}
background = "$OUT/background.tiff"
icon = "$HERE/Icons.icns"
icon_size = 104
text_size = 13
window_rect = ((200, 160), (660, 400))
default_view = "icon-view"
show_status_bar = False
show_tab_view = False
show_toolbar = False
show_pathbar = False
show_sidebar = False
arrange_by = None
icon_locations = {"Lighthouse.app": (180, 205), "Applications": (480, 205)}
PY
"$OUT/venv/bin/dmgbuild" -s "$OUT/dmg_settings.py" "Lighthouse $VERSION" "$DMG"
rm -rf "$OUT/venv" "$OUT/background.tiff" "$OUT/dmg_settings.py"
ls -l "$DMG"
