package app.geowatch;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Bitmap;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.CookieManager;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;

/** The GeoWatch app: shows the GeoWatch server's app full screen and adds native Android alerts. */
public class MainActivity extends Activity {
    static final String EXTRA_PATH = "path";
    private static final int REQ_FILE = 41, REQ_NOTIFY = 42;

    private Prefs prefs;
    private WebView web;
    private ProgressBar progress;
    private LinearLayout errorView;
    private TextView errorText;
    private ValueCallback<Uri[]> fileCallback;
    private boolean notifyAfterPermission;

    @Override
    protected void attachBaseContext(android.content.Context base) { super.attachBaseContext(Ui.themed(base)); }

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        prefs = new Prefs(this);
        if (!prefs.hasServer()) {
            startActivity(new Intent(this, SetupActivity.class));
            finish();
            return;
        }
        Notifier.createChannels(this);
        buildUi();
        Ui.systemBars(this);
        if (prefs.notificationsOn()) {
            if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS)
                    != PackageManager.PERMISSION_GRANTED) {
                requestPermissions(new String[]{android.Manifest.permission.POST_NOTIFICATIONS}, REQ_NOTIFY);
            }
            AlertJob.schedule(this);
            AlertJob.checkSoon(this);
        }
        if (Build.VERSION.SDK_INT >= 33) {
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(
                    android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT, this::handleBack);
        }
        open(getIntent().getStringExtra(EXTRA_PATH));
        getIntent().removeExtra(EXTRA_PATH);  // a theme switch re-creates the screen: don't reopen this link
    }

    // ------------------------------------------------------------------ screen
    @SuppressLint("SetJavaScriptEnabled")
    private void buildUi() {
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(getColor(R.color.panel));

        web = new WebView(this);
        web.setBackgroundColor(getColor(R.color.bg));  // no white flash while loading in dark mode
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setAllowFileAccess(false);
        s.setMediaPlaybackRequiresUserGesture(true);
        s.setUserAgentString(s.getUserAgentString() + " GeoWatchAndroid/" + BuildInfo.VERSION);
        web.addJavascriptInterface(new Bridge(), "GeoWatchAndroid");
        web.setWebViewClient(new Client());
        web.setWebChromeClient(new Chrome());
        root.addView(web, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        progress = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        progress.setIndeterminate(true);
        root.addView(progress, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, Ui.dp(this, 4), Gravity.TOP));

        root.addView(buildErrorView(), new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        Ui.padForSystemBars(root);
        setContentView(root);

        CookieManager cm = CookieManager.getInstance();
        cm.setAcceptCookie(true);
        if (!prefs.accessCode().isEmpty()) {  // signs the app in, so the access-code screen never shows
            cm.setCookie(prefs.server(), "gw_auth=" + prefs.accessCode() + "; path=/");
            cm.flush();
        }
    }

    private View buildErrorView() {
        errorView = new LinearLayout(this);
        errorView.setOrientation(LinearLayout.VERTICAL);
        errorView.setGravity(Gravity.CENTER);
        errorView.setBackgroundColor(getColor(R.color.bg));
        int pad = Ui.dp(this, 28);
        errorView.setPadding(pad, pad, pad, pad);
        errorView.setVisibility(View.GONE);
        errorView.setClickable(true);

        ImageView logo = new ImageView(this);
        logo.setImageResource(R.mipmap.ic_launcher);
        errorView.addView(logo, new LinearLayout.LayoutParams(Ui.dp(this, 64), Ui.dp(this, 64)));
        TextView title = Ui.text(this, "Can't reach the GeoWatch server", 20, R.color.text, true);
        title.setGravity(Gravity.CENTER);
        title.setPadding(0, Ui.dp(this, 14), 0, Ui.dp(this, 8));
        errorView.addView(title);
        errorText = Ui.text(this, "", 15, R.color.muted, false);
        errorText.setGravity(Gravity.CENTER);
        errorView.addView(errorText);

        Button retry = Ui.button(this, "Try again", true);
        retry.setOnClickListener(v -> { errorView.setVisibility(View.GONE); web.reload(); });
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.topMargin = Ui.dp(this, 24);
        errorView.addView(retry, lp);
        Button change = Ui.button(this, "Change server", false);
        change.setOnClickListener(v -> changeServer());
        LinearLayout.LayoutParams lp2 = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp2.topMargin = Ui.dp(this, 10);
        errorView.addView(change, lp2);
        return errorView;
    }

    private void open(String path) {
        String p = path == null || path.isEmpty() ? "/?source=android" : path;
        errorView.setVisibility(View.GONE);
        web.loadUrl(prefs.server() + p);
    }

    private void showError(String why) {
        errorText.setText(why + "\n\nServer: " + prefs.server()
                + "\n\nCheck that the computer is on, GeoWatch is running (python -m geowatch serve --lan), "
                + "and this phone is on the same Wi-Fi.");
        errorView.setVisibility(View.VISIBLE);
        progress.setVisibility(View.GONE);
    }

    private void changeServer() {
        startActivity(new Intent(this, SetupActivity.class));
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        String path = intent.getStringExtra(EXTRA_PATH);
        if (path != null && web != null) open(path);
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (web != null && errorView.getVisibility() == View.VISIBLE) { errorView.setVisibility(View.GONE); web.reload(); }
    }

    // ------------------------------------------------------------------ back button
    private void handleBack() {
        if (errorView.getVisibility() == View.VISIBLE) { moveTaskToBack(true); return; }
        web.evaluateJavascript("window.gwBack ? gwBack() : false", r -> { if (!"true".equals(r)) moveTaskToBack(true); });
    }

    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() {  // Android 12 and older
        if (web == null) { super.onBackPressed(); return; }
        handleBack();
    }

    // ------------------------------------------------------------------ permissions, file picker
    @Override
    public void onRequestPermissionsResult(int req, String[] perms, int[] res) {
        if (req != REQ_NOTIFY) return;
        boolean ok = res.length > 0 && res[0] == PackageManager.PERMISSION_GRANTED;
        if (notifyAfterPermission) {
            notifyAfterPermission = false;
            setNotifications(ok);
            if (!ok) Toast.makeText(this, "Allow notifications for GeoWatch in your phone's settings.", Toast.LENGTH_LONG).show();
        }
    }

    @Override
    protected void onActivityResult(int req, int result, Intent data) {
        super.onActivityResult(req, result, data);
        if (req == REQ_FILE && fileCallback != null) {
            fileCallback.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result, data));
            fileCallback = null;
        }
    }

    private void setNotifications(boolean on) {
        prefs.setNotificationsOn(on);
        if (on) { AlertJob.schedule(this); AlertJob.checkSoon(this); } else AlertJob.cancel(this);
        boolean state = on && Notifier.allowed(this);
        web.evaluateJavascript("window.onAndroidNotifications && onAndroidNotifications(" + state + ")", null);
    }

    // ------------------------------------------------------------------ web page <-> app
    /** Functions the GeoWatch page can call as window.GeoWatchAndroid.* */
    private final class Bridge {
        @JavascriptInterface public String version() { return BuildInfo.VERSION; }
        @JavascriptInterface public String server() { return prefs.server(); }
        @JavascriptInterface public boolean notificationsEnabled() { return prefs.notificationsOn() && Notifier.allowed(MainActivity.this); }
        @JavascriptInterface public long lastCheck() { return prefs.lastCheck(); }

        @JavascriptInterface public void setNotifications(boolean on) {
            runOnUiThread(() -> {
                if (on && Build.VERSION.SDK_INT >= 33 && checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS)
                        != PackageManager.PERMISSION_GRANTED) {
                    notifyAfterPermission = true;
                    requestPermissions(new String[]{android.Manifest.permission.POST_NOTIFICATIONS}, REQ_NOTIFY);
                    return;
                }
                MainActivity.this.setNotifications(on);
            });
        }

        @JavascriptInterface public void testNotification() {
            Notifier.post(MainActivity.this, 999_998, Notifier.CH_SEVERE, "✅ GeoWatch test alert",
                    "Notifications work on this phone. GeoWatch checks for new alerts about every 15 minutes.",
                    "/?view=settings");
        }

        /** "auto", "light" or "dark", chosen in the page's Settings. */
        @JavascriptInterface public String theme() { return prefs.theme(); }
        @JavascriptInterface public void setTheme(String mode) {
            if (!java.util.Arrays.asList("auto", "light", "dark").contains(mode) || mode.equals(prefs.theme())) return;
            prefs.setTheme(mode);
            runOnUiThread(MainActivity.this::recreate);  // reload screens with the new colours
        }

        @JavascriptInterface public void changeServer() { runOnUiThread(MainActivity.this::changeServer); }
    }

    private final class Client extends WebViewClient {
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            Uri u = request.getUrl();
            Uri home = Uri.parse(prefs.server());
            boolean same = u.getHost() != null && u.getHost().equals(home.getHost()) && u.getPort() == home.getPort();
            if (same) return false;
            try { startActivity(new Intent(Intent.ACTION_VIEW, u)); }  // agency pages, maps: open in the browser
            catch (ActivityNotFoundException ignored) { }
            return true;
        }

        @Override public void onPageStarted(WebView v, String url, Bitmap icon) { progress.setVisibility(View.VISIBLE); }
        @Override public void onPageFinished(WebView v, String url) { progress.setVisibility(View.GONE); }

        @Override
        public void onReceivedError(WebView v, WebResourceRequest req, WebResourceError err) {
            if (!req.isForMainFrame()) return;
            int code = err.getErrorCode();
            String why = code == ERROR_TIMEOUT ? "The server did not answer in time."
                    : code == ERROR_HOST_LOOKUP ? "This server address could not be found."
                    : code == ERROR_CONNECT ? "Nothing is answering at this address."
                    : String.valueOf(err.getDescription());
            showError(why);
        }

        @Override
        public void onReceivedHttpError(WebView v, WebResourceRequest req, WebResourceResponse res) {
            if (req.isForMainFrame() && res.getStatusCode() >= 500) showError("The server reported an error (" + res.getStatusCode() + ").");
        }
    }

    private final class Chrome extends WebChromeClient {
        @Override
        public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> cb, FileChooserParams params) {
            if (fileCallback != null) fileCallback.onReceiveValue(null);
            fileCallback = cb;
            Intent pick = new Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*");
            try { startActivityForResult(Intent.createChooser(pick, "Choose a GeoJSON file"), REQ_FILE); }
            catch (ActivityNotFoundException e) { fileCallback = null; return false; }
            return true;
        }
    }
}
