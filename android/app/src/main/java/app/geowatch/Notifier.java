package app.geowatch;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Build;

import org.json.JSONObject;

/** Android notifications for GeoWatch alerts. */
final class Notifier {
    static final String CH_SEVERE = "severe";
    static final String CH_ALERTS = "alerts";

    static void createChannels(Context c) {
        NotificationManager nm = c.getSystemService(NotificationManager.class);
        NotificationChannel severe = new NotificationChannel(CH_SEVERE, c.getString(R.string.channel_severe),
                NotificationManager.IMPORTANCE_HIGH);
        severe.setDescription(c.getString(R.string.channel_severe_desc));
        severe.enableVibration(true);
        NotificationChannel normal = new NotificationChannel(CH_ALERTS, c.getString(R.string.channel_alerts),
                NotificationManager.IMPORTANCE_DEFAULT);
        normal.setDescription(c.getString(R.string.channel_alerts_desc));
        nm.createNotificationChannel(severe);
        nm.createNotificationChannel(normal);
    }

    static boolean allowed(Context c) {
        if (Build.VERSION.SDK_INT >= 33 &&
                c.checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
            return false;
        return c.getSystemService(NotificationManager.class).areNotificationsEnabled();
    }

    private static String icon(String kind) {
        switch (kind) {
            case "cyclone": return "🌀";
            case "storm": return "⛈️";
            case "flood": case "river_flood": case "flooding": return "🌊";
            case "heavy_rain": return "🌧️";
            case "windstorm": return "💨";
            case "earthquake": return "📳";
            case "volcano": return "🌋";
            case "wildfire": case "burn_scar": return "🔥";
            case "drought": return "☀️";
            case "landslide": return "⛰️";
            case "mining": return "⛏️";
            case "deforestation": case "degradation": return "🌳";
            default: return "⚠️";
        }
    }

    private static String word(String level) {
        switch (level) {
            case "red": return "Severe";
            case "orange": return "Warning";
            case "yellow": return "Watch";
            default: return "Info";
        }
    }

    static void showEvent(Context c, JSONObject e, boolean upgraded) {
        int id = e.optInt("id");
        String level = e.optString("level", "yellow");
        String title = icon(e.optString("kind")) + " " + word(level) + ": " + e.optString("title")
                + (upgraded ? " (upgraded)" : "");
        String body = e.optString("details", "");
        String area = e.optString("aoi_name", "");
        if (!area.isEmpty() && !"null".equals(area)) body = "📍 " + area + (body.isEmpty() ? "" : ". " + body);
        int aoi = e.optInt("aoi_id", 0);
        String path = aoi > 0 ? "/?view=area&aoi=" + aoi : "/?view=live&event=" + id;
        boolean severe = "red".equals(level) || "orange".equals(level);
        post(c, id, severe ? CH_SEVERE : CH_ALERTS, title, body, path);
    }

    static void post(Context c, int id, String channel, String title, String body, String path) {
        if (!allowed(c)) return;
        Intent open = new Intent(c, MainActivity.class)
                .putExtra(MainActivity.EXTRA_PATH, path)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        PendingIntent pi = PendingIntent.getActivity(c, id, open,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        Notification n = new Notification.Builder(c, channel)
                .setSmallIcon(R.drawable.ic_stat_alert)
                .setColor(c.getColor(R.color.brand))
                .setContentTitle(title)
                .setContentText(body)
                .setStyle(new Notification.BigTextStyle().bigText(body))
                .setContentIntent(pi)
                .setAutoCancel(true)
                .setCategory(Notification.CATEGORY_EVENT)
                .setGroup("geowatch")
                .build();
        c.getSystemService(NotificationManager.class).notify(id, n);
    }
}
