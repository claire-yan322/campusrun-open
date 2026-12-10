# 数据格式

## 结算报文（31 字段）

`running/builder.py :: build_submission_payload()` 返回三元组 `(save, obs, object_key)`。

| 字段 | 类型 | 说明 |
|---|---|---|
| `address` | str | 逆地理地址文案 |
| `avgPower` | int | 平均功率（瓦） |
| `avgStepFreq` | int | 平均步频（步/分），App 总览直接显示这个 |
| `calorie` | int | 卡路里 |
| `complete` | bool | 是否完整结束 |
| `faceCheck` | int | 人脸抽检标记 |
| `policy` | — | 政策字段（透传） |
| `selDistance` | int | 选择的目标距离 |
| `selRunTime` | int | 选择的时长 |
| `selectedUnid` | str | 学校编号 |
| `speed` | **int** | 配速（分/km）× 1000 |
| `sportType` | int | `1` 计分跑 / `6` 自由跑 |
| `startTime` / `stopTime` | int | 毫秒时间戳（GMT+8） |
| `status` | int | **必须 0**，见下 |
| `totalDis` | **int** | 总距离（米），浮点会签名失败 |
| `totalSteps` | int | 总步数 |
| `totalTime` | int | 总时长（秒） |
| `uid` / `uuid` | — | 用户与本次记录号 |
| `unCompleteReason` | int | 未完成原因 |
| `validDis` / `validTime` | int | 有效距离/时间 |
| ... | | 另 10 个字段为透传或固定值 |

### `status` 是个坑

仓库早期把 `status` 硬编码成 `1`，服务端**不校验、直接入库**，于是每条记录都带
「数据异常」标记，App 显示「检测到跑步数据异常，本次成绩无效」。

对照真实 App 提交的历史记录，`status` 恒为 `0`。改回 0 后判定文案变成
「太棒了，恭喜您完成了跑步，成功挑战了自己！」。

## OBS 通道（`run_data` 里的采样点）

每个点 27 个字段，核心几个：

| 字段 | 语义 | 单位 |
|---|---|---|
| `lat` / `lng` | 原始坐标 | 度 |
| `gLat` / `gLng` | GCJ-02 坐标 | 度 |
| `speed` | **配速** | 分/公里 |
| `bdS` | 瞬时速度 | m/s |
| `avgSpeed` | 该 10 秒桶平均速度 | m/s |
| `bdD` | 方位角 | 度 |
| `bdA` | **海拔**（App 就是这么画的） | 米 |
| `radius` | GPS 精度半径 | 米 |
| `count` | 可见卫星数 | 颗 |
| `totalTime` | 累计时长；首三点 `-1/0/0` | 秒 |
| `totalDis` | 累计距离；首三点为 0 | 米 |
| `type` | 点类型（3 起跑 / 5 / 6 结束 / 1、2 偶发） | — |
| `queueNum` | 所属 10 秒桶序号 | — |
| `stepsNum` | 该 10 秒**步数**（App ×6 得步频） | 步 |

真实样本统计（228 点 / 1121 s / 2444.9 m）：

```
speed     min=0.00  p50=9.34  mean=8.91  max=27.23   ← 分/公里
bdS       min=0.14  p50=1.76  mean=2.04  max=3.50    ← m/s
avgSpeed  min=0.00  p50=1.78  mean=2.17  max=4.36    ← m/s
该次实际配速 = 1121/60 ÷ 2.4449 = 7.64 分/km
```

## 点位（计分跑）

服务端按「围栏首点 + 本次距离」实时下发，不是预先配置：

```json
{
  "pointsResModels": [
    {"pointId": 391, "pointName": "点位1", "lat": ..., "lon": ...,
     "glat": ..., "glon": ..., "isFixed": 0}
  ]
}
```

- `isFixed=1` 是**必经点**，必须经过；
- 相邻间距由服务端决定，实测一圈 350~480 m；
- 打卡容差很宽：实测轨迹离点位最近 7.10 m 仍判 `isPass=true`，程序按 1~2 m 擦边通过；
- **经过顺序无约束**：实测经过顺序与下发数组顺序完全不同，仍判达标。

## 历史记录

`/api/.../runnings/records` 的正常返回是 `{"data":{"records":[...]}}`，
但线上也曾直接返回**裸数组**，程序侧统一用 `_records()` 兼容四种形状：

```
list
{"data": [...]}
{"data": {"records": [...]}}
{"records": [...]}
```

令牌失效时返回 `{"status":401, "error":"Unauthorized", "message":"token有误..."}`
—— 这是正常 HTTP 200 + 错误体，不会抛异常，必须显式判断（见 `bridge._auth_error`）。
