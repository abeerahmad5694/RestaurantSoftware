# Mobile app (Android APK) — structure, wiring and build

The sidebar bottom now carries a **mobile icon**. Tap it → the server answers with
the *current* address of this installation → a confirmation dialog shows what
will be downloaded and which URL the app will open → **Download APK** streams
`/mobile/app/download/`.

Nothing about the app is hardcoded to one machine, so an installation whose IP
changes does not need a new APK.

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
│                                   │ Alpha POS v1.2.0 · 2.4 MB    │              │
│                                   │ Opens http://192.168.1.5:8000│              │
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

## 2. Why the APK is not generated per request

An APK is signed code, not a document: it cannot be templated by Django. So the
app is built **once** and the *address* is the only thing that varies per
customer. That address lives in two places:

| Where | What it does |
|---|---|
| **Settings → Mobile App → Server URL** | The canonical address shown to users and used by the confirmation dialog. Blank = "use whatever address the browser is on", which is always correct for a single-PC install. |
| **Inside the app** (`SharedPreferences`) | What the app actually opens. Set once on first launch, changeable any time. |

Changing the server address later, in order of preference:

1. **Gear button** in the app's bottom-right corner → *Change server address*.
2. **Deep link**: `alphapos://connect?url=http://192.168.1.5:8000/` — can be sent
   to the device (WhatsApp, adb, a QR code, a shortcut) and the installed app
   re-points itself immediately.
3. Inside the web UI, when running in the app: the sidebar mobile dialog shows
   **Change server on this device** (the app exposes `window.AndroidPOS`).
4. The offline screen ("Cannot reach the server") has **Change server address**
   built in, so a wrong IP never bricks the app.

## 3. Web-app pieces (already in this repo)

| Path | Purpose |
|---|---|
| `apps/configuration/selectors.py` → `DEFAULT_CONFIG_DATA['mobile']` | Defaults: `enabled`, `show_button`, `app_name`, `version`, `server_url`, `apk_file`, `apk_size`, `apk_updated_at`. |
| `apps/configuration/views/mobile_app.py` | `app_info`, `app_download`, `app_ping`, address detection, APK path/size helpers. |
| `apps/configuration/urls_mobile.py` (mounted at `/mobile/`) | `app/info/`, `app/download/`, `app/ping/`. |
| `apps/configuration/views/company_config.py` | Saves the `mobile` block per company/branch, stores uploads under `MEDIA_ROOT/mobile/`. |
| `templates/configuration/company_config.html` → **Mobile App** tab | Enable/disable, app name, version, server URL + copy chips, upload/replace/remove APK. |
| `templates/main.html` + `static/js/mobile_app.js` | The sidebar button, the confirmation dialog, the download. |

### Endpoints

| Endpoint | Auth | Returns |
|---|---|---|
| `GET /mobile/app/info/` | public | `published`, `app_name`, `version`, `size_text`, `server_url`, `download_url` |
| `GET /mobile/app/download/` | public | the APK (`application/vnd.android.package-archive`) |
| `GET /mobile/app/ping/` | public | `{"app": "restaurant-pos", ...}` — used by the app's *Test* button |

All URLs are built from the incoming request (`request.build_absolute_uri`), so
they follow the host the client used — that is the "dynamic URL".

## 4. Publishing an APK

1. Build the app (§6) — there is nothing to change in the source per customer.
2. **Settings → Mobile App**: set *App Name*, *App Version* (must match the
   build), optionally paste the *Server URL*, choose the `.apk` file, **Save**.
3. Check the **Download** link in the same card. It always points at this server.
4. Users see the mobile icon at the bottom of the sidebar; if you untick
   *Show download button in the sidebar*, the icon disappears but the URL still
   works for anyone you send it to.

The file itself lands in `MEDIA_ROOT/mobile/` (git-ignored — build output is
never committed).

## 5. Network checklist

- Server must listen on all interfaces, not just localhost. In `config.ini`:
  `host = 0.0.0.0` (or `waitress-serve --listen=0.0.0.0:8000`).
- `ALLOWED_HOSTS` must accept the LAN IP. The simplest for on-premise installs
  is `ALLOWED_HOSTS = ['*']`; otherwise add `192.168.1.5`.
- Windows Firewall: allow inbound TCP on the port (`8000`) for the private
  network.
- Phone and PC must be on the same Wi-Fi/LAN. Guest networks with client
  isolation will block it.
- Plain `http://` is expected; the app allows cleartext traffic on purpose
  (`usesCleartextTraffic` + `network_security_config.xml`).
- If the site is served over HTTPS with a self-signed certificate, the app
  trusts user-installed CAs (install the CA on the device), or keep it simple
  and use http on the LAN.

## 6. Building the APK

The project is in [`mobile/android/`](../../mobile/android/README.md) — plain
framework `Activity` + `WebView`, no AndroidX, no third-party libraries.

- **Android Studio** (easiest): *Open* `mobile/android` → let Gradle sync →
  *Build → Build Bundle(s)/APK(s) → Build APK(s)*.
- **CLI**: `cd mobile/android && ./gradlew assembleDebug` (needs JDK 17 +
  Android SDK; `local.properties` with `sdk.dir=...`).
  Release: `./gradlew assembleRelease`, signed with your keystore.

Bump `versionCode`/`versionName` in `app/build.gradle` and the *App Version* in
Settings together, so users can tell which build they have.

## 7. What the app can do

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
it cannot save), background push, camera barcode scanning (add `CAMERA`
permission + `onPermissionRequest` handling if you need it).
