package com.yjy.campusrun;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ClipData;
import android.content.Intent;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Typeface;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.Spannable;
import android.text.SpannableStringBuilder;
import android.text.style.ForegroundColorSpan;
import android.text.style.StyleSpan;
import android.view.View;
import android.webkit.WebView;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ListView;
import android.widget.RadioButton;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import org.json.JSONArray;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.io.PrintWriter;
import java.io.StringWriter;

public class MainActivity extends Activity implements UiBridge.Listener {

    private final ExecutorService pool = Executors.newSingleThreadExecutor();
    private final Handler ui = new Handler(Looper.getMainLooper());
    private SpannableStringBuilder logBuf = new SpannableStringBuilder();
    private final SimpleDateFormat hhmmss = new SimpleDateFormat("HH:mm:ss", Locale.CHINA);
    private final SimpleDateFormat dayFmt = new SimpleDateFormat("MM-dd HH:mm", Locale.CHINA);

    private PyObject bridge;
    private TextView output;
    private TextView who;
    private TextView todayText;
    private final java.util.ArrayList<String> resultLines = new java.util.ArrayList<>();
    private LinearLayout resultCard;
    private TextView resultTitle;
    private TextView resultBody;
    private EditText phone;
    private EditText pass;
    private EditText paceMin;
    private LinearLayout loginBox;
    private LinearLayout actionBox;
    private ScrollView logScroll;
    private WebView webView;
    private RadioButton gMale;
    private RadioButton gFemale;
    private ListView listHistory;
    private ListView listAccounts;
    private TrackView trackView;
    private SharedPreferences prefs;

    private final List<String> historyRows = new ArrayList<>();
    private final List<String> accountRows = new ArrayList<>();
    private final List<String> accountPhones = new ArrayList<>();
    private final List<String> accountGenders = new ArrayList<>();
    private ArrayAdapter<String> historyAdapter;
    private ArrayAdapter<String> accountAdapter;

    private TextView[] tabs;
    private View[] panes;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        RuntimeEnv.mark(this, "MainActivity.onCreate: begin");
        try {
            setContentView(R.layout.activity_main);
        } catch (Throwable t) {
            RuntimeEnv.log("INFLATE FAILED " + t);
            startActivity(new Intent(this, SafeActivity.class));
            finish();
            return;
        }
        RuntimeEnv.mark(this, "MainActivity.onCreate: inflated");

        output = findViewById(R.id.output);
        who = findViewById(R.id.who);
        todayText = findViewById(R.id.todayText);
        resultCard = findViewById(R.id.resultCard);
        resultTitle = findViewById(R.id.resultTitle);
        resultBody = findViewById(R.id.resultBody);
        resultCard.setOnClickListener(v -> showTab(3));
        findViewById(R.id.resultMore).setOnClickListener(v -> showTab(3));
        phone = findViewById(R.id.phone);
        pass = findViewById(R.id.pass);
        paceMin = findViewById(R.id.paceMin);
        loginBox = findViewById(R.id.loginBox);
        actionBox = findViewById(R.id.actionBox);
        logScroll = findViewById(R.id.logScroll);
        webView = findViewById(R.id.webview);
        gMale = findViewById(R.id.gMale);
        gFemale = findViewById(R.id.gFemale);
        listHistory = findViewById(R.id.listHistory);
        listAccounts = findViewById(R.id.listAccounts);
        trackView = findViewById(R.id.trackView);

        tabs = new TextView[]{findViewById(R.id.tabRun), findViewById(R.id.tabHistory),
                findViewById(R.id.tabAccounts), findViewById(R.id.tabLog)};
        panes = new View[]{findViewById(R.id.paneRun), findViewById(R.id.paneHistory),
                findViewById(R.id.paneAccounts), findViewById(R.id.paneLog)};

        prefs = getSharedPreferences("campusrun", MODE_PRIVATE);
        phone.setText(prefs.getString("phone", ""));
        gFemale.setChecked("female".equals(prefs.getString("gender", "male")));

        historyAdapter = new ArrayAdapter<>(this, android.R.layout.simple_list_item_1, historyRows);
        accountAdapter = new ArrayAdapter<>(this, android.R.layout.simple_list_item_1, accountRows);
        listHistory.setAdapter(historyAdapter);
        listAccounts.setAdapter(accountAdapter);

        CrashHandler.install(this);
        UiBridge.setListener(this);
        RuntimeEnv.mark(this, "MainActivity.onCreate: views bound");

        String crash = CrashHandler.latest(this);
        if (crash != null) {
            append("red", "上次崩溃了，下面是堆栈：");
            for (String line : crash.split("\n")) {
                if (line.trim().isEmpty()) continue;
                append("red", line);
            }
        }

        showTab(0);
        append("blue", "正在启动 Python 运行环境…");
        bootPython();

        for (int i = 0; i < tabs.length; i++) {
            final int idx = i;
            tabs[i].setOnClickListener(v -> showTab(idx));
        }

        findViewById(R.id.btnLogin).setOnClickListener(v -> doLogin());
        findViewById(R.id.btnRules).setOnClickListener(v -> call("rules", "查看规则", 1));
        findViewById(R.id.btnPlan).setOnClickListener(v -> call("plan_only", "生成方案", pace()));
        findViewById(R.id.btnRunScored).setOnClickListener(v -> run(1));
        findViewById(R.id.btnRunFree).setOnClickListener(v -> run(6));
        findViewById(R.id.btnLogout).setOnClickListener(v -> {
            bridge.callAttr("logout");
            append("gray", "已退出登录");
            refreshState();
        });
        findViewById(R.id.btnCopy).setOnClickListener(v -> {
            ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
            cm.setPrimaryClip(ClipData.newPlainText("campusrun-log", output.getText()));
            toast("日志已复制");
        });
        findViewById(R.id.btnClear).setOnClickListener(v -> {
            logBuf.clear();
            output.setText("");
            if (resultCard != null) resultCard.setVisibility(View.GONE);
            append("gray", "日志已清空");
        });
        findViewById(R.id.btnPreview).setOnClickListener(v -> preview());
        findViewById(R.id.btnSemester).setOnClickListener(v -> callNoArg("semester", "学期进度"));
        findViewById(R.id.btnQuota).setOnClickListener(v -> callNoArg("free_quota", "自由跑额度"));
        findViewById(R.id.btnRunAll).setOnClickListener(v -> runAll());
        findViewById(R.id.btnRefreshHistory).setOnClickListener(v -> loadHistory());
        findViewById(R.id.btnRefreshAccounts).setOnClickListener(v -> loadAccounts());
        findViewById(R.id.btnCheckpoints).setOnClickListener(v -> call("checkpoints", "官方点位", 1));

        listAccounts.setOnItemClickListener((parent, view, position, id) -> {
            if (position >= accountPhones.size()) return;
            final String p = accountPhones.get(position);
            new AlertDialog.Builder(this)
                    .setTitle(p)
                    .setItems(new String[]{"切换到该账号", "标记为男（2.4 km）",
                            "标记为女（2.0 km）", "从库里移除"}, (d, which) -> {
                        if (which == 0) switchTo(p);
                        else if (which == 1) markGender(p, "male");
                        else if (which == 2) markGender(p, "female");
                        else forget(p);
                    })
                    .show();
        });
    }

    /**
     * 后台把 Python 拉起来：等运行时真正就绪再取 bridge。
     * 以前这里是在主线程直接 getModule，启动慢一点就 NPE 直接闪退。
     */
    private void bootPython() {
        new Thread(() -> {
            String lastError = null;
            long deadline = System.currentTimeMillis() + 40000;
            while (System.currentTimeMillis() < deadline) {
                try {
                    if (!Python.isStarted()) {
                        Python.start(new AndroidPlatform(getApplicationContext()));
                    }
                    com.chaquo.python.PyObject mod = Python.getInstance().getModule("bridge");
                    mod.callAttr("init", getFilesDir().getAbsolutePath());
                    bridge = mod;
                    String pv;
                    try {
                        pv = new JSONObject(mod.callAttr("ping").toString()).optString("python");
                    } catch (Throwable t) {
                        pv = "?";
                    }
                    final String ver = pv;
                    ui.post(() -> {
                        RuntimeEnv.mark(this, "SliderSolver.attach");
                    SliderSolver.attach(this, webView);
                        append("green", "✓ 运行环境就绪 · Python " + ver);
                        refreshState();
                    });
                    return;
                } catch (Throwable t) {
                    lastError = t.getClass().getSimpleName() + ": " + t.getMessage();
                    try {
                        Thread.sleep(400);
                    } catch (InterruptedException ignored) {
                        return;
                    }
                }
            }
            final String msg = lastError;
            ui.post(() -> {
                append("red", "✗ 运行环境起不来（40 秒）");
                if (msg != null) append("red", "  " + msg);
                append("warn", "  点任意功能都会提示原因；把这几行发给我就能定位");
            });
        }, "py-boot").start();
    }

    private String pyVersion() {
        try {
            return new JSONObject(bridge.callAttr("ping").toString()).optString("python");
        } catch (Exception e) {
            return "?";
        }
    }

    private int pace() {
        String t = paceMin.getText().toString().trim();
        if (t.isEmpty()) return 0;
        try {
            return Integer.parseInt(t);
        } catch (NumberFormatException e) {
            return 0;
        }
    }

    private String gender() {
        return gFemale.isChecked() ? "female" : "male";
    }

    private void showTab(int idx) {
        for (int i = 0; i < tabs.length; i++) {
            boolean on = i == idx;
            tabs[i].setBackgroundResource(on ? R.drawable.btn_primary : R.drawable.btn_secondary);
            tabs[i].setTextColor(on ? 0xFFFFFFFF : 0xFF77705F);
            panes[i].setVisibility(on ? View.VISIBLE : View.GONE);
        }
        if (idx == 1) loadHistory();
        if (idx == 2) loadAccounts();
    }

    private void doLogin() {
        String p = phone.getText().toString().trim();
        String pw = pass.getText().toString();
        if (p.length() < 6 || pw.isEmpty()) {
            toast("手机号和密码都要填");
            return;
        }
        prefs.edit().putString("phone", p)
                .putString("gender", gender()).apply();
        append("blue", "登录 " + p + "（首次走极验滑块）");
        if (!ready()) return;
        guard("登录", () -> handle(bridge.callAttr("login", p, pw).toString(), "登录"));
    }

    private void preview() {
        final int pm = pace();
        prefs.edit().putString("gender", gender()).apply();
        append("blue", "计算预览轨迹...");
        trackView.clear("计算中...");
        guard("预览", () -> {
            String raw = bridge.callAttr("preview_route", 1, gender(), pm).toString();
            ui.post(() -> {
                try {
                    JSONObject o = new JSONObject(raw);
                    if (!o.optBoolean("ok")) {
                        append("red", "预览失败: " + o.optString("msg"));
                        trackView.clear("预览失败");
                        String last = lastLine(o.optString("detail"));
                        if (!last.isEmpty()) append("red", "  " + last);
                        return;
                    }
                    trackView.load(o);
                    append("green", "✓ 预览完成 " + o.opt("distance") + " m · "
                            + o.optString("pace") + " · 打卡点 " + (o.optJSONArray("marks") == null ? 0 : o.optJSONArray("marks").length()) + " 个");
                } catch (Exception e) {
                    trackView.clear("预览失败");
                }
            });
        });
    }

    private void callNoArg(String fn, String label) {
        append("blue", label + " ...");
        guard(label, () -> handle(bridge.callAttr(fn).toString(), label));
    }

    private void runAll() {
        new AlertDialog.Builder(this)
                .setTitle("确认批量跑？")
                .setMessage("账号库里每个有令牌的号都会跑一次计分跑，每号每天只有一次机会。")
                .setNegativeButton("取消", null)
                .setPositiveButton("开始", (d, w) -> {
                    final int pm = pace();
                    append("blue", "批量跑开始...");
                    if (!ready()) return;
        guard("批量跑", () -> handle(
                            bridge.callAttr("run_all", 1, gender(), pm).toString(), "批量跑"));
                })
                .show();
    }

    private boolean ready() {
        if (bridge == null) {
            append("red", "✗ 运行环境没起来，退回桌面重进一次（原因见上方日志）");
            return false;
        }
        return true;
    }

    private void call(String fn, String label, int arg) {
        append("blue", label + " ...");
        guard(label, () -> handle(bridge.callAttr(fn, arg).toString(), label));
    }

    /** 统一兜住后台任务里的任何异常，避免直接闪退。 */
    private void guard(String label, Runnable body) {
        pool.execute(() -> {
            try {
                body.run();
            } catch (Throwable t) {
                append("red", "✗ " + label + " 崩了: " + t);
                StringWriter sw = new StringWriter();
                t.printStackTrace(new PrintWriter(sw));
                for (String line : sw.toString().split("\n")) {
                    if (line.trim().isEmpty() || line.startsWith("\tat")) continue;
                    append("red", "  " + line);
                }
            }
        });
    }

    private void run(int mode) {
        final int pm = pace();
        prefs.edit().putString("gender", gender()).apply();
        append("blue", (mode == 1 ? "计分跑" : "自由跑") + " 开始（组别 " + gender()
                + " · 配速首位 " + (pm == 0 ? "随机" : String.valueOf(pm)) + "）");
        if (!ready()) return;
        guard(mode == 1 ? "计分跑" : "自由跑", () -> handle(
                bridge.callAttr("run", mode, gender(), pm, 0).toString(),
                mode == 1 ? "计分跑" : "自由跑"));
    }

    private static String genderMark(String g) {
        if ("female".equals(g)) return "\u2640";
        if ("male".equals(g)) return "\u2642";
        return "\u2642?";  // 未标记，默认按男算
    }

    private void applyGender(String g) {
        boolean fem = "female".equals(g);
        if (gFemale != null) gFemale.setChecked(fem);
        if (gMale != null) gMale.setChecked(!fem);
        if (g != null && !g.isEmpty()) {
            prefs.edit().putString("gender", g).apply();
        }
    }

    private void markGender(String p, String g) {
        if (!ready()) return;
        pool.execute(() -> {
            String raw = bridge.callAttr("set_gender", p, g).toString();
            ui.post(() -> {
                append("gray", ("female".equals(g) ? "已标记为女（最低 2.0 公里）: " : "已标记为男（最低 2.4 公里）: ") + p);
                loadAccounts();
            });
        });
    }

    private void switchTo(String p) {
        append("blue", "切换到 " + p);
        if (!ready()) return;
        pool.execute(() -> {
            String raw = bridge.callAttr("switch_account", p).toString();
            ui.post(() -> {
                handle(raw, "切换账号");
                try {
                    JSONObject o = new JSONObject(raw);
                    if (o.optBoolean("need_login")) {
                        loginBox.setVisibility(View.VISIBLE);
                        phone.setText(p);
                        pass.setText("");
                        pass.requestFocus();
                        append("warn", "这个号要输一次密码（之后又免滑块）");
                    }
                } catch (Exception ignored) {
                }
                loadAccounts();
            });
        });
        int idx = accountPhones.indexOf(p);
        if (idx >= 0 && idx < accountGenders.size()) {
            applyGender(accountGenders.get(idx));
        }
    }

    private void forget(String p) {
        pool.execute(() -> {
            String raw = bridge.callAttr("forget_account", p).toString();
            ui.post(() -> append("gray", "已移除 " + p));
            loadAccounts();
        });
    }

    private void loadHistory() {
        pool.execute(() -> {
            String raw = bridge.callAttr("history").toString();
            ui.post(() -> {
                historyRows.clear();
                try {
                    JSONObject o = new JSONObject(raw);
                    if (!o.optBoolean("ok")) {
                        append("red", "查记录失败: " + o.optString("msg"));
                        historyAdapter.notifyDataSetChanged();
                        return;
                    }
                    JSONArray items = o.optJSONArray("items");
                    for (int i = 0; items != null && i < items.length(); i++) {
                        JSONObject it = items.optJSONObject(i);
                        if (it == null) continue;
                        long ms = it.optLong("date");
                        String when = ms > 0 ? dayFmt.format(new Date(ms)) : "--";
                        boolean ok = it.optInt("status") == 0;
                        historyRows.add(String.format(Locale.CHINA, "%s  %s  %.0f m / %d 秒\n记录号 %s",
                                when, ok ? "达标" : "未达标",
                                it.optDouble("distance"), it.optInt("time"),
                                it.opt("rrid")));
                    }
                    if (historyRows.isEmpty()) historyRows.add("还没有记录");
                    historyAdapter.notifyDataSetChanged();
                } catch (Exception e) {
                    append("gray", raw);
                }
            });
        });
    }

    private void loadAccounts() {
        pool.execute(() -> {
            String raw = bridge.callAttr("accounts").toString();
            ui.post(() -> {
                accountRows.clear();
                accountPhones.clear();
                accountGenders.clear();
                try {
                    JSONObject o = new JSONObject(raw);
                    JSONArray items = o.optJSONArray("items");
                    for (int i = 0; items != null && i < items.length(); i++) {
                        JSONObject it = items.optJSONObject(i);
                        if (it == null) continue;
                        String p = it.optString("phone");
                        accountPhones.add(p);
                        String g = it.optString("gender");
                        accountGenders.add(g);
                        accountRows.add((it.optBoolean("active") ? "● " : "○ ")
                                + (it.optString("name").isEmpty() ? "未命名" : it.optString("name"))
                                + "  " + genderMark(g)
                                + "  " + mask(p)
                                + (it.optBoolean("has_token") ? "  令牌可用" : "  需要密码"));
                    }
                    if (accountRows.isEmpty()) accountRows.add("还没有存过账号，登录一次就会记住");
                    accountAdapter.notifyDataSetChanged();
                } catch (Exception e) {
                    append("gray", raw);
                }
            });
        });
    }

    private void handle(String raw, String label) {
        try {
            JSONObject o = new JSONObject(raw);
            if (o.optBoolean("ok")) {
                append("green", "✓ " + label + "完成");
                appendReport(o, label);
            } else {
                append("red", "✗ " + label + "失败：" + o.optString("msg"));
                String detail = o.optString("detail");
                String last = lastLine(detail);
                if (!last.isEmpty()) append("red", "  " + last);
                if (detail.contains("\n")) append("gray", "  （完整堆栈可用「复制」取出）");
            }
        } catch (Exception e) {
            append("gray", raw);
        }
        ui.post(this::refreshState);
    }

    private void appendReport(JSONObject o, String label) {
        if (o.has("report")) {
            for (String line : o.optString("report").split("\n")) {
                if (line.trim().isEmpty()) continue;
                if (line.contains("[不通过]")) append("red", line);
                else if (line.contains("[通过]") || line.startsWith("结论")) append("green", line);
                else append("dark", line);
            }
            return;
        }
        if (o.has("rrid")) {
            boolean valid = o.optBoolean("valid");
            append(valid ? "green" : "warn",
                    String.format(Locale.CHINA, "记录号 %s · %.0f m · %d 秒 · %s",
                            o.opt("rrid"), o.optDouble("distance"), o.optInt("time"),
                            valid ? "达标" : "未达标"));
            return;
        }
        if (o.has("min_distance")) {
            append("dark", "单次最低 " + o.opt("min_distance") + " m · 围栏 " + o.opt("fences") + " 个");
            append("dark", "配速 " + o.opt("speed_bottom") + "~" + o.opt("speed_top")
                    + " 分/km · 步频 " + o.opt("step_bottom") + "~" + o.opt("step_top"));
            return;
        }
        if (o.has("results")) {
            JSONArray arr = o.optJSONArray("results");
            append("dark", "共 " + o.optInt("total") + " 个号，成功 " + o.optInt("success"));
            for (int i = 0; arr != null && i < arr.length(); i++) {
                JSONObject it = arr.optJSONObject(i);
                if (it == null) continue;
                boolean ok2 = it.optBoolean("ok");
                append(ok2 ? "green" : "red", String.format(Locale.CHINA, "  %s %s → %s",
                        it.optString("phone"),
                        ok2 ? "记录号 " + it.opt("rrid") : "失败",
                        ok2 ? (it.optBoolean("valid") ? "达标" : "未达标") : it.optString("msg")));
            }
            return;
        }
        if (o.has("remain")) {
            append("dark", String.format(Locale.CHINA, "上限 %s m · 今日已跑 %.0f m · 还剩 %.0f m",
                    o.opt("cap"), o.optDouble("done"), o.optDouble("remain")));
            return;
        }
        if (o.has("empty")) {
            append("gray", o.optString("msg"));
            return;
        }
        if (o.has("data")) {
            JSONObject d = o.optJSONObject("data");
            if (d != null) {
                java.util.Iterator<String> it = d.keys();
                while (it.hasNext()) {
                    String k = it.next();
                    append("dark", "  " + k + ": " + d.opt(k));
                }
            }
            return;
        }
        if (o.has("items") && "官方点位".equals(label)) {
            JSONArray arr = o.optJSONArray("items");
            append("gray", "共 " + o.optInt("count") + " 个点位");
            for (int i = 0; arr != null && i < arr.length(); i++) {
                JSONObject it = arr.optJSONObject(i);
                if (it == null) continue;
                append(it.optInt("fixed") == 1 ? "warn" : "dark",
                        String.format(Locale.CHINA, "  %s%s %.6f, %.6f",
                                it.optString("name"), it.optInt("fixed") == 1 ? "（必经）" : "",
                                it.optDouble("lat"), it.optDouble("lng")));
            }
            return;
        }
        if (o.has("name") && o.has("phone")) {
            append("dark", "当前账号 " + o.optString("name") + " " + mask(o.optString("phone")));
            return;
        }
        if (o.has("name")) {
            append("dark", "姓名 " + o.optString("name") + " · uid " + o.opt("uid"));
            String school = o.optString("school");
            if (!school.isEmpty()) append("gray", "学校 " + school);
            return;
        }
        append("gray", o.toString());
    }

    private String lastLine(String text) {
        if (text == null || text.isEmpty()) return "";
        String[] lines = text.trim().split("\n");
        for (int i = lines.length - 1; i >= 0; i--) {
            String l = lines[i].trim();
            if (l.isEmpty() || l.startsWith("File ") || l.startsWith("^") || l.startsWith("Traceback")) continue;
            return l;
        }
        return "";
    }

    private void refreshState() {
        pool.execute(() -> {
            String raw;
            try {
                raw = bridge.callAttr("state").toString();
            } catch (Throwable t) {
                return;
            }
            ui.post(() -> {
                try {
                    JSONObject o = new JSONObject(raw);
                    boolean logged = o.optBoolean("logged");
                    loginBox.setVisibility(logged ? View.GONE : View.VISIBLE);
                    actionBox.setVisibility(logged ? View.VISIBLE : View.GONE);
                    if (logged) {
                        who.setText(o.optString("name") + " · " + mask(o.optString("phone")));
                        pass.setText("");
                        loadToday();
                    } else {
                        who.setText("未登录");
                        todayText.setText("登录后显示");
                    }
                } catch (Exception ignored) {
                }
            });
        });
    }

    private void loadToday() {
        pool.execute(() -> {
            String raw;
            try {
                raw = bridge.callAttr("today").toString();
            } catch (Throwable t) {
                return;
            }
            ui.post(() -> {
                try {
                    JSONObject o = new JSONObject(raw);
                    if (!o.optBoolean("ok")) {
                        todayText.setText("今日状态查询失败：" + o.optString("msg"));
                        return;
                    }
                    int scored = o.optInt("scored");
                    int free = o.optInt("free");
                    todayText.setText(String.format(Locale.CHINA,
                            "计分跑 %d 次%s · 自由跑 %d 次（%.0f m）",
                            scored, scored > 0 ? "（今天名额已用）" : "（还没跑，名额可用）",
                            free, o.optDouble("free_distance")));
                    if (scored > 0) todayText.setTextColor(0xFFA86A00);
                    else todayText.setTextColor(0xFF77705F);
                } catch (Exception ignored) {
                }
            });
        });
    }

    private String mask(String p) {
        if (p == null || p.isEmpty()) return "";
        if (p.length() < 8) return p;
        return p.substring(0, 3) + "****" + p.substring(p.length() - 4);
    }

    @Override
    public void onLog(String line) {
        String level = "dark";
        if (line.contains("失败") || line.contains("异常") || line.contains("Error")
                || line.contains("拒绝") || line.contains("超时")) {
            level = "red";
        } else if (line.contains("成功") || line.contains("通过") || line.contains("达标")
                || line.contains("完成")) {
            level = "green";
        } else if (line.startsWith("[") || line.contains("尝试")) {
            level = "blue";
        } else if (line.contains("注意") || line.contains("警告") || line.contains("绑定响应")) {
            level = "warn";
        }
        append(level, line);
    }

    /**
     * 跑步页的「操作结果」卡片：每点一个功能按钮，过程和结论直接显示在这里，
     * 不用切到日志页翻。blue 开头视为新一次操作，会清空上一次的内容。
     */
    private void pushResult(String level, String text) {
        if (resultCard == null) return;
        String t = text == null ? "" : text.trim();
        if (t.isEmpty()) return;
        if ("blue".equals(level)) {
            resultLines.clear();
            resultTitle.setText(t.replace(" ...", "").replace("...", "").trim());
            resultTitle.setTextColor(0xFF2A5DB0);
        } else {
            if (!resultLines.isEmpty() && resultLines.get(resultLines.size() - 1).equals(t)) {
                return;   // 同一句连着来（比如令牌失效被多处报），只留一条
            }
            resultLines.add(t);
            if ("red".equals(level)) {
                resultTitle.setTextColor(0xFFB3261E);
            } else if ("green".equals(level) && resultTitle.getCurrentTextColor() != 0xFFB3261E) {
                resultTitle.setTextColor(0xFF1B7F3B);
            }
            while (resultLines.size() > 8) resultLines.remove(0);
        }
        StringBuilder sb = new StringBuilder();
        for (String line : resultLines) {
            if (sb.length() > 0) sb.append('\n');
            sb.append(line);
        }
        resultBody.setText(sb.length() == 0 ? "…" : sb.toString());
        resultCard.setVisibility(View.VISIBLE);
    }

    private void append(String level, String text) {
        ui.post(() -> {
            String stamp = hhmmss.format(new Date());
            int t0 = logBuf.length();
            logBuf.append(stamp).append("  ");
            logBuf.setSpan(new ForegroundColorSpan(0xFFB3AA98), t0, logBuf.length(),
                    Spannable.SPAN_EXCLUSIVE_EXCLUSIVE);
            int t1 = logBuf.length();
            String body = text == null ? "" : text;
            logBuf.append(body).append('\n');
            int color;
            switch (level) {
                case "green": color = 0xFF1B7F3B; break;
                case "red": color = 0xFFB3261E; break;
                case "warn": color = 0xFFA86A00; break;
                case "blue": color = 0xFF2A5DB0; break;
                case "gray": color = 0xFF8C8477; break;
                default: color = 0xFF2C2620; break;
            }
            logBuf.setSpan(new ForegroundColorSpan(color), t1, logBuf.length(),
                    Spannable.SPAN_EXCLUSIVE_EXCLUSIVE);
            pushResult(level, body);
            if ("green".equals(level) && body.trim().startsWith("✓")) {
                logBuf.setSpan(new StyleSpan(Typeface.BOLD), t1, logBuf.length(),
                        Spannable.SPAN_EXCLUSIVE_EXCLUSIVE);
            }
            if (logBuf.length() > 30000) {
                // 丢头保留尾部，并重建 builder，避免残留的 span 位置越界
                int keepFrom = logBuf.length() - 18000;
                logBuf = new SpannableStringBuilder(
                        logBuf.subSequence(keepFrom, logBuf.length()).toString());
            }
            // 传副本：直接把被 mutate 的 builder 交给 TextView 会触发 IndexOutOfBounds
            output.setText(new SpannableStringBuilder(logBuf));
            logScroll.post(() -> logScroll.fullScroll(View.FOCUS_DOWN));
        });
    }

    private void toast(String m) {
        ui.post(() -> Toast.makeText(this, m, Toast.LENGTH_SHORT).show());
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        UiBridge.setListener(null);
        pool.shutdownNow();
    }
}
