# -*- coding: utf-8 -*-
"""按真实 App 样本重建 OBS 上传载荷

真实样本：rrid 1371381919（2026-11-20 19:44:57 北京，南京工程学院，uid 10000001）
对象 run_data/2026112019/00000000-0000-4000-8000-000000000001.json（35717 B）

实测一致性（228 点 / 1121 秒 / 2444.93m）：
- lat/lng 恒 -1.0，坐标在 gLat/gLng，coorType="gcj02"
- 平均间隔 4.94s；首点 totalTime=-1（type=3），次点 0（type=5），第三点 0（type=3），末点 type=6
- totalDis 逐点累加 2444.93m，几何折线 2483.95m（GPS 滤波差 1.6%）
- **bdS ≈ 相邻点几何速度**（2.86/3.31/2.59 vs 几何 2.93/3.15/3.02）
- **avgSpeed ≈ 该点所属 10 秒桶的平均速度**（均值 2.17 vs 桶 2.16）
- **bdD ≈ 几何方位角**（误差中位 6.6°、p90 16.9°），带 GPS 抖动
- speed 是原始 GPS 速度，0~27.2，与 bdS 无固定比例
- radius 3.0~12.25、count 61~80、bdA 12.8~19.89
- **stepsNum 是单脚步数**：每 10 秒均值 13 → 实际步频 ≈ 78×2 = 156 步/分（服务端记 149）
- 10 秒桶距离 5.7~39.7m，均值 21.8m

打卡点（5 个，实测经过顺序 3→2→4→1→5，与下发数组顺序 1,4,5,2,3 不同）：
- **服务端不校验打卡顺序**，只要求轨迹经过每个点，最近距离 0.69~7.10m 全部 isPass=true
- lat/lon 是服务端原始坐标（与 glat/glon 差约 900m），glat/glon 是 gcj02 轨迹坐标
- isFixed=1 的点位4 在 563m 处经过

其余通道：speed_json / step_freq_json / segment_json 都是每 10 秒一条、共用 id(16658+) 与
queueNum；laps_json 每整公里一行 + 末段不足 1km 一行；extension_json 与 runFaceCheck 为空串。
"""
from __future__ import annotations

import base64
import gzip
import json
import math
import math
import random
import time
from typing import Any, Dict, List, Optional, Sequence


def gz_b64(text: str) -> str:
    return base64.b64encode(gzip.compress(text.encode("utf-8"), 6)).decode("ascii")


def _haversine(lat1, lon1, lat2, lon2) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def _bj_time(ms: int) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(ms / 1000.0 + 8 * 3600))


def _bearings(pts: List[Dict[str, Any]]) -> List[float]:
    out = [0.0] * len(pts)
    for i in range(1, len(pts)):
        a, b = pts[i - 1], pts[i]
        la1, lo1 = math.radians(a["lat"]), math.radians(a["lon"])
        la2, lo2 = math.radians(b["lat"]), math.radians(b["lon"])
        y = math.sin(lo2 - lo1) * math.cos(la2)
        x = math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(lo2 - lo1)
        out[i] = (math.degrees(math.atan2(y, x)) + 360.0) % 360.0
    out[0] = out[1] if len(out) > 1 else 0.0
    return out


def build_real_obs(
    points: Sequence[Any],
    start_time_ms: int,
    uid: Any,
    uuid_str: str,
    rrid: Any = "",
    five_points: Optional[Sequence[Any]] = None,
    step_freq: int = 172,
) -> Dict[str, str]:
    """把轨迹点重建成真实 App 的 OBS 载荷（每个值都是 gzip+base64）。"""
    def _get(p, name, default=None):
        if isinstance(p, dict):
            return p.get(name, default)
        return getattr(p, name, default)

    norm: List[Dict[str, Any]] = []
    for p in points:
        norm.append({
            "lat": float(_get(p, "lat")),
            "lon": float(_get(p, "lon", _get(p, "lng"))),
            "time": int(_get(p, "time", start_time_ms)),
            "speed": float(_get(p, "speed", 2.5) or 2.5),
            "seg": _get(p, "seg", None),
        })
    if not norm:
        raise ValueError("points 不能为空")

    n = len(norm)
    flag = int(start_time_ms) - 762
    rnd = random.Random(uuid_str)
    bearings = _bearings(norm)

    # ---- 第一遍：逐点时间/累计距离/几何速度 ----
    elapsed: List[int] = []
    cum: List[float] = []
    geo_v: List[float] = []
    dist_prev = 0.0
    for i, p in enumerate(norm):
        if i == 0:
            elapsed.append(-1)
            cum.append(0.0)
            geo_v.append(0.14)
            continue
        seg = p["seg"]
        if not seg:
            q = norm[i - 1]
            seg = _haversine(q["lat"], q["lon"], p["lat"], p["lon"])
        dist_prev += float(seg)
        dt = max(1.0, (p["time"] - norm[i - 1]["time"]) / 1000.0)
        # 真实样本前三点（type 3/5/3）都在 0 秒且 totalDis=0，GPS 刚锁定
        t_rel = 0 if i <= 2 else int(round((p["time"] - start_time_ms) / 1000.0))
        elapsed.append(t_rel)
        cum.append(0.0 if i <= 2 else dist_prev)
        geo_v.append(round(float(seg) / dt, 2))

    total_dis = cum[-1]
    total_time = max(1, int(elapsed[-1]))

    # ---- 10 秒桶：距离合计与平均速度 ----
    bucket_n = max(1, total_time // 10)
    bucket_dis = [0.0] * bucket_n
    bucket_steps = [0] * bucket_n
    for i in range(1, n):
        b = min(bucket_n - 1, max(0, elapsed[i] // 10))
        if i > 0:
            bucket_dis[b] += cum[i] - cum[i - 1]
    # 按时间在累计距离上插值重算桶距离：前三点距离为 0 时首桶也不会变成 0
    def _cum_at(t):
        if t <= 0:
            return 0.0
        for k in range(1, len(elapsed)):
            if elapsed[k] >= t:
                t0, t1 = elapsed[k - 1], elapsed[k]
                if t1 == t0:
                    return cum[k]
                r = (t - t0) / float(t1 - t0)
                return cum[k - 1] + (cum[k] - cum[k - 1]) * r
        return cum[-1]

    bucket_dis = [_cum_at(min((i + 1) * 10, total_time)) - _cum_at(i * 10)
                  for i in range(bucket_n)]
    # GPS 每 10 秒的定位抖动：真实样本桶距离 5.7~39.7m（均值 21.8），
    # 这里给每桶一个 0.55~1.55 的扰动再归一化，还原那种忽快忽慢的手感
    # 真实配速曲线是「在目标配速上下小幅度漂移」的平滑线：
    # 用随机游走（步长 ±5%，限幅 0.82~1.18）叠一条慢波，再给起跑/收尾降速，
    # 这样图上不会出现 0'03"~28'00" 那种锯齿。
    _w = []
    _level = 1.0
    for i in range(bucket_n):
        _level += random.uniform(-0.035, 0.035)
        _level = max(0.82, min(1.18, _level))
        _wave = 1.0 + 0.045 * math.sin(i / 6.5) + 0.02 * math.sin(i / 2.1)
        _ramp = 1.0
        if i == 0:
            _ramp = 0.80
        elif i == 1:
            _ramp = 0.93
        if i >= bucket_n - 2:
            _ramp = 0.62
        elif i >= bucket_n - 4:
            _ramp = 0.85
        _w.append(_level * _wave * _ramp)
    if bucket_n >= 20:
        _pause = rnd.randint(int(bucket_n * 0.35), max(int(bucket_n * 0.35) + 1, int(bucket_n * 0.7)))
        for _k in range(_pause, min(bucket_n - 3, _pause + rnd.randint(1, 2))):
            _w[_k] *= 0.74
    _jsum = sum(_w) or 1.0
    _total = sum(bucket_dis)
    bucket_dis = [_total * j / _jsum for j in _w]
    ssum = sum(bucket_dis)
    if ssum > 0 and total_dis > 0:
        k = total_dis / ssum
        bucket_dis = [d * k for d in bucket_dis]
    # 真实 stepsNum 是单脚步数：每 10 秒约 步频/12
    # 每 10 秒单脚步数：真人步频随地形/疲劳起伏（±12%），不是恒定值
    # stepsNum 是「每 10 秒双脚步数」，App 用 stepsNum*6 还原步频：
    # 12.8 会被显示成 74 步/分（假），25 才是 150 步/分
    per_bucket_steps = step_freq / 6.0
    # 步频跟着速度走：这一桶跑得快，步频就高（真人如此），再叠一点疲劳漂移。
    # 最后按均值归一化，保证平均步频仍等于报文里的 avgStepFreq。
    _avg_v = (sum(bucket_dis) / float(bucket_n) / 10.0) or 1.0
    _raw_cad = []
    _drift = 1.0
    for i in range(bucket_n):
        _drift = max(0.95, min(1.05, _drift + random.uniform(-0.012, 0.012)))
        _v = (bucket_dis[i] / 10.0) or 1e-6
        _raw_cad.append(((_v / _avg_v) ** 0.55) * _drift)
    _mean_raw = (sum(_raw_cad) / float(bucket_n)) or 1.0
    for i in range(bucket_n):
        _cad = max(0.55, min(1.55, _raw_cad[i] / _mean_raw))
        bucket_steps[i] = max(1, int(round(per_bucket_steps * _cad)))
    bucket_avg = [d / 10.0 for d in bucket_dis]

    # ---- 海拔：低频地形起伏 + 微小抖动（逐点纯随机在 App 上是锯齿，像假数据）----
    _alt0 = 17.5 + rnd.random() * 3.0
    _alt_ph = rnd.random() * 6.283
    _alt_rows: List[float] = []
    for _i in range(n):
        _u = _i / float(max(1, n - 1))
        _h = (_alt0
              + 3.0 * math.sin(_u * 2.0 * math.pi * 1.4 + _alt_ph)
              + 1.5 * math.sin(_u * 2.0 * math.pi * 3.3 + 0.9)
              + rnd.gauss(0.0, 0.16))
        if _alt_rows:
            _d = _h - _alt_rows[-1]
            if _d > 0.45:
                _h = _alt_rows[-1] + 0.45
            elif _d < -0.45:
                _h = _alt_rows[-1] - 0.45
        _alt_rows.append(round(_h, 2))

    # ---- bdS 偏差也走随机游走，避免相邻点速度忽高忽低 ----
    _bds_dev = [0.0] * n
    _dev = 0.0
    for _i in range(n):
        _dev = max(-0.35, min(0.35, _dev + rnd.uniform(-0.05, 0.05)))
        _bds_dev[_i] = _dev

    # ---- 第二遍：生成定位点 ----
    loc_rows: List[Dict[str, Any]] = []
    for i, p in enumerate(norm):
        if i == 0:
            ptype = 3
        elif i == 1:
            ptype = 5
        elif i == 2:
            ptype = 3
        elif i == n - 1:
            ptype = 6
        elif i % 41 == 0:
            ptype = 1
        elif i % 67 == 0:
            ptype = 2
        else:
            ptype = 0

        b = min(bucket_n - 1, max(0, elapsed[i] // 10))
        loc_rows.append({
            "avgSpeed": round(bucket_avg[b], 2),
            "bdA": _alt_rows[i],
            "bdD": round((bearings[i] + rnd.uniform(-8.8, 8.8)) % 360.0, 2),
            "bdG": 1,
            "bdS": round(max(0.0, geo_v[i] + _bds_dev[i]), 2),
            "coorType": "gcj02",
            "count": rnd.randint(61, 80),
            "dtr": 0.0,
            "flag": flag,
            "gLat": round(p["lat"], 15),
            "gLng": round(p["lon"], 15),
            "gainTime": _bj_time(p["time"]),
            "id": 36987 + i,
            "lat": -1.0,
            "lng": -1.0,
            "locType": 1,
            "locationId": "",
            "queueNum": b,
            "radius": round(3.0 + rnd.random() * 9.2, 7),
            # speed 是「配速（分/公里）」，不是 m/s：
            # 实测真实样本 mean=8.91 p50=9.34 max=27.23，与该次 7.64 分/km 同量级。
            # 之前这里填的是 m/s（约 2.4），App 的红线就被画到 1'~3' 上去了。
            "speed": round(min(27.2, max(0.0, 16.6667 / max(0.62, geo_v[i])
                                              * rnd.uniform(0.92, 1.12)
                                              + rnd.gauss(0.0, 0.25))), 2),
            "state": 1,
            "stepDistance": 0.0,
            "totalDis": round(cum[i], 8),
            "totalTime": elapsed[i],
            "type": ptype,
            "validDis": round(cum[i], 8),
            "validTime": elapsed[i],
        })

    # ---- 三通道（每 10 秒一条，共用 id / queueNum）----
    speed_rows: List[Dict[str, Any]] = []
    step_rows: List[Dict[str, Any]] = []
    seg_rows: List[Dict[str, Any]] = []
    id_base = 16658
    cursor = int(start_time_ms + 10 * 1000 - 590)
    for i in range(bucket_n):
        b0 = cursor
        b1 = b0 + 10000 + rnd.randint(-30, 30)
        cursor = b1
        d = round(bucket_dis[i], 8)
        steps = bucket_steps[i]
        speed_rows.append({
            "beginTime": b0, "distance": d, "endTime": b1,
            "flag": flag, "id": id_base + i, "queueNum": i, "state": 0,
        })
        step_rows.append({
            "avgDiff": 0.0, "beginTime": b0, "endTime": b1, "flag": flag,
            "id": id_base + i, "maxDiff": 0.0, "minDiff": 1000.0,
            "queueNum": i, "state": 0, "stepsNum": steps,
        })
        seg_rows.append({
            "avgSpeed": round(max(0.0, d / 10.0), 6),      # 本桶平均速度 m/s
            "avgStep": steps,
            "distance": d, "endTime": b1, "flag": flag,
            "id": 7890 + i, "intervalStepModel": 1,
            "originAvgStep": int(step_freq),
            "speedStandard": 900, "startTime": b0, "state": 0,
        })

    # ---- 整公里分段（含末段不足 1km）----
    lap_rows: List[Dict[str, Any]] = []
    total_steps = int(round(step_freq * total_time / 60.0))
    full = int(total_dis // 1000)
    marks = [1000.0 * (i + 1) for i in range(full)]
    if total_dis - full * 1000 > 1.0 or not marks:
        marks.append(total_dis)
    # 每公里的用时按轨迹的真实时间插值，而不是按距离等比切分：
    # 真人每公里配速有差异（实测样本 5'27" / 5'30" / 5'48"），等比切分会让每公里完全一样。
    def _time_at_dist(target):
        prev = loc_rows[0]
        for row in loc_rows[1:]:
            if row["totalDis"] >= target:
                d0, d1 = prev["totalDis"], row["totalDis"]
                t0, t1 = prev["totalTime"], row["totalTime"]
                if d1 <= d0:
                    return int(t1)
                return int(round(t0 + (t1 - t0) * (target - d0) / (d1 - d0)))
            prev = row
        return int(loc_rows[-1]["totalTime"])

    prev_dis, prev_t = 0.0, 0
    for i, m in enumerate(marks):
        lap_dis = m - prev_dis
        lap_t = max(1, _time_at_dist(m) - prev_t)
        lap_steps = max(1, int(round(step_freq * lap_t / 60.0 * rnd.uniform(0.985, 1.015))))
        lap_rows.append({
            "avgCadence": round(lap_steps / lap_t * 60.0, 10),
            "avgPace": round(lap_t / 60.0 / max(1e-9, lap_dis / 1000.0), 10),
            "avgStride": round(lap_dis / lap_steps * 100.0, 10),
            "cumulativeDuration": prev_t + lap_t,
            "distance": round(lap_dis, 8),
            "duration": lap_t,
            "elevationGain": round(6.8 + rnd.random() * 16.0, 2),
            "endAltAbs": round(13.8 + rnd.random() * 2.2, 2),
            "endAltRel": round(-6.0 + rnd.random() * 2.0, 2),
            "flag": flag, "id": 122 + i,
            "isFullLap": lap_dis >= 999.9,
            "lapIndex": i + 1, "step": lap_steps,
        })
        prev_dis, prev_t = m, prev_t + lap_t

    # ---- 打卡点（lat/lon 用服务端原值，glat/glon 用轨迹坐标）----
    five_rows: List[Dict[str, Any]] = []
    for f in (five_points or []):
        raw = getattr(f, "raw", None) or {}
        glat = float(getattr(f, "lat", 0.0))
        glon = float(getattr(f, "lon", 0.0))
        olat = float(raw.get("lat", glat)) if raw else glat
        olon = float(raw.get("lon", glon)) if raw else glon
        five_rows.append({
            "flag": flag,
            "glat": round(glat, 6),
            "glon": round(glon, 6),
            "id": 391 + len(five_rows),
            "isFixed": int(raw.get("isFixed", getattr(f, "isFixed", 0)) or 0),
            "isPass": bool(getattr(f, "isPass", True)),
            "lat": round(olat, 6),
            "lon": round(olon, 6),
            "pointName": getattr(f, "pointName", "") or raw.get("pointName", ""),
            "position": 999,
            "state": 0,
        })

    all_loc = json.dumps(loc_rows, ensure_ascii=False, separators=(",", ":"))
    run_data = json.dumps({"allLocJson": all_loc, "useZip": False}, ensure_ascii=False)

    return {
        "uid": gz_b64(str(uid)),
        "run_data": gz_b64(run_data),
        "step_freq_json": gz_b64(json.dumps(step_rows, ensure_ascii=False, separators=(",", ":"))),
        "extension_json": gz_b64(""),
        "speed_json": gz_b64(json.dumps(speed_rows, ensure_ascii=False, separators=(",", ":"))),
        "runFaceCheck": gz_b64(""),
        "laps_json": gz_b64(json.dumps(lap_rows, ensure_ascii=False, separators=(",", ":"))),
        "uuid": gz_b64(uuid_str),
        "rrid": gz_b64(str(rrid) if rrid else ""),
        "segment_json": gz_b64(json.dumps(seg_rows, ensure_ascii=False, separators=(",", ":"))),
        "fixed_point_json": gz_b64(json.dumps(
            {"fivePointJson": json.dumps(five_rows, ensure_ascii=False, separators=(",", ":"))},
            ensure_ascii=False)),
    }
