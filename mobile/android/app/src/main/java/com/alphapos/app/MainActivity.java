package com.alphapos.app;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.AlertDialog;
import android.app.DownloadManager;
import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.print.PrintAttributes;
import android.print.PrintManager;
import android.text.InputType;
import android.text.TextUtils;
import android.view.View;
import android.view.WindowManager;
import android.webkit.CookieManager;
import android.webkit.JavascriptInterface;
import android.webkit.PermissionRequest;
import android.webkit.URLUtil;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

/**
 * The Android shell around the restaurant software.
 *
 * The whole application (login, POS, reports) is the Django site running on the
 * shop's own PC; this Activity is a WebView pointed at that address. The
 * address is not baked into the APK — it lives in SharedPreferences so a new
 * server IP only means "tap the gear and type the new address", never a new
 * build.
 *
 * Supported extras:
 *   • first launch asks for the server address (Settings → Mobile App shows it)
 *   • alphapos://connect?url=http://192.168.1.5:8000/ re-points an installed app
 *   • window.print() from the web page opens the Android print dialog
 *   • <input type="file"> works (image upload for menu items)
 *   • back button walks the web history, then double-back exits
 */
public class MainActivity extends Activity {

    /** Shown in the app and in the sidebar download dialog — keep in sync with Settings. */
    public static final String VERSION_NAME = "1.0.2";
    public static final int VERSION_CODE = 3;

    private static final String PREFS = "alphapos_prefs";
    private static final String KEY_SERVER = "server_url";
    private static final String UA_SUFFIX = " AlphaPOSApp/" + VERSION_NAME;
    private static final int REQ_FILE = 4101;

    /** Makes the page's own print button reach the Android print service. */
    private static final String PRINT_PATCH_JS =
            "(function(){" +
            "if(window.__apkPatched){return;}window.__apkPatched=true;" +
            "window.AndroidPOS={isApp:true,version:'" + VERSION_NAME + "'," +
            "print:function(){try{if(window.AndroidBridge){AndroidBridge.printPage();}}catch(e){}}," +
            "changeServer:function(){try{if(window.AndroidBridge){AndroidBridge.changeServer();}}catch(e){}}};" +
            "var orig=window.print;" +
            "window.print=function(){try{if(window.AndroidBridge){AndroidBridge.printPage();return;}}catch(e){}" +
            "if(orig){orig.call(window);}};})();";

    private WebView web;
    private ValueCallback<Uri[]> filePathCallback;
    private String serverUrl = "";
    private long lastBackPress = 0L;

    // ───────────────────────────────────────────────────────────── lifecycle

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        setContentView(R.layout.activity_main);

        web = findViewById(R.id.web);
        configureWebView();

        findViewById(R.id.btnSettings).setOnClickListener(v -> showServerDialog(false));

        serverUrl = loadServerUrl();

        String fromLink = serverFromIntent(getIntent());
        if (fromLink != null) {
            serverUrl = fromLink;
            saveServerUrl(serverUrl);
        }

        if (savedInstanceState != null) {
            web.restoreState(savedInstanceState);
        } else if (serverUrl.isEmpty()) {
            showServerDialog(true);
        } else {
            web.loadUrl(serverUrl);
        }
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        String fromLink = serverFromIntent(intent);
        if (fromLink != null) {
            serverUrl = fromLink;
            saveServerUrl(serverUrl);
            toastLong("Server changed to " + serverUrl);
            web.loadUrl(serverUrl);
        }
    }

    @Override
    protected void onSaveInstanceState(Bundle outState) {
        super.onSaveInstanceState(outState);
        if (web != null) {
            web.saveState(outState);
        }
    }

    @Override
    protected void onPause() {
        if (web != null) {
            web.onPause();
            CookieManager.getInstance().flush();
        }
        super.onPause();
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (web != null) {
            web.onResume();
        }
    }

    @Override
    protected void onDestroy() {
        if (web != null) {
            web.destroy();
            web = null;
        }
        super.onDestroy();
    }

    @Override
    public void onBackPressed() {
        if (web != null && web.canGoBack()) {
            web.goBack();
            return;
        }
        long now = System.currentTimeMillis();
        if (now - lastBackPress < 2000L) {
            super.onBackPressed();
            return;
        }
        lastBackPress = now;
        toastLong("Press back again to exit");
    }

    // ─────────────────────────────────────────────────────────────── webview

    @SuppressLint("SetJavaScriptEnabled")
    private void configureWebView() {
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setDatabaseEnabled(true);
        settings.setLoadWithOverviewMode(true);
        settings.setUseWideViewPort(true);
        settings.setSupportZoom(false);
        settings.setBuiltInZoomControls(false);
        settings.setDisplayZoomControls(false);
        settings.setMediaPlaybackRequiresUserGesture(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);
        settings.setCacheMode(WebSettings.LOAD_DEFAULT);
        settings.setUserAgentString(settings.getUserAgentString() + UA_SUFFIX);
        settings.setAllowFileAccess(true);

        CookieManager cookies = CookieManager.getInstance();
        cookies.setAcceptCookie(true);
        cookies.setAcceptThirdPartyCookies(web, true);

        web.setOverScrollMode(View.OVER_SCROLL_NEVER);
        web.setBackgroundColor(Color.WHITE);
        web.addJavascriptInterface(new Bridge(), "AndroidBridge");
        web.setWebViewClient(new Client());
        web.setWebChromeClient(new Chrome());
        web.setDownloadListener((url, userAgent, contentDisposition, mimeType, contentLength) -> {
            try {
                String fileName = URLUtil.guessFileName(url, contentDisposition, mimeType);
                String cookie = CookieManager.getInstance().getCookie(url);
                DownloadManager.Request request = new DownloadManager.Request(Uri.parse(url));
                if (cookie != null) {
                    request.addRequestHeader("Cookie", cookie);
                }
                if (userAgent != null) {
                    request.addRequestHeader("User-Agent", userAgent);
                }
                if (mimeType != null) {
                    request.setMimeType(mimeType);
                }
                request.setNotificationVisibility(
                        DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
                request.setDestinationInExternalPublicDir(
                        Environment.DIRECTORY_DOWNLOADS, fileName);
                DownloadManager manager =
                        (DownloadManager) getSystemService(Context.DOWNLOAD_SERVICE);
                if (manager == null) {
                    openExternally(Uri.parse(url));
                    return;
                }
                manager.enqueue(request);
                toastLong("Downloading " + fileName);
            } catch (Exception e) {
                openExternally(Uri.parse(url));
            }
        });
    }

    private class Client extends WebViewClient {
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            return handleUri(request.getUrl());
        }

        @SuppressWarnings("deprecation")
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, String url) {
            return handleUri(Uri.parse(url));
        }

        @Override
        public void onPageFinished(WebView view, String url) {
            view.evaluateJavascript(PRINT_PATCH_JS, null);
        }

        @Override
        public void onReceivedError(WebView view, WebResourceRequest request,
                                    WebResourceError error) {
            if (request.isForMainFrame()) {
                showOfflinePage(view);
            }
        }
    }

    private class Chrome extends WebChromeClient {
        @Override
        public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback,
                                         FileChooserParams params) {
            if (filePathCallback != null) {
                filePathCallback.onReceiveValue(null);
            }
            filePathCallback = callback;

            Intent intent = new Intent(Intent.ACTION_GET_CONTENT);
            intent.addCategory(Intent.CATEGORY_OPENABLE);
            intent.setType("*/*");
            if (params != null && params.getAcceptTypes() != null) {
                java.util.ArrayList<String> mimes = new java.util.ArrayList<>();
                for (String type : params.getAcceptTypes()) {
                    if (type != null && !type.trim().isEmpty()) {
                        mimes.add(type);
                    }
                }
                if (!mimes.isEmpty()) {
                    intent.putExtra(Intent.EXTRA_MIME_TYPES, mimes.toArray(new String[0]));
                }
            }
            try {
                startActivityForResult(Intent.createChooser(intent, "Select file"), REQ_FILE);
            } catch (ActivityNotFoundException e) {
                filePathCallback = null;
                return false;
            }
            return true;
        }

        @Override
        public void onPermissionRequest(final PermissionRequest request) {
            runOnUiThread(() -> request.grant(request.getResources()));
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        if (requestCode == REQ_FILE) {
            if (filePathCallback != null) {
                Uri[] results = null;
                if (resultCode == RESULT_OK && data != null) {
                    if (data.getClipData() != null) {
                        int count = data.getClipData().getItemCount();
                        results = new Uri[count];
                        for (int i = 0; i < count; i++) {
                            results[i] = data.getClipData().getItemAt(i).getUri();
                        }
                    } else if (data.getData() != null) {
                        results = new Uri[]{data.getData()};
                    }
                }
                filePathCallback.onReceiveValue(results);
                filePathCallback = null;
            }
            return;
        }
        super.onActivityResult(requestCode, resultCode, data);
    }

    // ──────────────────────────────────────────────────────────────── urls

    private boolean handleUri(Uri uri) {
        String scheme = uri.getScheme() == null ? "" : uri.getScheme().toLowerCase();

        if (scheme.equals("http") || scheme.equals("https")) {
            String targetHost = hostOf(serverUrl);
            String uriHost = uri.getHost() == null ? "" : uri.getHost();
            // Same machine as the configured server → keep it in the app.
            if (targetHost.isEmpty() || uriHost.equalsIgnoreCase(targetHost)) {
                return false;
            }
            openExternally(uri);
            return true;
        }

        if (scheme.equals("alphapos")) {
            String url = uri.getQueryParameter("url");
            if (url != null) {
                String normalized = normalize(url);
                if (!normalized.isEmpty()) {
                    serverUrl = normalized;
                    saveServerUrl(serverUrl);
                    toastLong("Server changed to " + serverUrl);
                    web.loadUrl(serverUrl);
                }
            }
            return true;
        }

        openExternally(uri);
        return true;
    }

    private static String hostOf(String url) {
        if (url == null || url.isEmpty()) {
            return "";
        }
        String host = Uri.parse(url).getHost();
        return host == null ? "" : host;
    }

    private void openExternally(Uri uri) {
        try {
            Intent intent = new Intent(Intent.ACTION_VIEW, uri);
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(intent);
        } catch (ActivityNotFoundException ignored) {
            toastLong("No app can open this link");
        }
    }

    private void showOfflinePage(WebView view) {
        String safeUrl = TextUtils.htmlEncode(serverUrl);
        String html = "<!doctype html><html><head><meta charset='utf-8'>"
                + "<meta name='viewport' content='width=device-width,initial-scale=1'>"
                + "<style>"
                + "html,body{height:100%;margin:0}"
                + "body{font-family:system-ui,-apple-system,'Segoe UI',sans-serif;background:#0f172a;color:#e2e8f0;"
                + "display:flex;align-items:center;justify-content:center;text-align:center;padding:24px}"
                + "h1{font-size:18px;margin:0 0 10px}"
                + "p{font-size:13px;color:#94a3b8;line-height:1.65;margin:0 0 20px}"
                + "code{background:#1e293b;padding:2px 6px;border-radius:5px;font-size:12px;word-break:break-all}"
                + "button{display:block;width:100%;margin:9px 0;padding:14px;border-radius:11px;border:0;"
                + "font-size:14px;font-weight:600}"
                + ".primary{background:#2563eb;color:#fff}.ghost{background:#1e293b;color:#e2e8f0}"
                + "</style></head><body><div style='max-width:360px'>"
                + "<h1>Cannot reach the server</h1>"
                + "<p>Check that the PC running the software is switched on and that this device is on the same Wi-Fi."
                + "<br><br>Address: <code>" + safeUrl + "</code></p>"
                + "<button class='primary' onclick=\"AndroidBridge.reload()\">Try again</button>"
                + "<button class='ghost' onclick=\"AndroidBridge.changeServer()\">Change server address</button>"
                + "</div></body></html>";
        view.loadDataWithBaseURL(null, html, "text/html", "UTF-8", null);
    }

    // ──────────────────────────────────────────────────────────────── print

    private void printPage() {
        runOnUiThread(() -> {
            try {
                PrintManager manager = (PrintManager) getSystemService(Context.PRINT_SERVICE);
                if (manager == null) {
                    toastLong("Printing is not available on this device");
                    return;
                }
                String job = getString(R.string.app_name) + " print";
                PrintAttributes attributes = new PrintAttributes.Builder()
                        .setMediaSize(PrintAttributes.MediaSize.ISO_A5)
                        .setMinMargins(PrintAttributes.Margins.NO_MARGINS)
                        .build();
                manager.print(job, web.createPrintDocumentAdapter(job), attributes);
            } catch (Exception e) {
                toastLong("Could not open the print dialog");
            }
        });
    }

    // ─────────────────────────────────────────────────────── server address

    private void showServerDialog(final boolean required) {
        float density = getResources().getDisplayMetrics().density;
        int pad = (int) (20 * density);

        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(pad, pad / 2, pad, 0);

        final EditText input = new EditText(this);
        input.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        input.setHint("http://192.168.1.5:8000");
        input.setText(serverUrl.isEmpty() ? "http://" : serverUrl);
        input.setSelection(input.getText().length());
        box.addView(input);

        TextView help = new TextView(this);
        help.setText("Type the address shown in Settings \u2192 Mobile App on the PC.\n"
                + "Example: http://192.168.1.5:8000");
        help.setTextSize(12);
        help.setTextColor(Color.parseColor("#64748b"));
        help.setPadding(0, pad / 2, 0, 0);
        box.addView(help);

        AlertDialog.Builder builder = new AlertDialog.Builder(this)
                .setTitle("Server address")
                .setView(box)
                .setCancelable(!required)
                .setPositiveButton("Save & connect", null)
                .setNeutralButton("Test", null);
        if (!required) {
            builder.setNegativeButton("Cancel", null);
        }

        final AlertDialog dialog = builder.create();
        dialog.show();

        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            String url = normalize(input.getText().toString());
            if (url.isEmpty()) {
                toastLong("Enter a server address first");
                return;
            }
            serverUrl = url;
            saveServerUrl(serverUrl);
            dialog.dismiss();
            web.loadUrl(serverUrl);
        });

        dialog.getButton(AlertDialog.BUTTON_NEUTRAL).setOnClickListener(v -> {
            String url = normalize(input.getText().toString());
            if (url.isEmpty()) {
                toastLong("Enter a server address first");
                return;
            }
            testConnection(url);
        });
    }

    private void testConnection(final String url) {
        toastLong("Testing " + url + " \u2026");
        new Thread(() -> {
            String result;
            HttpURLConnection connection = null;
            try {
                connection = (HttpURLConnection) new URL(url + "mobile/app/ping/").openConnection();
                connection.setConnectTimeout(5000);
                connection.setReadTimeout(5000);
                connection.setRequestMethod("GET");
                int code = connection.getResponseCode();
                if (code == 200) {
                    BufferedReader reader = new BufferedReader(new InputStreamReader(
                            connection.getInputStream(), StandardCharsets.UTF_8));
                    StringBuilder body = new StringBuilder();
                    String line;
                    while ((line = reader.readLine()) != null) {
                        body.append(line);
                    }
                    reader.close();
                    result = body.indexOf("restaurant-pos") >= 0
                            ? "Connected \u2713 restaurant server found"
                            : "Reached a server, but it is not the restaurant software";
                } else {
                    result = "Server answered with HTTP " + code;
                }
            } catch (Exception e) {
                result = "No connection: " + e.getMessage();
            } finally {
                if (connection != null) {
                    connection.disconnect();
                }
            }
            final String message = result;
            runOnUiThread(() -> {
                if (!isFinishing()) {
                    toastLong(message);
                }
            });
        }).start();
    }

    /** "192.168.1.5:8000" → "http://192.168.1.5:8000/" */
    private static String normalize(String raw) {
        if (raw == null) {
            return "";
        }
        String value = raw.trim();
        if (value.isEmpty()) {
            return "";
        }
        if (!value.matches("^[a-zA-Z][a-zA-Z0-9+.-]*://.*$")) {
            value = "http://" + value;
        }
        if (!value.endsWith("/")) {
            value = value + "/";
        }
        return value;
    }

    private String serverFromIntent(Intent intent) {
        if (intent == null || intent.getData() == null) {
            return null;
        }
        Uri data = intent.getData();
        if (data.getScheme() != null && data.getScheme().equalsIgnoreCase("alphapos")) {
            String url = data.getQueryParameter("url");
            String normalized = normalize(url);
            return normalized.isEmpty() ? null : normalized;
        }
        return null;
    }

    private String loadServerUrl() {
        SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        return prefs.getString(KEY_SERVER, "");
    }

    private void saveServerUrl(String url) {
        getSharedPreferences(PREFS, MODE_PRIVATE).edit().putString(KEY_SERVER, url).apply();
    }

    // ─────────────────────────────────────────────────────────────── bridge

    /** Methods the web page can call (see mobile_app.js / the POS print buttons). */
    public class Bridge {
        @JavascriptInterface
        public void printPage() {
            MainActivity.this.printPage();
        }

        @JavascriptInterface
        public void changeServer() {
            runOnUiThread(() -> showServerDialog(false));
        }

        @JavascriptInterface
        public void reload() {
            runOnUiThread(() -> {
                if (!serverUrl.isEmpty()) {
                    web.loadUrl(serverUrl);
                }
            });
        }

        @JavascriptInterface
        public String getServerUrl() {
            return serverUrl;
        }

        @JavascriptInterface
        public String getVersion() {
            return VERSION_NAME;
        }
    }

    // ─────────────────────────────────────────────────────────────── toasts

    private void toastLong(String message) {
        Toast.makeText(this, message, Toast.LENGTH_LONG).show();
    }
}
