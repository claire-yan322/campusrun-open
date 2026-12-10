package com.yjy.campusrun;

import android.app.Activity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.graphics.Color;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import com.chaquo.python.Python;

import java.io.File;

/**
 * 诊断台：不 inflate 任何复杂布局、不碰 WebView、不碰自定义 View。
 * 目的只有一个——不管主界面为什么崩，这里一定进得来，并把崩因显示出来。
 */
public class SafeActivity extends Activity {

    private final Handler ui = new Handler(Looper.getMainLooper());
    private TextView out;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        CrashHandler.install(this);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(0xFFFDF6E7);
        int pad = dp(16);
        root.setPadding(pad, dp(28), pad, pad);

        TextView title = new TextView(this);
        title.setText("校园跑 · 诊断台 3.3");
        title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 20);
        title.setTextColor(0xFFC7202A);
        title.setGravity(Gravity.START);
        root.addView(title);

        out = new TextView(this);
        out.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        out.setTextColor(0xFF2C2620);
        out.setTextIsSelectable(true);
        out.setPadding(0, dp(12), 0, dp(12));

        ScrollView scroll = new ScrollView(this);
        scroll.addView(out, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT));
        root.addView(scroll, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f));

        root.addView(button("重新检测", v -> report()));
        root.addView(button("复制报告", v -> copy()));
        root.addView(button("进主界面（可能崩）", v -> {
            startActivity(new Intent(this, MainActivity.class));
        }));

        setContentView(root);
        report();
    }

    private Button button(String text, View.OnClickListener l) {
        Button b = new Button(this);
        b.setText(text);
        b.setAllCaps(false);
        b.setOnClickListener(l);
        return b;
    }

    private int dp(int v) {
        return (int) (v * getResources().getDisplayMetrics().density);
    }

    private void report() {
        StringBuilder sb = new StringBuilder();

        sb.append("== 运行环境 ==\n");
        sb.append("Android ").append(android.os.Build.VERSION.RELEASE)
                .append(" (API ").append(android.os.Build.VERSION.SDK_INT).append(")\n");
        sb.append("机型 ").append(android.os.Build.MANUFACTURER).append(' ')
                .append(android.os.Build.MODEL).append('\n');
        sb.append("ABI ").append(java.util.Arrays.toString(android.os.Build.SUPPORTED_ABIS)).append('\n');
        sb.append("进程 ABI ").append(android.os.Build.SUPPORTED_64_BIT_ABIS.length > 0 ? "64" : "32").append('\n');
        sb.append("Python.isStarted = ").append(Python.isStarted()).append('\n');
        try {
            sb.append("Python 版本 = ").append(Python.getInstance().getModule("sys").callAttr("version"))
                    .append('\n');
        } catch (Throwable t) {
            sb.append("Python 取版本失败: ").append(t).append('\n');
        }

        sb.append("\n== Application 初始化 ==\n");
        sb.append("上次走到: ").append(RuntimeEnv.lastStep(this)).append('\n');

        sb.append("\n== 崩溃记录 ==\n");
        String crash = CrashHandler.latest(this);
        sb.append(crash == null ? "（没有崩溃记录）\n" : crash + "\n");

        sb.append("\n== 日志文件 ==\n");
        String log = RuntimeEnv.readLog(this);
        sb.append(log == null ? "（没有日志）\n" : log + "\n");

        out.setText(sb.toString());
    }

    private void copy() {
        ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
        cm.setPrimaryClip(ClipData.newPlainText("campusrun-diag", out.getText()));
        android.widget.Toast.makeText(this, "已复制，粘贴给我即可", android.widget.Toast.LENGTH_SHORT).show();
    }
}
