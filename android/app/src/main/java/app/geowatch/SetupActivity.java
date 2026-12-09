package app.geowatch;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.view.Gravity;
import android.view.inputmethod.EditorInfo;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONObject;

/** First-run screen: which GeoWatch server should this phone connect to? */
public class SetupActivity extends Activity {
    private EditText server, code;
    private TextView status;
    private Button connect;

    @Override
    protected void attachBaseContext(android.content.Context base) { super.attachBaseContext(Ui.themed(base)); }

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        Ui.systemBars(this);
        Prefs p = new Prefs(this);
        int pad = Ui.dp(this, 24);

        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setPadding(pad, pad, pad, pad);

        ImageView logo = new ImageView(this);
        logo.setImageResource(R.mipmap.ic_launcher);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(Ui.dp(this, 72), Ui.dp(this, 72));
        lp.gravity = Gravity.CENTER_HORIZONTAL;
        lp.topMargin = Ui.dp(this, 16);
        col.addView(logo, lp);

        TextView title = Ui.text(this, "Connect to GeoWatch", 24, R.color.text, true);
        title.setGravity(Gravity.CENTER);
        col.addView(title, margins(12, 6));
        TextView intro = Ui.text(this,
                "GeoWatch runs on your computer and this app connects to it. On the computer, run:\n\n"
                        + "    python -m geowatch serve --lan\n\n"
                        + "and type the \"Open on your phone\" address it prints below. "
                        + "Your phone must be on the same Wi-Fi.", 15, R.color.muted, false);
        col.addView(intro, margins(4, 18));

        col.addView(Ui.text(this, "Server address", 14, R.color.text, true), margins(0, 6));
        server = input("http://192.168.1.20:8000", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        server.setText(p.server());
        col.addView(server, margins(0, 16));

        col.addView(Ui.text(this, "Access code (if you set GW_ACCESS_TOKEN)", 14, R.color.text, true), margins(0, 6));
        code = input("Leave empty if there is none", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        code.setText(p.accessCode());
        code.setImeOptions(EditorInfo.IME_ACTION_GO);
        code.setOnEditorActionListener((v, a, e) -> { connect(); return true; });
        col.addView(code, margins(0, 20));

        connect = Ui.button(this, "Connect", true);
        connect.setOnClickListener(v -> connect());
        col.addView(connect, margins(0, 12));

        status = Ui.text(this, "", 14, R.color.muted, false);
        status.setGravity(Gravity.CENTER);
        col.addView(status, margins(0, 12));

        TextView tip = Ui.text(this, "Using the Android emulator on the same computer? Use http://10.0.2.2:8000",
                13, R.color.muted, false);
        tip.setGravity(Gravity.CENTER);
        col.addView(tip, margins(8, 0));

        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        scroll.setBackgroundColor(getColor(R.color.bg));
        scroll.addView(col);
        Ui.padForSystemBars(scroll);
        setContentView(scroll);
    }

    private LinearLayout.LayoutParams margins(int top, int bottom) {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.topMargin = Ui.dp(this, top);
        lp.bottomMargin = Ui.dp(this, bottom);
        return lp;
    }

    private EditText input(String hint, int type) {
        EditText e = new EditText(this);
        e.setHint(hint);
        e.setInputType(type);
        e.setTypeface(android.graphics.Typeface.DEFAULT);  // password fields default to monospace
        e.setSingleLine(true);
        e.setTextSize(16);
        e.setBackground(Ui.field(this));
        int p = Ui.dp(this, 12);
        e.setPadding(p, p, p, p);
        return e;
    }

    private void connect() {
        final String url = Prefs.normalise(server.getText().toString());
        final String key = code.getText().toString().trim();
        if (url.isEmpty()) { status.setText("Type the server address first."); return; }
        connect.setEnabled(false);
        status.setTextColor(getColor(R.color.muted));
        status.setText("Connecting to " + url + " …");
        Handler ui = new Handler(Looper.getMainLooper());
        new Thread(() -> {
            String error = null;
            try {
                JSONObject auth = Api.get(url, key, "/api/auth", 8_000);
                if (auth.optBoolean("required") && !auth.optBoolean("ok"))
                    error = key.isEmpty() ? "This server needs an access code." : "Wrong access code.";
            } catch (Exception e) {
                error = Api.explain(e);
            }
            final String err = error;
            ui.post(() -> {
                connect.setEnabled(true);
                if (err != null) {
                    status.setTextColor(getColor(R.color.urgent));
                    status.setText(err);
                    return;
                }
                new Prefs(this).saveServer(url, key);
                startActivity(new Intent(this, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP));
                finish();
            });
        }).start();
    }
}
