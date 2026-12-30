#!/usr/bin/env bash
# Builds a .deb that installs Lighthouse from the AppDir the AppImage build leaves behind.
#
# usage: tools/make-deb.sh APPDIR VERSION OUT_DIR
#
# The whole AppDir (the app and the libraries it needs) goes to /opt/lighthouse, so the package works on any
# Debian-based system without matching library versions. /usr/bin/lighthouse starts the native GTK 4 client
# when the system has libadwaita 1.6 or newer, and the classic editor otherwise.
set -euo pipefail

appdir=$(readlink -f "$1"); version=$2; out=$3
arch=$(dpkg --print-architecture)
triplet=$(uname -m)-linux-gnu
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT

[ -x "$appdir/usr/bin/lighthouse-engine" ] || { echo "no engine in $appdir" >&2; exit 1; }
[ -f "$appdir/usr/bin/lighthouse-gtk" ] || { echo "no native client in $appdir" >&2; exit 1; }

mkdir -p "$root/opt" "$root/usr/bin" "$root/usr/share/applications" "$root/DEBIAN"
cp -a "$appdir" "$root/opt/lighthouse"
rm -rf "$root/opt/lighthouse/usr/share/applications" "$root/opt/lighthouse/usr/share/metainfo"
[ -e "$root/opt/lighthouse/AppRun" ] || { echo "no AppRun" >&2; exit 1; }

# the engine runs with the libraries in the package; the client (Python and the system's GTK 4) must not
cat > "$root/opt/lighthouse/usr/bin/lighthouse-engine-run" <<'EOS'
#!/bin/sh
here=$(dirname "$(readlink -f "$0")")/..
export LD_LIBRARY_PATH="$here/lib:$here/lib/@TRIPLET@${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
exec "$here/bin/lighthouse-engine" "$@"
EOS
sed -i "s/@TRIPLET@/$triplet/" "$root/opt/lighthouse/usr/bin/lighthouse-engine-run"
chmod 755 "$root/opt/lighthouse/usr/bin/lighthouse-engine-run"

cat > "$root/usr/bin/lighthouse" <<'EOS'
#!/bin/sh
# the native client needs libadwaita 1.6 or newer from the system; without it the classic editor starts
root=/opt/lighthouse
# started from the menu, whatever is printed goes nowhere anyone looks: keep it, to tell why a start failed
log="${XDG_STATE_HOME:-$HOME/.local/state}/lighthouse/start.log"
if [ ! -t 2 ] && mkdir -p "${log%/*}" 2>/dev/null && touch "$log" 2>/dev/null; then
  [ "$(wc -c < "$log" 2>/dev/null || echo 0)" -lt 1000000 ] || mv -f "$log" "$log.1"
  exec >>"$log" 2>&1
  echo "$(date '+%F %T') starting: ${XDG_SESSION_TYPE:-unknown} session, ${XDG_CURRENT_DESKTOP:-unknown desktop}"
fi
if python3 -c 'import gi; gi.require_version("Gtk","4.0"); gi.require_version("Adw","1"); from gi.repository import Adw; import sys; sys.exit(0 if Adw.get_major_version()==1 and Adw.get_minor_version()>=6 else 1)' 2>/dev/null; then
  export LIGHTHOUSE_ENGINE="$root/usr/bin/lighthouse-engine-run"
  exec python3 "$root/usr/bin/lighthouse-gtk" "$@"
fi
echo "libadwaita 1.6 or newer was not found: starting the classic editor"
exec "$root/AppRun" darktable "$@"
EOS
chmod 755 "$root/usr/bin/lighthouse"
ln -s /opt/lighthouse/usr/bin/lighthouse-engine-run "$root/usr/bin/lighthouse-engine"
printf '#!/bin/sh\nexec /opt/lighthouse/AppRun darktable "$@"\n' > "$root/usr/bin/lighthouse-classic"
chmod 755 "$root/usr/bin/lighthouse-classic"

cat > "$root/usr/share/applications/io.github.douggreenak.Lighthouse.desktop" <<'EOS'
[Desktop Entry]
Name=Lighthouse
GenericName=Photo Library and Raw Editor
Comment=Organize and edit photos, raw files included
Type=Application
Categories=Graphics;Photography;
Keywords=graphics;photography;raw;lightroom;
Exec=lighthouse %F
MimeType=image/jpeg;image/png;image/tiff;
Terminal=false
StartupNotify=true
Icon=io.github.douggreenak.Lighthouse
StartupWMClass=io.github.douggreenak.Lighthouse
EOS

# the icons, under the name the desktop entry uses
(cd "$appdir/usr/share/icons" 2>/dev/null && find . -name 'io.github.douggreenak.Lighthouse.*' -print0) |
while IFS= read -r -d '' f; do
  mkdir -p "$root/usr/share/icons/$(dirname "$f")"
  cp "$appdir/usr/share/icons/$f" "$root/usr/share/icons/$f"
done
[ -d "$root/usr/share/icons" ] || { echo "no icons found" >&2; exit 1; }

size=$(du -sk "$root/opt" | cut -f1)
cat > "$root/DEBIAN/control" <<EOS
Package: lighthouse
Version: $version
Architecture: $arch
Maintainer: Lighthouse <douggreenak@users.noreply.github.com>
Installed-Size: $size
Section: graphics
Priority: optional
Homepage: https://github.com/douggreenak/Lighthouse
Depends: libc6 (>= 2.35), libgl1, libx11-6
Recommends: python3-gi, python3-gi-cairo, gir1.2-gtk-4.0, gir1.2-adw-1 (>= 1.6)
Description: Photo library and non-destructive raw editor
 Lighthouse organizes photos and edits raw files without changing the
 originals: ratings, flags, color labels, keywords, a develop module with
 local adjustments and subject selection, export, and import of Lightroom
 Classic catalogs and presets.
 .
 It starts the native GTK 4 interface when the system has libadwaita 1.6 or
 newer, and the classic editor otherwise ("lighthouse-classic" starts that
 one directly).
EOS
for s in postinst postrm; do
  cat > "$root/DEBIAN/$s" <<'EOS'
#!/bin/sh
set -e
command -v update-desktop-database >/dev/null && update-desktop-database -q /usr/share/applications || true
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor 2>/dev/null || true
exit 0
EOS
  chmod 755 "$root/DEBIAN/$s"
done

mkdir -p "$out"
dpkg-deb --root-owner-group -Zxz -b "$root" "$out/Lighthouse-$version-$arch.deb"
ls -l "$out/Lighthouse-$version-$arch.deb"
