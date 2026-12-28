# Alpha POS — Android shell

A thin, dependency-free WebView app that opens the restaurant software running
on the shop's PC. Build it **once**; every customer points it at their own
server address, and can change that address later without a rebuild.

- Package: `com.alphapos.app`
- Min Android: 7.0 (API 24) · Target: 34
- Libraries: none (framework `Activity`, framework `WebView`)
- Version lives in `MainActivity.VERSION_NAME` / `VERSION_CODE` and in
  `app/build.gradle` — bump both together with Settings → Mobile App → *App Version*.

---

## Already built

`../dist/AlphaPOS-1.0.2.apk` (194 KB) is committed, and a copy sits in
`mysite/media/mobile/alphapos.apk` where the server serves it by default.
Install it, or rebuild with either method below.

## Build

### Without Android Studio (what produced the committed APK)

```bash
cd mobile/android
ALPHAPOS_TC=/path/to/toolchain ./offline/build_apk.sh
# -> ../dist/AlphaPOS-<version>.apk, zipaligned + signed (v1/v2/v3) + verified
```

The toolchain folder holds `android.jar`, `aapt2`, `d8.jar`, `ecj*.jar` and
`apksigner.jar`. With an SDK installed, omit `ALPHAPOS_TC` and the script uses
`$ANDROID_HOME`. `offline/zipalign.py` is a dependency-free zipalign.

### With Android Studio

1. *File → Open* → select this `mobile/android` folder.
2. Let Gradle sync (it downloads the Gradle 8.2 + Android Gradle Plugin 8.1.4 it
   needs; JDK 17 must be configured in *Settings → Build Tools → Gradle*).
3. *Build → Build Bundle(s)/APK(s) → Build APK(s)*.
4. The APK is at `app/build/outputs/apk/debug/app-debug.apk`.

### From the command line

```bash
cd mobile/android
echo "sdk.dir=/path/to/Android/Sdk" > local.properties   # once per machine
./gradlew assembleDebug        # app/build/outputs/apk/debug/app-debug.apk
./gradlew assembleRelease      # unsigned release build
```

Signing uses the committed key `offline/keystore/alphapos.jks`
(alias `alphapos`, password `alphapos2026`, RSA 2048, 30 years). It is committed
on purpose: every future build must be signed with the same key, otherwise
Android refuses to install it as an update over the installed app. Back it up,
and do not publish the repository if you care about the key.

For Android Studio builds add:

```gradle
android {
    signingConfigs {
        release {
            storeFile file("offline/keystore/alphapos.jks")
            storePassword "alphapos2026"
            keyAlias "alphapos"
            keyPassword "alphapos2026"
        }
    }
    buildTypes {
        release { signingConfig signingConfigs.release }
    }
}
```

### Icon / branding

The launcher icon comes from `branding/logo.png`:

```bash
python3 tools/make_icons.py branding/logo.png   # needs Pillow
```

It regenerates every density plus the adaptive icon, keeping the mark inside
the safe zone so launcher masks cannot clip it.

## Publish it to the web app

Settings → **Mobile App** → set *App Version* to the same `versionName` →
choose the `.apk` → **Save**. The sidebar button now downloads it from
`/mobile/app/download/`.

## How the server address works

| Moment | What happens |
|---|---|
| First launch | "Server address" dialog (prefilled `http://`). *Test* calls `<url>/mobile/app/ping/` and tells you whether it really is the restaurant server. |
| Normal launch | Loads the saved address. |
| Address changes | Faint ⚙ in the bottom-right corner → *Change server address*. Or `alphapos://connect?url=http://192.168.1.5:8000/`. Or the offline screen's *Change server address* button. |
| Inside the web UI | `window.AndroidPOS.changeServer()` (the sidebar mobile dialog shows it automatically) |

Addresses are normalised: `192.168.1.5:8000` → `http://192.168.1.5:8000/`.

## Files

| File | What it does |
|---|---|
| `app/src/main/java/com/alphapos/app/MainActivity.java` | WebView setup, server dialog, print bridge, file chooser, downloads, offline page, deep links |
| `app/src/main/res/layout/activity_main.xml` | WebView + the faint gear |
| `app/src/main/res/xml/network_security_config.xml` | allows `http://` on the LAN, trusts user CAs |
| `app/src/main/AndroidManifest.xml` | permissions, cleartext, `alphapos://connect` intent filter |
| `offline/build_apk.sh` | gradle-free build: aapt2 → ecj → d8 → zipalign → apksigner |
| `offline/zipalign.py` | 4-byte alignment + `resources.arsc` rule, with verification |
| `offline/keystore/alphapos.jks` | the app's signing key (see below) |
| `tools/make_icons.py` | regenerates all launcher icons from `branding/logo.png` |

## Common problems

| Symptom | Cause |
|---|---|
| "Cannot reach the server" but the PC browser works | server bound to `127.0.0.1`, firewall blocks the port, or the phone is on another network |
| Login works, then everything 403s | `ALLOWED_HOSTS` / `CSRF_TRUSTED_ORIGINS` missing the LAN address |
| Print does nothing | the page must call `window.print()` — the injected patch then opens the Android print dialog; on the POS use the normal Print button |
| Wrong port | the address must include it (`http://192.168.1.5:8000/`), not just the IP |
