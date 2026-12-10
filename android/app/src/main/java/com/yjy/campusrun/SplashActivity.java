package com.yjy.campusrun;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.widget.TextView;

import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

/** 启动页：把插画铺满，顺手把 Python 运行时预热，进主界面时不用等。 */
public class SplashActivity extends Activity {

    private static final long MIN_SHOW_MS = 1100;
    private final Handler ui = new Handler(Looper.getMainLooper());

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        CrashHandler.install(this);
        RuntimeEnv.mark(this, "Splash.onCreate: begin");
        setContentView(R.layout.activity_splash);
        RuntimeEnv.mark(this, "Splash.onCreate: inflated");
        final long t0 = System.currentTimeMillis();
        final TextView tip = findViewById(R.id.tip);

        new Thread(() -> {
            String note = "运行环境已就绪";
            try {
                if (!Python.isStarted()) {
                    Python.start(new AndroidPlatform(getApplicationContext()));
                }
                Python.getInstance().getModule("bridge");
            } catch (Throwable t) {
                note = "环境初始化失败：" + t.getMessage();
            }
            final String text = note;
            ui.post(() -> tip.setText(text));
            long wait = MIN_SHOW_MS - (System.currentTimeMillis() - t0);
            if (wait > 0) {
                ui.postDelayed(SplashActivity.this::go, wait);
            } else {
                ui.post(SplashActivity.this::go);
            }
        }).start();
    }

    private void go() {
        startActivity(new Intent(this, MainActivity.class));
        overridePendingTransition(android.R.anim.fade_in, android.R.anim.fade_out);
        finish();
    }
}
