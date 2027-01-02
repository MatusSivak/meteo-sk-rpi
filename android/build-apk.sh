#!/usr/bin/env bash
set -euo pipefail
# No Gradle or network at build time. SDK tools and a Java compiler are inputs.
cd "$(dirname "$0")"
: "${ANDROID_JAR:?Set ANDROID_JAR to an Android API 36 android.jar}"
: "${ANDROID_BUILD_TOOLS:?Set ANDROID_BUILD_TOOLS to the Android build-tools directory}"
: "${METEO_SIGN_KEYSTORE:?Use the same private signing keystore for updates}"
: "${METEO_SIGN_PASSWORD_FILE:?Pass the password through a private file}"
out="${OUT_DIR:-$PWD/build}"; mkdir -p "$out"; out="$(realpath "$out")"
work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
tools="$ANDROID_BUILD_TOOLS"
mkdir -p "$work/gen" "$work/classes" "$work/dex"
"$tools/aapt2" compile --dir src/main/res -o "$work/res.zip"
"$tools/aapt2" link -I "$ANDROID_JAR" --manifest src/main/AndroidManifest.xml --java "$work/gen" --min-sdk-version 26 --target-sdk-version 36 -o "$work/unsigned.apk" "$work/res.zip"
find src/main/java "$work/gen" -name '*.java' -print > "$work/sources"
if [[ -n "${ECJ_JAR:-}" ]]; then
  java -jar "$ECJ_JAR" -source 1.8 -target 1.8 -bootclasspath "$ANDROID_JAR:$tools/core-lambda-stubs.jar" -d "$work/classes" @"$work/sources"
else
  javac -source 8 -target 8 -bootclasspath "$ANDROID_JAR:$tools/core-lambda-stubs.jar" -d "$work/classes" @"$work/sources"
fi
(cd "$work/classes"; zip -q -r "$work/classes.jar" .)
"$tools/d8" --min-api 26 --lib "$ANDROID_JAR" --output "$work/dex" "$work/classes.jar"
(cd "$work/dex"; zip -q -j "$work/unsigned.apk" classes*.dex)
"$tools/zipalign" -f -P 16 4 "$work/unsigned.apk" "$work/aligned.apk"
"$tools/apksigner" sign --ks "$METEO_SIGN_KEYSTORE" --ks-key-alias meteo-sk --ks-pass "file:$METEO_SIGN_PASSWORD_FILE" --out "$out/Meteo-SK.apk" "$work/aligned.apk"
"$tools/apksigner" verify --verbose --print-certs "$out/Meteo-SK.apk"
"$tools/aapt2" dump badging "$out/Meteo-SK.apk" | sed -n '1,15p'
