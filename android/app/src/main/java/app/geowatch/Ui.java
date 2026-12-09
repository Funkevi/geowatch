package app.geowatch;

import android.content.Context;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.WindowInsets;
import android.widget.Button;
import android.widget.TextView;

/** Small helpers for building the native screens in code, and light/dark mode. */
final class Ui {
    /** Applies the user's Light / Dark / Auto choice. Use in attachBaseContext of every screen. */
    static Context themed(Context base) {
        String mode = new Prefs(base).theme();
        if ("auto".equals(mode)) return base;
        android.content.res.Configuration cfg = new android.content.res.Configuration(base.getResources().getConfiguration());
        int night = "dark".equals(mode) ? android.content.res.Configuration.UI_MODE_NIGHT_YES
                : android.content.res.Configuration.UI_MODE_NIGHT_NO;
        cfg.uiMode = (cfg.uiMode & ~android.content.res.Configuration.UI_MODE_NIGHT_MASK) | night;
        return base.createConfigurationContext(cfg);
    }

    static boolean isDark(Context c) {
        return (c.getResources().getConfiguration().uiMode & android.content.res.Configuration.UI_MODE_NIGHT_MASK)
                == android.content.res.Configuration.UI_MODE_NIGHT_YES;
    }

    /** Dark icons on light bars in light mode, light icons in dark mode. */
    static void systemBars(android.app.Activity a) {
        boolean dark = isDark(a);
        a.getWindow().getDecorView();  // the window must exist before its bars can be styled
        if (Build.VERSION.SDK_INT >= 30) {
            android.view.WindowInsetsController w = a.getWindow().getInsetsController();
            int both = android.view.WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS
                    | android.view.WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS;
            if (w != null) w.setSystemBarsAppearance(dark ? 0 : both, both);
        } else {
            a.getWindow().setStatusBarColor(a.getColor(R.color.panel));
            a.getWindow().setNavigationBarColor(a.getColor(R.color.panel));
            a.getWindow().getDecorView().setSystemUiVisibility(dark ? 0 : View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR);
        }
    }

    static int dp(Context c, float v) {
        return Math.round(TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, c.getResources().getDisplayMetrics()));
    }

    /** Keep content clear of the status bar, navigation bar and keyboard (Android draws edge to edge). */
    static void padForSystemBars(View root) {
        final int l = root.getPaddingLeft(), t = root.getPaddingTop(), r = root.getPaddingRight(), b = root.getPaddingBottom();
        root.setOnApplyWindowInsetsListener((v, in) -> {
            int il, it, ir, ib;
            if (Build.VERSION.SDK_INT >= 30) {
                android.graphics.Insets s = in.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.ime()
                        | WindowInsets.Type.displayCutout());
                il = s.left; it = s.top; ir = s.right; ib = s.bottom;
            } else {
                il = in.getSystemWindowInsetLeft(); it = in.getSystemWindowInsetTop();
                ir = in.getSystemWindowInsetRight(); ib = in.getSystemWindowInsetBottom();
            }
            v.setPadding(l + il, t + it, r + ir, b + ib);
            return in;
        });
        root.requestApplyInsets();
    }

    static TextView text(Context c, String s, float sp, int colorRes, boolean bold) {
        TextView t = new TextView(c);
        t.setText(s);
        t.setTextSize(TypedValue.COMPLEX_UNIT_SP, sp);
        t.setTextColor(c.getColor(colorRes));
        if (bold) t.setTypeface(Typeface.DEFAULT_BOLD);
        return t;
    }

    static Button button(Context c, String label, boolean primary) {
        Button b = new Button(c);
        b.setText(label);
        b.setAllCaps(false);
        b.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16);
        b.setTypeface(Typeface.DEFAULT_BOLD);
        b.setTextColor(c.getColor(primary ? R.color.on_brand : R.color.text));
        GradientDrawable bg = new GradientDrawable();
        bg.setCornerRadius(dp(c, 12));
        bg.setColor(c.getColor(primary ? R.color.brand : R.color.panel));
        if (!primary) bg.setStroke(dp(c, 1), c.getColor(R.color.line));
        b.setBackground(bg);
        b.setStateListAnimator(null);
        b.setGravity(Gravity.CENTER);
        b.setMinHeight(dp(c, 50));
        return b;
    }

    static GradientDrawable field(Context c) {
        GradientDrawable bg = new GradientDrawable();
        bg.setCornerRadius(dp(c, 10));
        bg.setColor(c.getColor(R.color.panel));
        bg.setStroke(dp(c, 1), c.getColor(R.color.line));
        return bg;
    }
}
