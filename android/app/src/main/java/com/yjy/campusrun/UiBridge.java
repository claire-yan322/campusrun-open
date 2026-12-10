package com.yjy.campusrun;

import android.os.Handler;
import android.os.Looper;
import android.util.Log;

/** Python 侧通过 jclass("com.yjy.campusrun.UiBridge").log(msg) 推实时进度。 */
public class UiBridge {

    private static final String TAG = "UiBridge";
    private static final Handler main = new Handler(Looper.getMainLooper());
    private static volatile Listener listener;

    public interface Listener {
        void onLog(String line);
    }

    public static void setListener(Listener l) {
        listener = l;
    }

    public static void log(String msg) {
        Log.d(TAG, msg);
        final Listener l = listener;
        if (l == null) return;
        main.post(() -> l.onLog(msg == null ? "" : msg));
    }
}
