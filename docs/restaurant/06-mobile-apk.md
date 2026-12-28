# Mobile app (Android APK) — structure, wiring and build

The sidebar bottom carries a **mobile icon**. Tap it → the server answers with
the *current* address of this installation → a confirmation dialog shows what
will be downloaded and which URL the app will open → **Download APK** streams
`/mobile/app/download/`.

A ready-to-install build is committed with the source:

```
mobile/dist/AlphaPOS-1.0.2.apk          # 194 KB, v2+v3 signed, minSdk 24 / target 34
mysite/media/mobile/alphapos.apk        # the same file, where the server looks by default
```

---

## 1. The flow

```
┌──────────────────────────── PC running the software ────────────────────────────┐
│                                                                                 │
│  Sidebar bottom  [🎨][📱][🔑][🔄]  ──click──►  GET /mobile/app/info/            │
│                                                  │                              │
│                                                  ▼                              │
│                                   ┌──────────────────────────────┐              │
│                                   │ Download the Android app     │  ← confirm   │
│                                   │ Alpha POS v1.0.2 · 194.2 KB  │              │
│                                   │ Opens http://192.168.1.5:5000│              │
│                                   │ [Copy link] [Cancel] [APK]   │              │
│                                   └──────────────┬───────────────┘              │
│                                                  │ Download APK                 │
│                                                  ▼                              │
│                                   GET /mobile/app/download/  ──► Alpha-POS.apk  │
└─────────────────────────────────────────────────────────────────────────────────┘
                                                   │ install once on the phone
                                                   ▼
┌──────────────────────────── Android app (WebView shell) ────────────────────────┐
│  first launch → "Server address" screen → (Test) → Save & connect               │
│  remembers the address in SharedPreferences, then loads it as the whole app     │
└─────────────────────────────────────────────────────────────────────────────────┘
```

## 2. Where the APK file lives (three sources, first match wins)

| # | Source | Set it in | Use it when |
|---|---|---|---|
| 1 | **A path on this machine** | Settings → Mobile App → *APK path on this server* | **You copy the APK to the client PC** and just want to point at it, e.g. `C:\AlphaPOS\AlphaPOS-1.0.2.apk`. Absolute paths are used as-is; relative ones resolve inside `MEDIA_ROOT` (`mysite/media/`). |
| 2 | **Uploaded file** | Settings → Mobile App → *Upload an APK* | You have no shell access to the server; the file is stored under `media/mobile/`. |
| 3 | **Bundled default** | nothing to do | Fresh install: `media/mobile/alphapos.apk` ships with the repo and is served automatically. |

If a typed path does not exist, Settings shows a red "does not exist on this
server" warning and the server falls back to the next source, so the button
never breaks silently.

```
GET /mobile/app/info/      → {published, version, size_text, server_url,
                              download_url, apk_source: path|upload|default,
                              apk_path, apk_path_state: found|missing}
GET /mobile/app/download/  → the APK (application/vnd.android.package-archive)
GET /mobile/app/ping/      → {"app": "restaurant-pos"} — the app's "Test" button
```

All URLs are built from the incoming request, so they always point at the
machine the browser is talking to — that is the "dynamic URL".

## 3. Why the APK is not generated per request

An APK is signed code, not a document: it cannot be templated by Django. So the
app is built **once** and the *address* is the only thing that varies per
customer:

| Where | What it does |
|---|---|
| Settings → Mobile App → **Server URL** | Canonical address shown to users. Blank = "the address the browser is on". |
| Inside the app (`SharedPreferences`) | What the app actually opens — set on first launch, changeable any time. |

Changing the server address later, in order of preference:

1. **Gear button** in the app's bottom-right corner → *Change server address*.
2. **Deep link** `alphapos://connect?url=http://192.168.1.5:5000/`.
3. In the web UI: the sidebar mobile dialog → *Change server on this device*.
4. The app's offline screen has *Change server address* built in.

## 4. Publishing an update

1. Bump `VERSION_NAME` / `VERSION_CODE` in
   `mobile/android/app/src/main/java/com/alphapos/app/MainActivity.java`
   (code) and `versionCode` / `versionName` in `app/build.gradle`.
2. Rebuild (§6) — the new file lands in `mobile/dist/`.
3. Copy it over `mysite/media/mobile/alphapos.apk` (or point the path setting at it).
4. Settings → Mobile App → set *App Version* to the same value → Save.
5. Users reinstall over the old app: same signing key + higher `versionCode` =
   it upgrades in place (their saved server address survives).

The signing key lives in `mobile/android/offline/keystore/alphapos.jks`
(alias `alphapos`, password `alphapos2026`). Keep it: a build signed with a
different key cannot be installed as an update, only as a fresh app.

## 5. Network checklist

- Server must listen on all interfaces, not just localhost: `config.ini`
  → `[server] host = 0.0.0.0` (already the default), or
  `waitress-serve --listen=0.0.0.0:5000`.
- `ALLOWED_HOSTS` must accept the LAN IP (this project uses `['*']`).
- Windows Firewall: allow inbound TCP on the port (`5000`) for the private network.
- Phone and PC on the same Wi-Fi/LAN. Guest networks with client isolation block it.
- Plain `http://` is expected; the app allows cleartext traffic on purpose.

## 6. Building it

### Android Studio / Gradle

Open `mobile/android`, let Gradle sync, *Build → Build APK(s)*. Bump the
version fields first.

### Without any SDK — `offline/build_apk.sh`

This is how the committed APK was produced. It needs only `java`, `python3`,
`aapt2`, `d8.jar`, `ecj.jar`, `apksigner.jar` and an `android.jar`:

```bash
cd mobile/android
ALPHAPOS_TC=/path/to/toolchain ./offline/build_apk.sh
# -> mobile/dist/AlphaPOS-1.0.2.apk  (zipaligned, v1+v2+v3 signed, verified)
```

`ALPHAPOS_TC` points at a folder containing `android.jar`, `aapt2`, `d8.jar`,
`ecj*.jar`, `apksigner.jar`. With an installed SDK you can omit it and the
script finds everything under `$ANDROID_HOME`.

The script does exactly what Gradle would: `aapt2 compile/link` → `ecj` →
`d8` → `zipalign` → `apksigner`.

## 7. Branding (icon)

The launcher icon is generated from **your logo** (`mobile/android/branding/logo.png`):

```bash
python3 mobile/android/tools/make_icons.py mobile/android/branding/logo.png
```

It writes per-density legacy icons, round icons and the Android 8+ adaptive
icon. The logo's bounding-box diagonal is fitted inside the 70 dp visible area
of the 108 dp canvas, so circle/squircle masks never clip the mark — replace
`branding/logo.png` and re-run to rebrand, then rebuild.

## 8. Troubleshooting: "Installing…" stuck forever

Android's package installer hangs on a **broken APK**, and by far the most
common cause is a file that is not really an APK:

| Symptom | Cause |
|---|---|
| File is **20–30 KB**, install never finishes | The "APK" is a placeholder/HTML/renamed file, not a build. A WebView shell is **~190 KB**; Gradle builds are 1–3 MB. Delete it and use `mobile/dist/AlphaPOS-1.0.2.apk`. |
| `App not installed` / `Unmatched signature` | An older build signed with a different key is installed. Uninstall the old app once, then install this one. |
| `App not installed` after an update | The new APK has the same or lower `versionCode`. Bump it. |
| Nothing happens on tap | *Install unknown apps* is not allowed for the browser/file manager (Settings → Apps → Special access). |
| Opens but "Cannot reach the server" | Server bound to `127.0.0.1`, firewall, different Wi-Fi, or a wrong port in the address. |
| Login works, then everything 403s | `CSRF_TRUSTED_ORIGINS`/`ALLOWED_HOSTS` missing the LAN address. |
| Print does nothing | The page must call `window.print()` — the app patches it into the Android print dialog. |

To recover from the stuck screen: close it (the *Cancel* button), delete the
bad file from *Downloads*, then install the real APK.

## 9. What the app can do

| Feature | How |
|---|---|
| Full web app (login, POS, reports) | `WebView` with JavaScript, DOM storage, cookies |
| Print receipts | `window.print()` is patched → Android print dialog (`PrintManager`) |
| Image upload (menu items, logos) | `onShowFileChooser` file picker |
| File downloads | `DownloadManager` into *Downloads* |
| Keep the screen awake behind the counter | `FLAG_KEEP_SCREEN_ON` |
| Back button | walks web history, double-back to exit |
| Server unreachable | friendly screen with *Try again* / *Change server address* |

Not included: offline caching of the web app itself (a POS must not take orders
it cannot save), background push, camera barcode scanning (add `CAMERA` +
`onPermissionRequest` if needed).
