# 架构与协议时序

## 分层

```
cli.py / android bridge.py        外壳：菜单、参数、结果渲染
        │
running/client.py                 编排：五阶段时序
        ├── policy/client.py      规则、围栏、点位
        ├── running/builder.py    报文与 OBS 通道组装
        ├── running/consistency.py 轨迹合成与一致性校验
        ├── running/obs_real.py   OBS 十一通道（真机结构）
        └── core/client.py        传输、重试、时钟对齐
```

`core/client.py` 是唯一出口。它手里有两件东西：`BaseNetSecClient`（带签名的请求）和
`TelemetryClient`（曝光/遥测）。**注意传参方向**：`get_cheat_blacklist()` 这类方法要传
`BaseNetSecClient`，早期版本误传了 `TelemetryClient`，导致四个接口全崩。

## 五阶段时序

| # | 动作 | 端点 | 说明 |
|---|---|---|---|
| 1 | 时钟对齐 | — | 服务端按 GMT+8 校验 `startTime/stopTime` |
| 2 | 上报曝光 | `/api/.../pv`、`page` | 模拟正常打开 App 的广告曝光 |
| 3 | 取规则 | policy 接口 | 返回里程/配速/步频/时段/围栏 |
| 4 | 取点位（计分跑） | `/api/v560/get/1/distance/{m}` | 锚点取围栏首点的 **GCJ 坐标** |
| 5 | 合成轨迹 | — | 见 [simulation.md](simulation.md) |
| 6 | 上传轨迹 | `/api/obs/temporary/url` → 预签名 PUT | gzip + base64，key 按**北京时间**分目录 |
| 7 | 结算 | `/api/v70260/runnings/save/record` | 31 字段报文 + 双签 |
| 8 | 回查 | `get_one_record` | 确认 `status` 与判定明细 |

任何一步的 `IncompleteRead` / `RemoteDisconnected` 都会让整条链路重来，
所以 `core/client.py` 对 13 类网络异常做了最多 4 次退避重试。

## 签名链

```
compute_sport_signature(fields)   # 业务签名
compute_original_sign(fields)     # 原始签名
```

两条签名用同一份字段 map，因此**字段序列化必须与报文完全一致**：

- `totalDis`、`speed` 必须是**整数**；
- `speed` 的单位是**配速（分/公里）× 1000**，不是 m/s（真实 App 送 `24460`，服务端存 `24.46`）；
- 任何一处多带小数点 → `code=10501 验证签名失败`。

## 轨迹上传（OBS）

`obs_real.build_real_obs()` 生成 11 个通道，每个通道各自 gzip + base64：

```
run_data      allLocJson（采样点数组）        ← App 画地图就靠这一栏
segment_json  每 10 秒一桶：距离/时长/步数/速度
speed_json    配速序列
step_freq_json 步频序列
laps_json     每公里分段（含 isFullLap）
extension_json / runFaceCheck / fixed_point_json / ...
```

object key 形如 `run_data/{yyyyMMddHH}/{uuid}.json`，**小时必须按北京时间**。
用本机时区拼 key 会让手机端 404，表现就是「记录有了但地图上没线」。

## 坐标系

| 来源 | 坐标系 | 说明 |
|---|---|---|
| OSM / Google / GPS | WGS84 | |
| 高德 / 本 App 围栏与点位 | GCJ-02 | 同一点两者相差约 **533 m** |

拿地图软件量出来的坐标直接填进去，会整条轨迹飘出校界。程序里统一用 `wgs2gcj()` 转换，
围栏与点位优先取 `glat/glon`（GCJ），`lat/lon` 保留服务端原始值。

## 错误码

| 码 | 含义 | 处理 |
|---|---|---|
| `10000` | 成功 | |
| `-1` | 传输层失败（`IncompleteRead` 等） | 退避重试 |
| `10121` | 该账号已在其他设备登录 | 等 1 小时窗口或让对方退出 |
| `10175` | 账号或密码错（会扣尝试次数） | 不要连试，5 次锁 1 小时 |
| `-10000` | 账号保护倒计时中 | 等满一小时 |
| `11016/11017/11018` | 不在有效跑步时间内 | 换时段，名额未消耗 |
| `11519` | 数据已过期 | 只能补刚跑完的窗口 |
| `10501` | 验证签名失败 | 检查字段类型是否为整数 |
| `401` / `Unauthorized` | 令牌失效 | 重新登录一次 |

## 服务端没有的接口（穷举验证过）

- 退出登录：12 个候选端点全部 404 → 单设备锁只能等静默过期。
- 删除记录：8 个候选全部 404。
- 修改记录：8 个候选全部 404。
- 强制登录 / 覆盖登录字段：8 种全返回 `10175`，且每次都消耗尝试次数。

也就是说：**成绩一旦提交就只能接受**，程序侧不需要（也无法）准备「删掉重来」的路径。
