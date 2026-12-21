#!/usr/bin/env bash
# Fails unless the Linux packages carry the version they are named for: the app's own __version__ is what the in-app
# updater compares with the newest release, so a package that says another version offers its own update for ever.
#
# usage: tools/check-package-version.sh VERSION FILE.run|FILE.AppImage ...
set -euo pipefail
version=$1; shift
inner=usr/share/lighthouse/gtk/lighthouse_gtk/__init__.py
for f in "$@"; do
  case "$f" in
    *.run)
      head=$(sed -n "s/^HEAD='\s*\([0-9]*\)'.*/\1/p" "$f" | head -1)
      meta=$(sed -n "s/^META='\s*\([0-9]*\)'.*/\1/p" "$f" | head -1)
      found=$(tail -c +$((head + meta + 1)) "$f" | xz -dc | tar -xO "./$inner" | sed -n 's/^__version__ = "\(.*\)"/\1/p') ;;
    *.AppImage)
      img=$(readlink -f "$f"); tmp=$(mktemp -d); (cd "$tmp" && "$img" --appimage-extract "$inner" >/dev/null)
      found=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$tmp/squashfs-root/$inner"); rm -rf "$tmp" ;;
    *) echo "skipping $f"; continue ;;
  esac
  [ "$found" = "$version" ] || { echo "$f says $found, expected $version" >&2; exit 1; }
  echo "$f: $found ok"
done
