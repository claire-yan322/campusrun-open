# 构建

## 桌面端

### 直接运行

```bash
python -m pip install -r requirements.txt
npm install --prefix src/login --no-save playwright
python tools/fetch_gt4.py
python src/cli.py --mask
```

桌面登录需要**滑块识别组件**：`src/login/captcha.py` 会调用 Node.js 跑
`src/login/geetest_solver.js`，再由它驱动本机 Chrome/Edge 打开极验页面。

```bash
node --version          # 需要 18+
# 浏览器会自动探测，也可以用环境变量指定
export CHROMIUM_PATH="/path/to/chrome"
export GEETEST_SOLVER="/path/to/geetest_solver.js"
```

极验的 `gt4.js` 是官方 SDK，由上面的下载脚本获取。如需重新下载，请在仓库根目录执行：

```bash
python tools/fetch_gt4.py     # 下载到 src/login/assets/
```

### 打包成 exe

```bash
python -m pip install pyinstaller
python -m PyInstaller --noconfirm --clean --name campusrun --onedir --console \
    --hidden-import requests --hidden-import urllib3 src/cli.py
```

用 `--onedir` 不用 `--onefile`：onefile 每次启动要把 34 MB 解压到临时目录，冷启动 4~6 秒。

发布目录需要带上：

```
campusrun.exe
_internal/
login/            geetest_solver.js + assets/ + node_modules/
bin/node.exe      （可选：把 node 一起分发，用户就不用另装）
route_road.json
```

`src/login/captcha.py` 的 `_runtime_roots()` 在 `sys.frozen` 时会优先找 exe 同目录，
所以 `login/` 和 `bin/node.exe` 放对位置即可。

## Android

### 环境

| 组件 | 版本 |
|---|---|
| JDK | 17 |
| Android SDK | platform 34 + build-tools 34.0.0 |
| Gradle | 8.7（使用本机安装的 gradle 命令） |
| AGP | 8.5.2 |
| Chaquopy | 16.0.0（内嵌 Python 3.11） |

```bash
export JAVA_HOME=/path/to/jdk-17
export ANDROID_HOME=/path/to/android-sdk
export GRADLE_USER_HOME=/path/to/gradle-home
gradle -p android assembleDebug --no-daemon
```

Android SDK 许可要先接受，否则构建会停在 `License for package ... not accepted`：

```bash
yes | $ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager --licenses
```

### Python 侧的注意事项

**Python 3.11，不是 3.13。** 两条具体限制：

1. f-string 不能嵌套同类引号（PEP 701 是 3.12 才有）：
   ```python
   f"配速={d["speed"]}"        # SyntaxError on 3.11
   f"配速={d['speed']}"        # 正确
   ```
2. 文件不能带 UTF-8 BOM，否则 `ast.parse` 报 `invalid non-printable character U+FEFF`。

提交前建议逐文件校验：

```bash
python - <<'PY'
import ast, pathlib
for p in pathlib.Path("android/app/src/main/python").rglob("*.py"):
    src = p.read_bytes()
    assert not src.startswith(b"\xef\xbb\xbf"), p
    ast.parse(src.decode("utf-8"), str(p), feature_version=(3, 11))
print("ok")
PY
```

### 滑块为什么能在 App 里过

极验会校验事件的 `isTrusted`，纯 JS `dispatchEvent` 一定被判为机器。Android 侧做法是：

1. 隐藏 WebView 加载 `assets/slider.html`（内嵌 `gt4.js`，`product: 'bind'`）；
2. 页面里的 `measure()` 用背景图梯度二值化 + 切片边界匹配算出缺口距离；
3. Java 侧用 `webView.dispatchTouchEvent(MotionEvent.obtain(...))` 注入
   DOWN → MOVE×26~40 → UP，这是**可信事件**；
4. 轨迹用 `1-(1-t)^2.2` 缓出 + 纵向 ±1.5 px 抖动 + 每 9 步停 40~100 ms。

首次失败率不低（极验 `onFail: failCount:1` 很常见），页面内会自动重试。

### 双击崩溃排查

如果装完打开就闪退，先看 `logs/` 下的 `crash-*.log`，或者从启动图标进 `诊断台`
（`SafeActivity`）—— 它不加载主界面布局，只显示 Python 环境与日志，用来区分
「布局挂」和「Python 挂了」。

`activity_main.xml` 里每个 View 都必须写 `layout_width` / `layout_height`，
漏一个就是 `InflateException: You must supply a layout_width attribute`。

## 交叉编译注意

桌面端与 Android 端共用 `src/` 下的同一套 Python。改动后同步：

```bash
# 只同步 8 个包，bridge.py / App 专属文件不要覆盖
for pkg in ads core history policy profile running telemetry login; do
  cp -r src/$pkg android/app/src/main/python/
done
```

同步完校验两边 md5 一致，再构建 APK —— 否则会出现「桌面修好了、手机还是旧逻辑」。
