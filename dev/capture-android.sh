#!/usr/bin/env bash
# Own a temporary AVD. Never select an existing device or run connectedAndroidTest.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="${ANDROID_HOME:?}/platform-tools:$ANDROID_HOME/emulator:$ANDROID_HOME/cmdline-tools/latest/bin:$PATH"
case "${1:-}" in
    phone) target=default; device=pixel_6; port=5582; skin=1080x2400
        test=MobileControlsTest#horizontalShelfDragLocksPageUntilFingerLifts
        count=5 ;;
    tv) target=android-tv; device=tv_1080p; port=5584; skin=1920x1080
        test=RemoteTest#passwordLoginMovesDownToConnect,app.ferelix.RemoteTest#focusBorderEndsAboveWhitePosterCaption,app.ferelix.RemoteTest#openAndClosePreferencesFromAvatar,app.ferelix.PlayerControlsTest#tracksAndQualityFollowRemoteSelection
        count=8 ;;
    *) echo "Usage: $0 phone|tv" >&2; exit 2 ;;
esac
out=".visual/$1"
mkdir -p "$out"
rm -f "$out"/{launch,launch-start,home,movie,series,search,settings,player,controls,controls-audio,controls-subtitles,controls-quality,login}.png "$out/results.txt"
export ANDROID_AVD_HOME
ANDROID_AVD_HOME=$(mktemp -d "$HOME/ferelix-avd.XXXXXXXX")
cleanup() {
    if [[ -n ${emulator_pid:-} ]]; then
        kill "$emulator_pid" 2>/dev/null || true
        wait "$emulator_pid" || true
    fi
    if [[ -n ${api_pid:-} ]]; then kill "$api_pid" 2>/dev/null || true; fi
    rm -rf "$ANDROID_AVD_HOME"
}
trap cleanup EXIT
trap 'echo "Android capture failed at line $LINENO" >&2' ERR
serial="emulator-$port"
if adb devices | grep -q "^$serial[[:space:]]"; then echo "$serial already in use"; exit 1; fi
name="ferelix-${1}-$$"
echo no | avdmanager create avd -n "$name" -k "system-images;android-36;$target;x86_64" -d "$device"
# A named SDK skin can add a camera cutout to the Pixel's system insets.
emulator -avd "$name" -port "$port" -skin "$skin" -feature -DeviceSkinOverlay \
    -no-window -no-snapshot -no-boot-anim -no-audio -gpu swiftshader -partition-size 2048 \
    -camera-back none -camera-front none >"$out/emulator.log" 2>&1 &
emulator_pid=$!
node clients/web/tests/visual/capture.mjs --api >"$ANDROID_AVD_HOME/port" &
api_pid=$!
function device_adb() { adb -s "$serial" "$@"; }
for i in {1..300}; do
    kill -0 "$emulator_pid" || { tail -40 "$out/emulator.log"; exit 1; }
    if [[ $(device_adb shell getprop sys.boot_completed 2>/dev/null | tr -d '\r') == 1 ]]; then break; fi
    sleep 1
done
[[ $(device_adb shell getprop sys.boot_completed | tr -d '\r') == 1 ]]
device_adb emu avd name | tr -d '\r' | grep -Fx "$name"
sleep 3
device_adb reverse tcp:19876 "tcp:$(cat "$ANDROID_AVD_HOME/port")"
device_adb shell settings put secure show_ime_with_hard_keyboard 0
device_adb shell wm dismiss-keyguard
apk=clients/android/app/build/outputs/apk
device_adb install "$apk/debug/app-debug.apk"
device_adb install "$apk/androidTest/debug/app-debug-androidTest.apk"
device_adb shell am instrument -w -e visual "$1" -e class "app.ferelix.LaunchTest,app.ferelix.VisualTest,app.ferelix.ServerSelectionTest,app.ferelix.$test,app.ferelix.PlayerControlsTest#endScreenSeparatesMetadataFromActionsAndRespectsAutoplay" \
    app.ferelix.test/androidx.test.runner.AndroidJUnitRunner | tee "$out/results.txt"
grep -Fq "OK ($count tests)" "$out/results.txt"
for screen in launch launch-start home movie series search settings player controls controls-audio controls-subtitles controls-quality login; do
    device_adb exec-out run-as app.ferelix cat "cache/$screen.png" > "$out/$screen.png"
done
