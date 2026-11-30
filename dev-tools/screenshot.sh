#!/bin/bash
# Launch the built darktable on a virtual display with a throwaway config
# and save a screenshot. usage: screenshot.sh out.png [theme] [extra darktable args...]
# The first-run welcome wizard is skipped with ui/show_welcome_screen=FALSE.
set -e
OUT=${1:?output png}; THEME=${2:-darktable-lighthouse}; shift 2 || true
W=$(mktemp -d); export DISPLAY=:99
Xvfb :99 -screen 0 1600x1000x24 >/dev/null 2>&1 & XV=$!
sleep 2
GDK_BACKEND=x11 /home/doug/Photo-Editor/build/bin/darktable --configdir "$W/cfg" --cachedir "$W/cache" \
  --conf ui_last/theme="$THEME" --conf ui/show_welcome_screen=FALSE --disable-opencl "$@" >"$W/dt.log" 2>&1 & DT=$!
sleep 35
sleep 1
for w in $(xdotool search --name darktable); do xdotool windowsize "$w" 1600 1000 windowmove "$w" 0 0 2>/dev/null; done
sleep 3; scrot -o "$OUT"
kill $DT $XV 2>/dev/null; rm -rf "$W"
