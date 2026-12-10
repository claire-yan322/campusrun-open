<h1 align="center">CampusRun · 校园跑</h1>

<p align="center">
  <strong>一套 Python 协议实现，连接桌面命令行与 Android 应用。</strong><br>
  读取校园跑规则，预览配速方案，离线分析轨迹与报文。
</p>

<p align="center">
  <a href="https://github.com/claire-yan322/campusrun-open/archive/refs/heads/main.zip"><strong>下载源码 ZIP</strong></a>　·　<a href="#下载与安装">安装位置</a>　·　
  <a href="#功能对照">功能对照</a>　·　
  <a href="docs/architecture.md">协议架构</a>　·　
  <a href="docs/building.md">构建指南</a>　·　
  <a href="docs/disclaimer.md">使用边界</a>
</p>

## 下载与安装

[下载最新版源码 ZIP](https://github.com/claire-yan322/campusrun-open/archive/refs/heads/main.zip) 后解压，打开包含 `requirements.txt`、`src` 和 `android` 的文件夹。下文称它为项目根目录。

| 平台 | 安装位置与入口 |
| :--- | :--- |
| Windows | 建议把解压后的项目文件夹改名为 `CampusRun`，放到 `D:\CampusRun`。在该目录打开 PowerShell，按下方步骤启动 `src\cli.py`。 |
| macOS / Linux | 可放到 `~/CampusRun`，在该目录打开终端，使用 `python3` 运行下方命令。 |
| Android | ZIP 内提供源码。按下方「Android 调试版构建」生成 `android/app/build/outputs/apk/debug/app-debug.apk`，再将 APK 传到手机的「下载」文件夹，点击安装。 |

## 快速开始

CampusRun 基于「运动世界校园」7.3.92 的 HTTP 协议实现。首次体验可以从本地方案预览开始，查看距离、用时、配速和步频之间的关系。

> [!IMPORTANT]
> 本项目仅供协议研究与学习。联网前请确认学校允许相关操作，并且只使用本人的账号。请勿代跑、交易或上传个人凭据。

### 在桌面预览跑步方案

准备好 **Python 3.11 或 3.12**，在仓库根目录运行以下命令。

```bash
python -m pip install -r requirements.txt
python src/cli.py --plan -g 女 --pace-min 8
```

示例按女子组生成方案，每公里配速在 8 分 00 秒到 8 分 59 秒之间。`--plan` 只预览方案。首次运行且没有账号配置时，程序会使用本地默认规则。已有登录信息时，程序可能联网读取学校规则。

<details>
<summary><strong>桌面交互菜单与账号登录</strong></summary>

登录组件需要 Node.js 18+、Playwright 和 Chrome 或 Edge。在仓库根目录安装依赖、获取前端资源，再启动交互菜单。

```bash
npm install --prefix src/login --no-save playwright
python tools/fetch_gt4.py
python src/cli.py --mask
```

`--mask` 会隐藏输入的密码。首次登录后，程序会在本地缓存会话。可在菜单中查看规则、点位、历史记录或切换账号。

```bash
python src/cli.py --rules --history
python src/cli.py --help
```

终端出现对齐问题时，可加上 `--plain` 切换到纯文本界面。

</details>

<details>
<summary><strong>Android 调试版构建</strong></summary>

安装 JDK 17、Android SDK 34 和 Gradle 8.7，配置好 `JAVA_HOME` 和 `ANDROID_HOME`，在仓库根目录运行：

```bash
gradle -p android assembleDebug
```

生成的 APK 位于 `android/app/build/outputs/apk/debug/app-debug.apk`。应用通过 Chaquopy 内嵌 Python 3.11，提供跑步、记录、账号和日志四个页签。环境配置和打包细节见[构建指南](docs/building.md)。

</details>

## 功能对照

| 功能 | 桌面 CLI | Android |
| :--- | :---: | :---: |
| 账号登录、会话缓存与多账号切换 | ✓ | ✓ |
| 查询里程、配速、步频、时段和电子围栏 | ✓ | ✓ |
| 获取计分跑必经点位 | ✓ | ✓ |
| 按组别生成方案并校验运动指标 | ✓ | ✓ |
| 计分跑与自由跑 | ✓ | ✓ |
| 查看历史记录和当日名额 | ✓ | ✓ |
| 离线模拟轨迹与完整报文 | ✓ | — |

## 从规则到记录

一次跑步记录会经过时钟对齐、规则查询、点位获取、轨迹合成、上传与结算。计分跑使用学校下发的必经点位，结算后客户端会回查记录状态。

| 想了解什么 | 从哪里开始 |
| :--- | :--- |
| 桌面与 Android 如何共用协议层 | [架构与时序](docs/architecture.md) · [桌面入口](src/cli.py) · [Android 源码](android/app/src/main/) |
| 里程、配速和步频如何互相校验 | [方案生成](src/running/plan.py) · [一致性检查](src/running/consistency.py) |
| 如何解读轨迹采样和海拔变化 | [模拟参数](docs/simulation.md) · [离线工具](tools/) |
| 记录中的字段和单位代表什么 | [数据格式](docs/data-format.md) · [报文组装](src/running/builder.py) |

<details>
<summary><strong>示例路线与坐标系</strong></summary>

[`tools/route_road.json`](tools/route_road.json) 是一条包含校园道路和操场的示例路线。可用 [make_route.py](tools/make_route.py) 生成其他路线，支持围栏描边、标准跑道和圆形路线。

客户端使用 **GCJ-02** 坐标。导入 WGS-84 数据时，请先统一坐标系，避免轨迹整体偏移。路线文件按 `[纬度, 经度]` 存放点位。

</details>

<details>
<summary><strong>轨迹采样与字段单位</strong></summary>

下表记录了项目开发时的样本对比。具体数值会随路线与配速变化。

| 指标 | 设备样本 | 模拟样本 |
| :--- | :--- | :--- |
| 到必经点的最近距离 | 0.7–7.1 m | 1.0–2.0 m |
| 相邻采样间隔 | 4.94 s | 4.9 s |
| 每 10 秒距离 | 5.7–39.7 m | 11–21 m |
| 步频 | 146–160 步/分 | 随速度变化 |
| 步幅 | 0.70–0.75 m | 0.70–0.72 m |
| 海拔 | 16–26 m | 相邻变化 ≤ 0.45 m |

轨迹点中的 `speed` 表示配速，单位为分/公里。海拔字段为 `bdA`。每公里配速由采样点的时间和累计距离插值得出。

</details>

<details>
<summary><strong>账号限制与常见提示</strong></summary>

| 现象 | 说明 |
| :--- | :--- |
| 换设备后暂时无法登录 | 项目测试时观察到约 1 小时的单设备限制。 |
| 返回 `11016` | 请核对学校规定的跑步时段。 |
| 当日计分跑名额已用 | 客户端会先查询当天的记录，实际名额以学校规则为准。 |
| 返回 `11519` | 记录已过期。客户端仅支持查询历史记录。 |
| 桌面登录组件加载失败 | 检查 Node.js、Playwright、浏览器和本地前端资源是否齐全。 |

</details>

## 开发与测试

从仓库根目录执行语法检查，再进入 `src` 运行单元测试。测试覆盖轨迹长度与时间戳、点位匹配、报文字段、OBS 通道和历史记录解析。

```bash
python tools/check_syntax.py --ver 3.11
cd src
python -m pytest -q
```

Android 端使用 Python 3.11。修改共用模块后，请将对应文件同步到 [Android 的 Python 目录](android/app/src/main/python/)，并按[贡献指南](CONTRIBUTING.md)检查提交内容。

---

本项目用于学习 HTTP 协议、签名算法与移动端逆向。使用者自行承担记录无效、账号受限及违反校规等后果。详见[免责声明](docs/disclaimer.md)。

<p align="center">
  <a href="LICENSE">MIT License</a>　·　
  <a href="CONTRIBUTING.md">参与贡献</a>　·　
  <a href="#快速开始">返回快速开始 ↑</a>
</p>
