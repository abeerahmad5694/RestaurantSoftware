# Alpha POS — Android shell

A thin, dependency-free WebView app that opens the restaurant software running
on the shop's PC. Build it **once**; every customer points it at their own
server address, and can change that address later without a rebuild.

- Package: `com.alphapos.app`
- Min Android: 7.0 (API 24) · Target: 34
- Libraries: none (framework `Activity`, framework `WebView`)

---

## Build

### With Android Studio (recommended)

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

Release signing:

```bash
keytool -genkeypair -v -keystore alphapos.jks -alias alphapos \
        -keyalg RSA -keysize 2048 -validity 10000
```

Add to `app/build.gradle`:

```gradle
android {
    signingConfigs {
        release {
            storeFile file("../alphapos.jks")
            storePassword "…"
            keyAlias "alphapos"
            keyPassword "…"
        }
    }
    buildTypes {
        release { signingConfig signingConfigs.release }
    }
}
```

`*.jks`, `*.keystore` and `*.apk` are git-ignored — keep the keystore somewhere
safe: every future update must be signed with the same key, or Android refuses
to install the update over the old app.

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

## Common problems

| Symptom | Cause |
|---|---|
| "Cannot reach the server" but the PC browser works | server bound to `127.0.0.1`, firewall blocks the port, or the phone is on another network |
| Login works, then everything 403s | `ALLOWED_HOSTS` / `CSRF_TRUSTED_ORIGINS` missing the LAN address |
| Print does nothing | the page must call `window.print()` — the injected patch then opens the Android print dialog; on the POS use the normal Print button |
| Wrong port | the address must include it (`http://192.168.1.5:8000/`), not just the IP |
