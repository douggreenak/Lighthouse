#!/usr/bin/env bash
# Builds the Linux installer: one self-extracting file that opens a Lighthouse-styled setup window (or installs from the
# terminal) and puts the app in the user's home, with an entry in the applications menu.
#
# usage: tools/make-installer.sh APPDIR VERSION OUT_DIR
#
# APPDIR is the folder the AppImage is made from. The file is: a shell stub, a small .tar.gz (the setup program, the
# version and the icon) and the app as a .tar.xz. The stub unpacks only the small part; the setup program unpacks the
# big one straight into place, so a small /tmp is no problem.
set -euo pipefail

appdir=$(readlink -f "$1"); version=$2; out=$3
here=$(cd "$(dirname "$0")/.." && pwd)
arch=$(uname -m)
triplet=$arch-linux-gnu
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

[ -x "$appdir/usr/bin/lighthouse-engine" ] || { echo "no engine in $appdir" >&2; exit 1; }
[ -f "$appdir/usr/bin/lighthouse-gtk" ] || { echo "no native client in $appdir" >&2; exit 1; }
[ -e "$appdir/AppRun" ] || { echo "no AppRun" >&2; exit 1; }

app="$work/app"
cp -a "$appdir" "$app"
rm -rf "$app/usr/share/applications" "$app/usr/share/metainfo"

# the engine runs with the libraries that come with the app; the client (Python and the system's GTK 4) must not
cat > "$app/usr/bin/lighthouse-engine-run" <<'EOS'
#!/bin/sh
here=$(dirname "$(readlink -f "$0")")/..
export LD_LIBRARY_PATH="$here/lib:$here/lib/@TRIPLET@${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
exec "$here/bin/lighthouse-engine" "$@"
EOS
sed -i "s/@TRIPLET@/$triplet/" "$app/usr/bin/lighthouse-engine-run"

# the command the menu entry and ~/.local/bin/lighthouse run. LIGHTHOUSE_INSTALLED tells the app it was put here by the
# installer, so its in-app update runs the newer installer over this copy
cat > "$app/usr/bin/lighthouse" <<'EOS'
#!/bin/sh
root=$(cd "$(dirname "$(readlink -f "$0")")/../.." && pwd)
export LIGHTHOUSE_INSTALLED=$(dirname "$root")
# started from the menu, whatever is printed goes nowhere anyone looks: keep it, to tell why a start failed
log="${XDG_STATE_HOME:-$HOME/.local/state}/lighthouse/start.log"
if [ ! -t 2 ] && mkdir -p "${log%/*}" 2>/dev/null && touch "$log" 2>/dev/null; then
  [ "$(wc -c < "$log" 2>/dev/null || echo 0)" -lt 1000000 ] || mv -f "$log" "$log.1"
  exec >>"$log" 2>&1
  echo "$(date '+%F %T') starting: ${XDG_SESSION_TYPE:-unknown} session, ${XDG_CURRENT_DESKTOP:-unknown desktop}"
fi
# the native client needs libadwaita 1.6 or newer from the system; without it the classic editor starts
if python3 -c 'import gi; gi.require_version("Gtk","4.0"); gi.require_version("Adw","1"); from gi.repository import Adw; import sys; sys.exit(0 if Adw.get_major_version()==1 and Adw.get_minor_version()>=6 else 1)' 2>/dev/null; then
  export LIGHTHOUSE_ENGINE="$root/usr/bin/lighthouse-engine-run"
  exec python3 "$root/usr/bin/lighthouse-gtk" "$@"
fi
echo "libadwaita 1.6 or newer was not found: starting the classic editor"
exec "$root/AppRun" darktable "$@"
EOS
printf '#!/bin/sh\nroot=$(cd "$(dirname "$(readlink -f "$0")")/../.." && pwd)\nexec "$root/AppRun" darktable "$@"\n' > "$app/usr/bin/lighthouse-classic"
chmod 755 "$app/usr/bin/lighthouse" "$app/usr/bin/lighthouse-engine-run" "$app/usr/bin/lighthouse-classic"

icon=$(find "$app/usr/share/icons" -name 'io.github.douggreenak.Lighthouse.png' -path '*256x256*' | head -1)
[ -n "$icon" ] || { echo "no 256 px icon found" >&2; exit 1; }

# the small part
meta="$work/meta"; mkdir -p "$meta"
cp "$here/packaging/linux-installer/install.py" "$meta/install.py"
cp "$icon" "$meta/icon.png"
echo "$version" > "$meta/VERSION"
tar -C "$meta" -czf "$work/meta.tar.gz" .
# the big part
tar -C "$app" -cf - . | xz -T0 -6 > "$work/app.tar.xz"

# the stub; HEAD (its own length) and META (the small part's length) are 12 characters wide before and after, so filling them in changes nothing
cat > "$work/stub.sh" <<'EOS'
#!/bin/sh
# Lighthouse installer. Run it to install; --help lists the options.
HEAD='@@@@@@@@@@@@'
META='@@@@@@@@@@@@'
SELF=$0
case "$SELF" in /*) ;; *) SELF=$(pwd)/$SELF ;; esac
command -v python3 >/dev/null 2>&1 || { echo "Lighthouse needs Python 3. Install python3 and run this again." >&2; exit 1; }
tmp=$(mktemp -d "${TMPDIR:-/tmp}/lighthouse-setup.XXXXXX") || exit 1
trap 'rm -rf "$tmp"' EXIT INT TERM
tail -c +$((HEAD + 1)) "$SELF" | head -c $((META)) | tar -xzf - -C "$tmp" || { echo "This installer is damaged. Download it again." >&2; exit 1; }
python3 "$tmp/install.py" --self "$SELF" --offset $((HEAD + META)) --meta "$tmp" "$@"
exit $?
EOS
size=$(wc -c < "$work/stub.sh")
pad() { printf '%12d' "$1"; }
sed -i "0,/@@@@@@@@@@@@/s//$(pad "$size")/; 0,/@@@@@@@@@@@@/s//$(pad "$(wc -c < "$work/meta.tar.gz")")/" "$work/stub.sh"
[ "$(wc -c < "$work/stub.sh")" = "$size" ] || { echo "stub length changed" >&2; exit 1; }

mkdir -p "$out"
installer="$out/Lighthouse-$version-linux-$arch.run"
cat "$work/stub.sh" "$work/meta.tar.gz" "$work/app.tar.xz" > "$installer"
chmod 755 "$installer"
ls -l "$installer"
