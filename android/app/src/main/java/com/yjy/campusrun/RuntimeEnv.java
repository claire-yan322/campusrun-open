package com.yjy.campusrun;

import android.content.Context;
import android.content.SharedPreferences;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

/**
 * 极简日志：直接写外部私有目录的 app.log（不依赖 Python、不依赖界面），
 * 崩溃时也写进去。文件位置：
 *   /sdcard/Android/data/com.yjy.campusrun/files/app.log
 */
public final class RuntimeEnv {

    private static final String SP = "boot";
    private static File logFile;

    private RuntimeEnv() {
    }

    public static void attach(Context ctx) {
        try {
            File dir = ctx.getExternalFilesDir(null);
            if (dir == null) dir = ctx.getFilesDir();
            logFile = new File(dir, "app.log");
        } catch (Throwable ignored) {
        }
    }

    public static synchronized void log(String msg) {
        try {
            if (logFile == null || logFile.length() > 512 * 1024) {
                // 太大就重开
                if (logFile != null) logFile.delete();
            }
            SimpleDateFormat f = new SimpleDateFormat("HH:mm:ss.SSS", Locale.CHINA);
            String line = f.format(new Date()) + "  " + msg + "\n";
            FileOutputStream out = new FileOutputStream(logFile, true);
            out.write(line.getBytes("UTF-8"));
            out.close();
        } catch (Throwable ignored) {
        }
    }

    public static void mark(Context ctx, String step) {
        try {
            SharedPreferences sp = ctx.getSharedPreferences(SP, Context.MODE_PRIVATE);
            sp.edit().putString("last_step", step)
                    .putLong("last_at", System.currentTimeMillis()).apply();
        } catch (Throwable ignored) {
        }
        log("STEP " + step);
    }

    public static String describe() {
        return "（RuntimeEnv 已就绪）";
    }

    public static String lastStep(Context ctx) {
        try {
            SharedPreferences sp = ctx.getSharedPreferences(SP, Context.MODE_PRIVATE);
            String s = sp.getString("last_step", "");
            long at = sp.getLong("last_at", 0);
            if (s.isEmpty()) return "（无）";
            SimpleDateFormat f = new SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.CHINA);
            return s + "  @ " + f.format(new Date(at));
        } catch (Throwable t) {
            return "?";
        }
    }

    public static String readLog(Context ctx) {
        try {
            attach(ctx);
            if (logFile == null || !logFile.exists()) return null;
            byte[] buf = new byte[(int) logFile.length()];
            FileInputStream in = new FileInputStream(logFile);
            int n = in.read(buf);
            in.close();
            String all = new String(buf, 0, Math.max(n, 0), "UTF-8");
            // 只留最后 6000 字符
            if (all.length() > 6000) all = "…(省略前段)…\n" + all.substring(all.length() - 6000);
            return "路径 " + logFile.getAbsolutePath() + "\n" + all;
        } catch (Throwable t) {
            return "读日志失败: " + t;
        }
    }
}
