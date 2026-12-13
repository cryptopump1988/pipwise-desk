package com.pipwise.desk;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.os.Build;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.ArrayList;
import java.util.List;

/** Checks the desk every 15 minutes and notifies on new trades. */
public class TradeJob extends JobService {
    static final String CHANNEL = "trades";
    static final int JOB_ID = 1001;

    static void schedule(Context c) {
        JobScheduler js = (JobScheduler) c.getSystemService(Context.JOB_SCHEDULER_SERVICE);
        if (js == null) return;
        for (JobInfo j : js.getAllPendingJobs()) if (j.getId() == JOB_ID) return;
        JobInfo info = new JobInfo.Builder(JOB_ID, new ComponentName(c, TradeJob.class))
                .setPeriodic(15 * 60 * 1000L)
                .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                .setPersisted(true)
                .build();
        try { js.schedule(info); } catch (Throwable e) {
            js.schedule(new JobInfo.Builder(JOB_ID, new ComponentName(c, TradeJob.class))
                    .setPeriodic(15 * 60 * 1000L).setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).build());
        }
    }

    static void channel(Context c) {
        if (Build.VERSION.SDK_INT >= 26) {
            NotificationChannel ch = new NotificationChannel(CHANNEL, "Trade alerts", NotificationManager.IMPORTANCE_HIGH);
            ch.setDescription("Buy, exit and stop-loss alerts from the Pipwise desk");
            ch.enableLights(true);
            ch.setLightColor(Color.GREEN);
            ch.enableVibration(true);
            c.getSystemService(NotificationManager.class).createNotificationChannel(ch);
        }
    }

    static void notify(Context c, int id, String title, String text) {
        channel(c);
        Intent open = new Intent(c, MainActivity.class).setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        PendingIntent pi = PendingIntent.getActivity(c, 0, open, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        Notification.Builder b = Build.VERSION.SDK_INT >= 26 ? new Notification.Builder(c, CHANNEL) : new Notification.Builder(c);
        b.setSmallIcon(R.drawable.ic_stat).setContentTitle(title).setContentText(text)
                .setStyle(new Notification.BigTextStyle().bigText(text))
                .setColor(0xFF7C3AED).setAutoCancel(true).setContentIntent(pi);
        if (Build.VERSION.SDK_INT < 26) b.setPriority(Notification.PRIORITY_HIGH).setDefaults(Notification.DEFAULT_ALL);
        NotificationManager nm = (NotificationManager) c.getSystemService(Context.NOTIFICATION_SERVICE);
        if (nm != null) nm.notify(id, b.build());
    }

    static String fetch(String url) throws Exception {
        HttpURLConnection h = (HttpURLConnection) new URL(url).openConnection();
        h.setConnectTimeout(15000);
        h.setReadTimeout(20000);
        h.setUseCaches(false);
        BufferedReader r = new BufferedReader(new InputStreamReader(h.getInputStream(), "UTF-8"));
        StringBuilder sb = new StringBuilder();
        String line;
        while ((line = r.readLine()) != null) sb.append(line);
        r.close();
        return sb.toString();
    }

    static void check(Context c) {
        try {
            JSONObject s = new JSONObject(fetch(BuildConfig.DESK_URL + "state.json?t=" + System.currentTimeMillis()));
            JSONArray log = s.getJSONArray("log");
            SharedPreferences p = c.getSharedPreferences("alerts", MODE_PRIVATE);
            String last = p.getString("lastKey", null);
            List<JSONObject> fresh = new ArrayList<>();
            String newest = null;
            for (int i = 0; i < log.length(); i++) {
                JSONObject e = log.getJSONObject(i);
                String tag = e.optString("tag");
                if (!tag.equals("BUY") && !tag.equals("SELL") && !tag.equals("EXIT") && !tag.equals("STOP")) continue;
                String key = e.optString("t") + "|" + tag + "|" + e.optString("sym") + "|" + e.optString("note");
                if (newest == null) newest = key;
                if (key.equals(last)) break;
                fresh.add(e);
            }
            if (newest != null) p.edit().putString("lastKey", newest).apply();
            if (last == null && !p.getBoolean("primed", false)) { p.edit().putBoolean("primed", true).apply(); return; }
            double bal = s.optDouble("balance", 0);
            int n = 0;
            for (int i = Math.min(fresh.size(), 4) - 1; i >= 0; i--) {
                JSONObject e = fresh.get(i);
                String tag = e.optString("tag"), sym = e.optString("sym") + "/USDT", note = e.optString("note");
                String title, text;
                if (tag.equals("BUY") || tag.equals("SELL")) {
                    title = (tag.equals("BUY") ? "🟢 BUY " : "🔴 SELL ") + sym;
                    text = note + " · size " + e.optString("size") + " · balance $" + String.format("%,.2f", bal);
                } else {
                    double pnl = e.optDouble("pnl", 0);
                    title = (pnl >= 0 ? "✅ " : "❌ ") + (tag.equals("STOP") ? "STOP LOSS " : "EXIT ") + sym
                            + String.format("  %s$%.2f", pnl >= 0 ? "+" : "-", Math.abs(pnl));
                    text = note + " · balance $" + String.format("%,.2f", bal);
                }
                notify(c, (int) (System.currentTimeMillis() % 100000) + n++, title, text);
            }
        } catch (Exception ignored) {
        }
    }

    @Override
    public boolean onStartJob(final JobParameters params) {
        new Thread(() -> { try { check(getApplicationContext()); } catch (Throwable ignored) { } jobFinished(params, false); }).start();
        return true;
    }

    @Override
    public boolean onStopJob(JobParameters params) { return true; }
}
