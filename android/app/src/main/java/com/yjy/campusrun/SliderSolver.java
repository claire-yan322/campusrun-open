package com.yjy.campusrun;

import android.app.Activity;
import android.graphics.Bitmap;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.util.Log;
import android.view.MotionEvent;
import android.view.ViewGroup;
import android.webkit.JavascriptInterface;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import org.json.JSONObject;

import java.util.Random;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

/**
 * 在 WebView 里加载极验 v4，用识别出的距离驱动「真实触摸」拖动滑块。
 *
 * 关键点：极验会校验事件的 isTrusted，JS 里合成的 PointerEvent 会判为机器，
 * 只有 WebView.dispatchTouchEvent 注入的 MotionEvent 才是可信触摸。
 */
public class SliderSolver {

    private static final String TAG = "SliderSolver";
    private static Activity activity;
    private static WebView webView;
    private static volatile CountDownLatch latch;
    private static volatile String resultJson;
    private static volatile String errorMsg;
    private static final Handler main = new Handler(Looper.getMainLooper());
    private static final Random rnd = new Random();

    public static void attach(Activity act, WebView container) {
        activity = act;
        webView = container;
        if (webView != null) {
            WebSettings s = webView.getSettings();
            s.setJavaScriptEnabled(true);
            s.setDomStorageEnabled(true);
            s.setAllowFileAccess(true);
            s.setAllowContentAccess(true);
            s.setMediaPlaybackRequiresUserGesture(false);
            s.setUserAgentString(s.getUserAgentString().replace("; wv", ""));
            webView.setWebViewClient(new WebViewClient() {
                @Override
                public void onPageStarted(WebView v, String url, Bitmap favicon) {
                    Log.d(TAG, "page started " + url);
                }
            });
            webView.addJavascriptInterface(new JsBridge(), "Bridge");
        }
    }

    /** 供 Python 调用：阻塞直到拿到凭据或超时。 */
    public static String solveBlocking(String captchaId, long timeoutMs) {
        if (webView == null || activity == null) {
            return "{\"error\":\"WebView 未初始化\"}";
        }
        latch = new CountDownLatch(1);
        resultJson = null;
        errorMsg = null;
        final String url = "file:///android_asset/slider.html?captcha_id=" + captchaId;
        main.post(() -> {
            webView.setVisibility(android.view.View.VISIBLE);
            webView.loadUrl(url);
        });
        try {
            latch.await(timeoutMs, TimeUnit.MILLISECONDS);
        } catch (InterruptedException ignored) {
            Thread.currentThread().interrupt();
        }
        main.post(() -> webView.setVisibility(android.view.View.GONE));
        if (resultJson != null) {
            return resultJson;
        }
        return "{\"error\":\"" + (errorMsg == null ? "滑块超时" : errorMsg.replace("\"", "'")) + "\"}";
    }

    public static class JsBridge {
        @JavascriptInterface
        public void log(String msg) {
            Log.d(TAG, "js> " + msg);
        }

        @JavascriptInterface
        public void fail(String msg) {
            Log.w(TAG, "fail: " + msg);
            errorMsg = msg;
            if (latch != null) latch.countDown();
        }

        @JavascriptInterface
        public void success(String json) {
            Log.d(TAG, "success " + json);
            resultJson = json;
            if (latch != null) latch.countDown();
        }

        @JavascriptInterface
        public void ready(String json) {
            Log.d(TAG, "ready " + json);
            main.post(() -> drag(json));
        }
    }

    /** 按识别结果在 WebView 上注入一次人味拖动。 */
    private static void drag(String json) {
        try {
            JSONObject o = new JSONObject(json);
            float dpr = (float) o.optDouble("dpr", 1.0);
            float dist = (float) o.optDouble("dist", 0);
            float btnX = (float) o.optDouble("btnX", 0) * dpr;
            float btnY = (float) o.optDouble("btnY", 0) * dpr;
            if (dist <= 0) {
                errorMsg = "缺口距离为 0";
                if (latch != null) latch.countDown();
                return;
            }

            long downTime = SystemClock.uptimeMillis();
            float x = btnX, y = btnY;
            webView.dispatchTouchEvent(MotionEvent.obtain(downTime, downTime,
                    MotionEvent.ACTION_DOWN, x, y, 0));

            // 人手轨迹：先快后慢 + 纵向抖动 + 中途回拉一次
            int steps = 32 + rnd.nextInt(16);
            int back = 6 + rnd.nextInt(steps / 3);        // 回拉发生在这一步
            float done = 0f;
            for (int i = 1; i <= steps; i++) {
                float t = (float) i / steps;
                float eased = (float) (1 - Math.pow(1 - t, 2.1));   // 缓出
                float target = dist * eased;
                float step = (target - done) * (0.72f + rnd.nextFloat() * 0.46f);
                if (i == back) {
                    step -= 1.5f + rnd.nextFloat() * 2.5f;          // 手抖回拉一下
                }
                done += step;
                x = btnX + done;
                y = btnY + (rnd.nextFloat() - 0.5f) * 3.2f;
                long et = downTime + (long) (i * (16 + rnd.nextInt(14)));
                webView.dispatchTouchEvent(MotionEvent.obtain(downTime, et,
                        MotionEvent.ACTION_MOVE, x, y, 0));
                if (i % 8 == 0) {
                    sleep(45 + rnd.nextInt(70));
                }
            }
            // 收尾：贴到目标附近再微调
            // 收尾：贴回目标位置，再小幅校正一次，确保落点准确
            x = btnX + dist;
            webView.dispatchTouchEvent(MotionEvent.obtain(downTime,
                    SystemClock.uptimeMillis() + 60, MotionEvent.ACTION_MOVE, x, btnY, 0));
            sleep(60 + rnd.nextInt(70));
            x = btnX + dist + (rnd.nextFloat() - 0.5f) * 1.2f;
            webView.dispatchTouchEvent(MotionEvent.obtain(downTime,
                    SystemClock.uptimeMillis() + 80, MotionEvent.ACTION_MOVE, x, btnY, 0));
            sleep(90 + rnd.nextInt(110));
            webView.dispatchTouchEvent(MotionEvent.obtain(downTime,
                    SystemClock.uptimeMillis() + 90, MotionEvent.ACTION_UP, x, btnY, 0));
            Log.d(TAG, "drag finished x=" + x + " dist=" + dist);
        } catch (Exception e) {
            Log.e(TAG, "drag failed", e);
            errorMsg = "拖动异常: " + e.getMessage();
            if (latch != null) latch.countDown();
        }
    }

    private static void sleep(long ms) {
        try {
            Thread.sleep(ms);
        } catch (InterruptedException ignored) {
        }
    }
}
