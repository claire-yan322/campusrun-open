package com.yjy.campusrun;

import android.content.Context;
import android.util.Log;

import java.io.File;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

/**
 * 兜底崩溃记录：把未捕获异常写进 files/crash-*.txt，
 * 下次启动时读出来显示在日志页，省得只能靠 adb logcat。
 */
public class CrashHandler implements Thread.UncaughtExceptionHandler {

    private static final String TAG = "CrashHandler";
    private final Thread.UncaughtExceptionHandler previous;
    private final File dir;
    private static Context ctxForLog;

    public CrashHandler(Context ctx) {
        ctxForLog = ctx.getApplicationContext();
        RuntimeEnv.attach(ctxForLog);
        this.previous = Thread.getDefaultUncaughtExceptionHandler();
        this.dir = ctx.getFilesDir();
    }

    public static void install(Context ctx) {
        Thread.setDefaultUncaughtExceptionHandler(new CrashHandler(ctx));
    }

    @Override
    public void uncaughtException(Thread thread, Throwable e) {
        try {
            String stamp = new SimpleDateFormat("yyyyMMdd-HHmmss", Locale.CHINA).format(new Date());
            File f = new File(dir, "crash-" + stamp + ".txt");
            StringWriter sw = new StringWriter();
            sw.write("thread: " + thread.getName() + "\n");
            sw.write("time: " + stamp + "\n\n");
            e.printStackTrace(new PrintWriter(sw));
            java.io.FileOutputStream out = new java.io.FileOutputStream(f);
            out.write(sw.toString().getBytes("UTF-8"));
            out.close();
            Log.e(TAG, "crash saved: " + f.getAbsolutePath(), e);
            RuntimeEnv.attach(ctxForLog);
            RuntimeEnv.log("CRASH " + e);
        } catch (Throwable ignored) {
        }
        if (previous != null) {
            previous.uncaughtException(thread, e);
        }
    }

    /** 取最近一份崩溃记录，没有就返回 null。 */
    public static String latest(Context ctx) {
        try {
            File[] files = ctx.getFilesDir().listFiles((d, name) -> name.startsWith("crash-"));
            if (files == null || files.length == 0) return null;
            File newest = files[0];
            for (File f : files) {
                if (f.lastModified() > newest.lastModified()) newest = f;
            }
            // 旧版本留下的崩溃：本次安装之前的记录一律清掉，不再提示
            long installed = 0L;
            try {
                installed = ctx.getPackageManager()
                        .getPackageInfo(ctx.getPackageName(), 0).lastUpdateTime;
            } catch (Throwable ignored) {
            }
            for (File f : files) {
                if (f != newest) f.delete();
            }
            if (installed > 0 && newest.lastModified() < installed) {
                newest.delete();
                return null;
            }
            byte[] buf = new byte[(int) newest.length()];
            java.io.FileInputStream in = new java.io.FileInputStream(newest);
            int read = in.read(buf);
            in.close();
            String text = new String(buf, 0, Math.max(read, 0), "UTF-8");
            // 读过就删，避免每次启动都弹
            newest.delete();
            return text;
        } catch (Throwable t) {
            return null;
        }
    }
}
