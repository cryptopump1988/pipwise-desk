package com.pipwise.desk;

import android.app.Activity;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.os.Build;
import android.os.Bundle;
import android.view.View;
import android.view.Window;
import android.webkit.JavascriptInterface;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

public class MainActivity extends Activity {
    private WebView web;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setBars("#0b0e11", false);
        web = new WebView(this);
        web.setBackgroundColor(Color.parseColor("#0b0e11"));
        web.setOverScrollMode(View.OVER_SCROLL_NEVER);
        web.setVerticalScrollBarEnabled(false);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setCacheMode(WebSettings.LOAD_NO_CACHE);
        s.setTextZoom(100);
        web.addJavascriptInterface(new Bridge(), "PipwiseApp");
        web.setWebViewClient(new WebViewClient());
        setContentView(web);
        web.loadUrl(BuildConfig.DESK_URL);
        TradeJob.channel(this);
        TradeJob.schedule(this);
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission("android.permission.POST_NOTIFICATIONS") != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, 7);
        } else {
            welcome();
        }
        new Thread(() -> TradeJob.check(getApplicationContext())).start();
    }

    private void welcome() {
        SharedPreferences p = getSharedPreferences("alerts", MODE_PRIVATE);
        if (!p.getBoolean("welcomed", false)) {
            p.edit().putBoolean("welcomed", true).apply();
            TradeJob.notify(this, 1, "🔔 Pipwise trade alerts are on",
                    "You'll get a notification every time the desk buys, takes profit or hits a stop loss.");
        }
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] perms, int[] res) {
        super.onRequestPermissionsResult(code, perms, res);
        if (code == 7 && res.length > 0 && res[0] == PackageManager.PERMISSION_GRANTED) welcome();
    }

    private void setBars(String color, boolean light) {
        Window w = getWindow();
        int c = Color.parseColor(color);
        w.setStatusBarColor(c);
        w.setNavigationBarColor(c);
        View d = w.getDecorView();
        int flags = 0;
        if (light) {
            flags |= View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR;
            if (Build.VERSION.SDK_INT >= 26) flags |= View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR;
        }
        d.setSystemUiVisibility(flags);
    }

    private class Bridge {
        @JavascriptInterface
        public void setBars(final String color, final boolean light) {
            runOnUiThread(() -> MainActivity.this.setBars(color, light));
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (web != null) web.reload();
    }

    @Override
    public void onBackPressed() {
        if (web.canGoBack()) web.goBack(); else super.onBackPressed();
    }
}
