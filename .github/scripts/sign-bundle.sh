#!/usr/bin/env bash
set -euo pipefail
umask 077
bundle="ferelix-android-${VERSION:?}.aab"
keystore=$(mktemp "$RUNNER_TEMP/upload.XXXXXXXX")
trap 'rm -f "$keystore"' EXIT
printf '%s' "${PLAY_UPLOAD_KEYSTORE_BASE64:?Missing Play upload key}" | base64 -d > "$keystore"
: "${PLAY_UPLOAD_PASSWORD:?Missing Play upload password}"
jarsigner -keystore "$keystore" -storepass:env PLAY_UPLOAD_PASSWORD -keypass:env PLAY_UPLOAD_PASSWORD \
  -signedjar "$bundle" clients/android/app/build/outputs/bundle/release/app-release.aab upload
jarsigner -verify -strict -keystore "$keystore" -storepass:env PLAY_UPLOAD_PASSWORD "$bundle" upload
sha256sum "$bundle" > "$bundle.sha256"
