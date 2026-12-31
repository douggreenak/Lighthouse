#!/usr/bin/env bash
# Runs the Linux client's tests against a built engine, each in turn on a display of its own.
#
# usage: tools/run-linux-tests.sh [test_*.py ...]     (no names: every test but the slider audit, about 45 minutes)
#
# ENGINE   the engine to test (default: ../build/bin/lighthouse-engine beside the checkout)
# WRAP     a command to run each test under, such as a memory-capped scope
# OUT      where results and logs go (default: a new folder under ~/.cache)
# MODELS   a folder of downloaded AI models; with an AI engine the tests that need one run instead of skipping
#
# Needs Xvfb, python3-gi, gir1.2-gtk-4.0 and gir1.2-adw-1. Tests work on copies of doc/sample-photos, in a throwaway
# home folder, so nobody's library, settings or photos are touched.
set -uo pipefail
repo=$(cd "$(dirname "$0")/.." && pwd)
engine=$(readlink -f "${ENGINE:-$repo/../build/bin/lighthouse-engine}")
[ -x "$engine" ] || { echo "no engine at $engine (set ENGINE=)" >&2; exit 1; }
mkdir -p "$HOME/.cache"
out=${OUT:-$(mktemp -d "$HOME/.cache/lighthouse-tests.XXXXXX")}
models=${MODELS:-}
mkdir -p "$out/home/.local/share/darktable" "$out/xrt" "$out/photos"
chmod 700 "$out/xrt"
rm -rf "$out/tmp"; mkdir -p "$out/tmp"
cp "$repo"/doc/sample-photos/*.jpg "$out/photos/"
if [ -n "$models" ] && [ ! -e "$out/home/.local/share/darktable/models" ]; then
  ln -s "$(readlink -f "$models")" "$out/home/.local/share/darktable/models"
fi

exec 8>"$out/display"
Xvfb -displayfd 8 -screen 0 1920x1080x24 >"$out/xvfb.log" 2>&1 &
xvfb=$!
exec 8>&-
trap 'kill $xvfb 2>/dev/null' EXIT
for _ in $(seq 100); do [ -s "$out/display" ] && break; sleep 0.1; done
[ -s "$out/display" ] || { echo "no display; see $out/xvfb.log" >&2; exit 1; }
display=:$(cat "$out/display")

cd "$repo/clients/linux"
tests=("$@")
[ $# -eq 0 ] && tests=($(ls test_*.py | grep -v slider_audit))
: > "$out/run.out"
failed=0
for t in "${tests[@]}"; do
  p=$out/photos
  case $t in
    test_depth_blur.py | test_hover_select.py) args=("$p/Coneflowers.jpg") ;;
    test_merge_engine.py | test_preview_accuracy.py | test_merge_project_engine.py)
      args=("$p/Glacier_aerial.jpg" "$p/Grand_Canyon_sunset.jpg") ;;
    *) args=("$p/Peak_aerial.jpg") ;;
  esac
  # a window size one test saved would shrink the next one's window
  rm -f "$out/home/.config/lighthouse/gtk-prefs.json"
  # env comes after WRAP, so a wrapper cannot move the temporary folder the tests check for leftovers
  result=$(${WRAP:-} env -u DBUS_SESSION_BUS_ADDRESS HOME="$out/home" XDG_CONFIG_HOME="$out/home/.config" \
      XDG_DATA_HOME="$out/home/.local/share" XDG_CACHE_HOME="$out/home/.cache" XDG_RUNTIME_DIR="$out/xrt" \
      XDG_CURRENT_DESKTOP=XFCE GDK_DEBUG=no-portals GTK_A11Y=none LIGHTHOUSE_NO_UPDATE_CHECK=1 DISPLAY="$display" \
      TMPDIR="$out/tmp" timeout 180 python3 "$t" "$engine" "${args[@]}" 2>&1)
  rc=$?
  echo "$t rc=$rc :: $(echo "$result" | grep -v -i 'vulkan\|libEGL\|portal\|Warning\|^$\|from gi' | tail -2 | tr '\n' ' ' | cut -c1-200)" >> "$out/run.out"
  [ $rc -ne 0 ] && { echo "$result" > "$out/fail-$t.log"; failed=$((failed + 1)); echo "FAILED $t"; }
done
echo "$((${#tests[@]} - failed)) of ${#tests[@]} passed; results in $out/run.out"
[ $failed -eq 0 ]
