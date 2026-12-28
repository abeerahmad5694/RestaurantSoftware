#!/bin/sh
# Build the Alpha POS APK without Android Studio and without Gradle.
#
#   offline/build_apk.sh                  -> dist/AlphaPOS-<version>.apk
#
# Toolchain resolution:
#   1. $ALPHAPOS_TC      a folder holding: android.jar, aapt2, d8.jar,
#                        ecj.jar (or some ecj-*.jar), apksigner.jar
#   2. Android SDK       $ANDROID_HOME/{platforms/android-34/android.jar,
#                        build-tools/<ver>/aapt2, build-tools/<ver>/lib/d8.jar,
#                        build-tools/<ver>/lib/apksigner.jar} + javac
#   3. offline/tc        local, git-ignored toolchain cache
#
# Signing uses offline/keystore/alphapos.jks so that consecutive builds can be
# installed as updates over each other. Override with ALPHAPOS_KEYSTORE.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
PROJECT=$(cd "$HERE/.." && pwd)
MAIN="$PROJECT/app/src/main"
BUILD="$PROJECT/build/offline"
VERSION_NAME=$(grep -o 'VERSION_NAME = "[^"]*"' "$MAIN/java/com/alphapos/app/MainActivity.java" | head -1 | cut -d'"' -f2)
VERSION_CODE=$(grep -o 'VERSION_CODE = [0-9]*' "$MAIN/java/com/alphapos/app/MainActivity.java" | head -1 | awk '{print $3}')
PACKAGE=com.alphapos.app
MIN_SDK=24
TARGET_SDK=34
OUT_NAME=AlphaPOS-$VERSION_NAME

KEYSTORE=${ALPHAPOS_KEYSTORE:-$HERE/keystore/alphapos.jks}
KS_PASS=${ALPHAPOS_KS_PASS:-alphapos2026}
KS_ALIAS=${ALPHAPOS_KS_ALIAS:-alphapos}

say() { printf '\033[1;36m==>\033[0m %s\n' "$1"; }

# ── locate the toolchain ────────────────────────────────────────────────────
TC=${ALPHAPOS_TC:-}
if [ -z "$TC" ]; then
  if [ -n "${ANDROID_HOME:-}" ] && [ -d "$ANDROID_HOME/build-tools" ]; then
    BT=$(ls -1 "$ANDROID_HOME/build-tools" | sort -V | tail -1)
    TC=sdk
    AAPT2="$ANDROID_HOME/build-tools/$BT/aapt2"
    ANDROID_JAR="$ANDROID_HOME/platforms/android-$TARGET_SDK/android.jar"
    D8_JAR="$ANDROID_HOME/build-tools/$BT/lib/d8.jar"
    APKSIGNER_JAR="$ANDROID_HOME/build-tools/$BT/lib/apksigner.jar"
    ECJ_JAR=""
  else
    TC=$HERE/tc
    AAPT2="$TC/aapt2"
    ANDROID_JAR="$TC/android.jar"
    D8_JAR="$TC/d8.jar"
    APKSIGNER_JAR="$TC/apksigner.jar"
    ECJ_JAR=$(ls "$TC"/ecj*.jar 2>/dev/null | head -1 || true)
  fi
else
  AAPT2="$TC/aapt2"
  ANDROID_JAR="$TC/android.jar"
  D8_JAR="$TC/d8.jar"
  APKSIGNER_JAR="$TC/apksigner.jar"
  ECJ_JAR=$(ls "$TC"/ecj*.jar 2>/dev/null | head -1 || true)
fi

for f in "$AAPT2" "$ANDROID_JAR" "$D8_JAR" "$APKSIGNER_JAR"; do
  [ -f "$f" ] || { echo "missing toolchain file: $f" >&2; exit 1; }
done
JAVA=${JAVA:-java}
if [ -n "${JAVA_HOME:-}" ] && [ -x "$JAVA_HOME/bin/java" ]; then JAVA="$JAVA_HOME/bin/java"; fi

say "version $VERSION_NAME ($VERSION_CODE), package $PACKAGE"

# ── clean ───────────────────────────────────────────────────────────────────
rm -rf "$BUILD"
mkdir -p "$BUILD/res" "$BUILD/classes" "$BUILD/dex" "$BUILD/apk" "$BUILD/gen"

# ── resources ───────────────────────────────────────────────────────────────
say "aapt2 compile + link"
mkdir -p "$BUILD/manifest"
# aapt2 link needs a package attribute; Gradle 8 refuses one in the source
# manifest, so a build-only copy gets it injected here.
sed "s|<manifest |<manifest package=\"$PACKAGE\" |" "$MAIN/AndroidManifest.xml" > "$BUILD/manifest/AndroidManifest.xml"

"$AAPT2" compile --dir "$MAIN/res" -o "$BUILD/res/compiled.zip"
"$AAPT2" link \
  -o "$BUILD/apk/resources.apk" \
  -I "$ANDROID_JAR" \
  --manifest "$BUILD/manifest/AndroidManifest.xml" \
  --min-sdk-version "$MIN_SDK" \
  --target-sdk-version "$TARGET_SDK" \
  --version-code "$VERSION_CODE" \
  --version-name "$VERSION_NAME" \
  --java "$BUILD/gen" \
  --auto-add-overlay \
  "$BUILD/res/compiled.zip"

say "manifest package: $("$AAPT2" dump packagename "$BUILD/apk/resources.apk")"

# ── java -> dex ─────────────────────────────────────────────────────────────
say "compile java"
if [ -n "$ECJ_JAR" ]; then
  # NB: android.jar goes on the *classpath*, not the bootclasspath — the JDK
  # boot classes are still needed for java.lang.invoke (lambda desugaring is
  # done later by d8), and android.jar lacks them in some builds.
  "$JAVA" -jar "$ECJ_JAR" -nowarn -source 8 -target 8 -encoding UTF-8 \
    -classpath "$ANDROID_JAR" \
    -d "$BUILD/classes" $(find "$MAIN/java" "$BUILD/gen" -name '*.java')
else
  javac -source 8 -target 8 -encoding UTF-8 -nowarn \
    -classpath "$ANDROID_JAR" \
    -d "$BUILD/classes" $(find "$MAIN/java" "$BUILD/gen" -name '*.java')
fi

say "d8 (dex)"
CLASSES=$(find "$BUILD/classes" -name '*.class')
# shellcheck disable=SC2086
"$JAVA" -cp "$D8_JAR" com.android.tools.r8.D8 \
  --min-api "$MIN_SDK" --lib "$ANDROID_JAR" \
  --output "$BUILD/dex" $CLASSES
ls -lh "$BUILD/dex/classes.dex"

# ── package ─────────────────────────────────────────────────────────────────
say "package"
cp "$BUILD/apk/resources.apk" "$BUILD/apk/unsigned.apk"
(cd "$BUILD/dex" && zip -q -X -u "$BUILD/apk/unsigned.apk" classes.dex)

say "align"
python3 "$HERE/zipalign.py" -f 4 "$BUILD/apk/unsigned.apk" "$BUILD/apk/aligned.apk"

say "sign"
"$JAVA" -jar "$APKSIGNER_JAR" sign \
  --ks "$KEYSTORE" --ks-key-alias "$KS_ALIAS" --min-sdk-version "$MIN_SDK" \
  --ks-pass "pass:$KS_PASS" --key-pass "pass:$KS_PASS" \
  --out "$BUILD/apk/$OUT_NAME.apk" "$BUILD/apk/aligned.apk"
"$JAVA" -jar "$APKSIGNER_JAR" verify --verbose "$BUILD/apk/$OUT_NAME.apk" | head -8

mkdir -p "$PROJECT/../dist"
cp "$BUILD/apk/$OUT_NAME.apk" "$PROJECT/../dist/$OUT_NAME.apk"
say "built: mobile/dist/$OUT_NAME.apk ($(wc -c < "$PROJECT/../dist/$OUT_NAME.apk") bytes)"
