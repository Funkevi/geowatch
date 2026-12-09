package app.geowatch;

import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;
import android.util.Log;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

/**
 * Background check for new alerts, run by Android about every 15 minutes (the shortest interval
 * Android allows), also when the app is closed and after the phone restarts. It asks the GeoWatch
 * server for unread alerts that pass the thresholds set in Settings and notifies the new ones.
 */
public class AlertJob extends JobService {
    private static final String TAG = "GeoWatch";
    private static final int PERIODIC_ID = 1;
    private static final int NOW_ID = 2;
    private static final List<String> LEVELS = List.of("green", "yellow", "orange", "red");

    static void schedule(Context c) {
        JobScheduler js = c.getSystemService(JobScheduler.class);
        ComponentName cn = new ComponentName(c, AlertJob.class);
        js.schedule(new JobInfo.Builder(PERIODIC_ID, cn)
                .setPeriodic(15 * 60 * 1000L)
                .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                .setPersisted(true)
                .build());
    }

    /** One extra check as soon as possible (after setup, or when the app opens). */
    static void checkSoon(Context c) {
        c.getSystemService(JobScheduler.class).schedule(
                new JobInfo.Builder(NOW_ID, new ComponentName(c, AlertJob.class))
                        .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                        .setOverrideDeadline(5_000)
                        .build());
    }

    static void cancel(Context c) {
        JobScheduler js = c.getSystemService(JobScheduler.class);
        js.cancel(PERIODIC_ID);
        js.cancel(NOW_ID);
    }

    @Override
    public boolean onStartJob(JobParameters params) {
        new Thread(() -> {
            try { check(getApplicationContext()); }
            catch (Exception e) { Log.w(TAG, "Alert check failed: " + e); }
            jobFinished(params, false);
        }, "geowatch-alerts").start();
        return true;  // work continues on the thread
    }

    @Override
    public boolean onStopJob(JobParameters params) { return true; }

    static void check(Context c) throws Exception {
        Prefs p = new Prefs(c);
        if (!p.hasServer() || !p.notificationsOn()) return;
        JSONObject res = Api.get(p.server(), p.accessCode(), "/api/events/unread", 20_000);
        p.setLastCheck(System.currentTimeMillis());
        JSONArray items = res.optJSONArray("items");
        if (items == null) items = new JSONArray();

        JSONObject seen = p.seen();
        boolean firstSync = !p.seeded();
        List<JSONObject> fresh = new ArrayList<>();
        List<Boolean> upgraded = new ArrayList<>();
        for (int i = 0; i < items.length(); i++) {
            JSONObject e = items.getJSONObject(i);
            String id = String.valueOf(e.optInt("id"));
            String lv = e.optString("level", "green");
            String before = seen.optString(id, null);
            if (before == null) { fresh.add(e); upgraded.add(false); }
            else if (LEVELS.indexOf(lv) > LEVELS.indexOf(before)) { fresh.add(e); upgraded.add(true); }
            seen.put(id, lv);
        }
        if (seen.length() > 400) {  // keep the list small: only what the server still reports
            JSONObject keep = new JSONObject();
            for (int i = 0; i < items.length(); i++) {
                JSONObject e = items.getJSONObject(i);
                keep.put(String.valueOf(e.optInt("id")), e.optString("level"));
            }
            seen = keep;
        }
        p.saveSeen(seen);
        if (firstSync) {
            Log.i(TAG, "First sync: " + items.length() + " current alerts recorded without notifying");
            return;
        }
        Notifier.createChannels(c);
        int shown = 0;
        for (int i = 0; i < fresh.size() && shown < 4; i++, shown++) Notifier.showEvent(c, fresh.get(i), upgraded.get(i));
        if (fresh.size() > shown) {
            Notifier.post(c, 999_999, Notifier.CH_ALERTS, "GeoWatch: " + (fresh.size() - shown) + " more alerts",
                    "Open GeoWatch to see them all.", "/?view=live");
        }
        Log.i(TAG, "Alert check: " + items.length() + " unread, " + fresh.size() + " new");
    }

    /** For the in-app test button: drop what was seen so the current alerts notify again. */
    static void resetSeen(Context c) {
        new Prefs(c).saveSeen(new JSONObject());
    }
}
