#!/usr/bin/env bash
set -euo pipefail

tool="$RUNNER_TEMP/bundletool.jar"
curl -fsSL --retry 3 https://github.com/google/bundletool/releases/download/1.18.3/bundletool-all-1.18.3.jar -o "$tool"
echo "a099cfa1543f55593bc2ed16a70a7c67fe54b1747bb7301f37fdfd6d91028e29  $tool" | sha256sum -c -
bundle=clients/android/app/build/outputs/bundle/release/app-release.aab
java -jar "$tool" validate --bundle="$bundle"
java -jar "$tool" dump manifest --bundle="$bundle" > "$RUNNER_TEMP/bundle-manifest.xml"
python3 - "$RUNNER_TEMP/bundle-manifest.xml" <<'PY'
import os
import sys
import xml.etree.ElementTree as ET

manifest = ET.parse(sys.argv[1]).getroot()
android = "{http://schemas.android.com/apk/res/android}"
expected = {"package": "app.ferelix", android + "versionCode": os.environ["VERSION_CODE"],
            android + "versionName": os.environ["VERSION"]}
for name, value in expected.items():
    if manifest.get(name) != value:
        raise SystemExit(f"Unexpected {name} in release bundle")
PY
