#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
: "${ANDROID_JAR:?Set ANDROID_JAR to an Android API 36 android.jar}"
: "${ANDROID_BUILD_TOOLS:?Set ANDROID_BUILD_TOOLS to Android build tools 36}"
: "${METEO_PYTHON_ARTIFACTS:?Point to verified Chaquopy runtime artifacts and wheels (python-runtime-lock.json)}"
: "${METEO_SIGN_KEYSTORE:?Use the same private signing keystore for updates}"
: "${METEO_SIGN_PASSWORD_FILE:?Pass the password through a private file}"
out="${OUT_DIR:-$PWD/build}"; mkdir -p "$out"; out="$(realpath "$out")"
work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
tools="$ANDROID_BUILD_TOOLS"
python3 package-python.py "$METEO_PYTHON_ARTIFACTS" "$work/stage"
mkdir -p "$work/gen" "$work/classes" "$work/dex"
"$tools/aapt2" compile --dir src/main/res -o "$work/res.zip"
"$tools/aapt2" link -I "$ANDROID_JAR" --manifest src/main/AndroidManifest.xml --java "$work/gen" --min-sdk-version 26 --target-sdk-version 36 -A "$work/stage/assets" -0 imy -o "$work/unsigned.apk" "$work/res.zip"
printf "%s\n" src/main/java/sk/sivak/meteosk/StandaloneActivity.java > "$work/sources"
find "$work/gen" -name '*.java' -print >> "$work/sources"
if [[ -n "${ECJ_JAR:-}" ]]; then
  java -jar "$ECJ_JAR" -source 1.8 -target 1.8 -bootclasspath "$ANDROID_JAR:$tools/core-lambda-stubs.jar" -classpath "$work/stage/chaquopy_java.jar" -d "$work/classes" @"$work/sources"
else
  javac -source 8 -target 8 -bootclasspath "$ANDROID_JAR:$tools/core-lambda-stubs.jar" -classpath "$work/stage/chaquopy_java.jar" -d "$work/classes" @"$work/sources"
fi
(cd "$work/classes"; zip -q -r "$work/classes.jar" .)
"$tools/d8" --min-api 26 --lib "$ANDROID_JAR" --output "$work/dex" "$work/classes.jar" "$work/stage/chaquopy_java.jar"
(cd "$work/dex"; zip -q -j "$work/unsigned.apk" classes*.dex)
(cd "$work/stage"; zip -q -0 -r "$work/unsigned.apk" lib)
"$tools/zipalign" -f -P 16 4 "$work/unsigned.apk" "$work/aligned.apk"
"$tools/apksigner" sign --ks "$METEO_SIGN_KEYSTORE" --ks-key-alias meteo-sk --ks-pass "file:$METEO_SIGN_PASSWORD_FILE" --out "$out/Meteo-SK.apk" "$work/aligned.apk"
"$tools/apksigner" verify --verbose --print-certs "$out/Meteo-SK.apk"
"$tools/aapt2" dump badging "$out/Meteo-SK.apk" | sed -n '1,15p'
