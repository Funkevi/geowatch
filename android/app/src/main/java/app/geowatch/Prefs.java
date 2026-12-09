package app.geowatch;

import android.content.Context;
import android.content.SharedPreferences;

import org.json.JSONObject;

/** Saved app settings: which GeoWatch server to use and what has already been notified. */
final class Prefs {
    private static final String FILE = "geowatch";
    private final SharedPreferences sp;

    Prefs(Context c) { sp = c.getApplicationContext().getSharedPreferences(FILE, Context.MODE_PRIVATE); }

    String server() { return sp.getString("server", ""); }
    String accessCode() { return sp.getString("code", ""); }
    boolean hasServer() { return !server().isEmpty(); }

    void saveServer(String url, String code) {
        boolean changed = !url.equals(server());
        SharedPreferences.Editor e = sp.edit().putString("server", url).putString("code", code);
        if (changed) e.remove("seen").putBoolean("seeded", false);  // new server: start fresh
        e.apply();
    }

    /** "auto" (follow the phone), "light" or "dark". */
    String theme() { return sp.getString("theme", "auto"); }
    void setTheme(String mode) { sp.edit().putString("theme", mode).commit(); }

    boolean notificationsOn() { return sp.getBoolean("notify", true); }
    void setNotificationsOn(boolean on) { sp.edit().putBoolean("notify", on).apply(); }

    /** Events already notified: id -> level, so an event only pings again if it gets worse. */
    JSONObject seen() {
        try { return new JSONObject(sp.getString("seen", "{}")); } catch (Exception e) { return new JSONObject(); }
    }
    void saveSeen(JSONObject seen) { sp.edit().putString("seen", seen.toString()).putBoolean("seeded", true).apply(); }
    boolean seeded() { return sp.getBoolean("seeded", false); }

    long lastCheck() { return sp.getLong("lastCheck", 0); }
    void setLastCheck(long t) { sp.edit().putLong("lastCheck", t).apply(); }

    /** "192.168.1.20:8000" -> "http://192.168.1.20:8000" (no trailing slash). */
    static String normalise(String raw) {
        String s = raw.trim();
        if (s.isEmpty()) return s;
        if (!s.startsWith("http://") && !s.startsWith("https://")) s = "http://" + s;
        while (s.endsWith("/")) s = s.substring(0, s.length() - 1);
        return s;
    }
}
