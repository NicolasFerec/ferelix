#!/usr/bin/env bash
# Run via dbus-run-session so KWin cannot take over a desktop session.
set -euo pipefail
: "${FERELIX_TEST_MEDIA:?generate the test file first}"
if [[ ${1:-} != isolated ]]; then
  exec dbus-run-session -- bash "$0" isolated
fi
unset DISPLAY WAYLAND_DISPLAY FERELIX_TEST_PQ
runtime=$(mktemp -d)
export XDG_RUNTIME_DIR="$runtime" XDG_CONFIG_HOME="$runtime" XDG_SESSION_TYPE=wayland
width=1440 height=900
if [[ ${FERELIX_TEST_4K:-0} == 1 ]]; then width=4096 height=2304; fi
kwin_wayland --virtual --width "$width" --height "$height" --socket probe &
pid=$!
cleanup() {
  kill "$pid" 2>/dev/null || true
  wait "$pid" || true
  rm -r -- "$runtime"
}
trap cleanup EXIT
export WAYLAND_DISPLAY=probe
for i in {1..100}; do
  if wayland-info >/dev/null 2>&1; then break; fi
  kill -0 "$pid"
  sleep .1
done
wayland-info >/dev/null
node capture.mjs --wayland-probe
FERELIX_TEST_PQ=1 node capture.mjs --wayland-probe
