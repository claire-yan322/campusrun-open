# -*- coding: utf-8 -*-
"""离线模拟一次提交：不联网、不写盘、不做任何真实请求。

用途：在真跑之前把 save/record 报文与 OBS 11 通道完整跑一遍，
和真实样本（rrid 1371381919，2444m/1121s/228 点）逐项对照。
"""
from __future__ import annotations

import base64
import gzip
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "src", "7.3.92"))

from running.builder import RunningTrackBuilder
from running.models import FivePoint


def hav(a, b, c, d):
    r = 6371000.0
    p1, p2 = math.radians(a), math.radians(c)
    dp, dl = p2 - p1, math.radians(d - b)
    x = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(x)))


def ungz(v):
    return gzip.decompress(base64.b64decode(v)).decode("utf-8")


def run_sim(mode: int, distance: int, seconds: int, step_freq: int, checkpoints=None):
    start = 1380013800180
    builder = RunningTrackBuilder(uid=10000002, unid=123401, sport_type=mode,
                                  uuid_str="00000000-0000-4000-8000-000000000003")
    cps = checkpoints or []
    pts, five = builder.generate_track_around_points(
        center_lat=31.921118, center_lng=118.888210, checkpoints=cps,
        total_distance_m=distance, total_time_sec=seconds, start_time_ms=start)
    total_steps = int(step_freq * seconds / 60.0)
    save, obs, key = builder.build_submission_payload(
        total_distance_m=distance, total_time_sec=seconds, total_steps=total_steps,
        start_time_ms=start, stop_time_ms=start + seconds * 1000,
        gps_points=pts, five_points=five, sel_distance_m=distance,
        sel_run_time_s=0, run_area_id=-1, policy=1)

    loc = json.loads(json.loads(ungz(obs["run_data"]))["allLocJson"])
    sp = json.loads(ungz(obs["speed_json"]))
    sf = json.loads(ungz(obs["step_freq_json"]))
    sg = json.loads(ungz(obs["segment_json"]))
    laps = json.loads(ungz(obs["laps_json"]))
    fp = json.loads(json.loads(ungz(obs["fixed_point_json"]))["fivePointJson"])

    geo = sum(hav(loc[i]["gLat"], loc[i]["gLng"], loc[i + 1]["gLat"], loc[i + 1]["gLng"])
              for i in range(len(loc) - 1))
    dts = [loc[i + 1]["totalTime"] - loc[i]["totalTime"] for i in range(len(loc) - 1)]
    bds = [p["bdS"] for p in loc]
    avg = [p["avgSpeed"] for p in loc]
    steps = [x["stepsNum"] for x in sf]

    print(f"=== 模式 {mode} | {distance}m / {seconds}s / 步频 {step_freq} ===")
    print(f"轨迹: 点数={len(loc)} 间隔中位={sorted(dts)[len(dts)//2]}s "
          f"totalDis={loc[-1]['totalDis']:.1f}m 几何={geo:.1f}m 差={geo-loc[-1]['totalDis']:+.1f}m")
    print(f"首三点: {[(p['totalTime'], p['type'], round(p['totalDis'],1)) for p in loc[:3]]}  末点: "
          f"{loc[-1]['totalTime']}s type={loc[-1]['type']}")
    print(f"bdS: {min(bds):.2f}~{max(bds):.2f}  avgSpeed: {min(avg):.2f}~{max(avg):.2f}")
    print(f"stepsNum/10s: {min(steps)}~{max(steps)} 均值 {sum(steps)/len(steps):.1f} "
          f"-> 步频 {sum(steps)/len(steps)*12:.0f}")
    print(f"三通道: speed={len(sp)} step={len(sf)} segment={len(sg)}  laps={len(laps)}")
    print(f"桶距离: {min(x['distance'] for x in sp):.1f}~{max(x['distance'] for x in sp):.1f}m "
          f"均值 {sum(x['distance'] for x in sp)/len(sp):.1f}m  合计={sum(x['distance'] for x in sp):.1f}m")
    print(f"OBS: key={key}")
    for k, v in obs.items():
        print(f"    {k:18s} {len(v):>7d} chars")
    if fp:
        print(f"打卡点 {len(fp)} 个:")
        for p in fp:
            best = min(range(len(loc)), key=lambda i: hav(p["glat"], p["glon"], loc[i]["gLat"], loc[i]["gLng"]))
            dd = hav(p["glat"], p["glon"], loc[best]["gLat"], loc[best]["gLng"])
            print(f"    {p['pointName']:<12s} isFixed={p['isFixed']} 最近={dd:.2f}m "
                  f"t={loc[best]['totalTime']}s dis={loc[best]['totalDis']:.0f}m")
    print("报文关键字段:")
    for k in ("totalDis", "totalTime", "totalSteps", "speed", "avgStepFreq", "calorie",
              "sportType", "status", "complete", "unCompleteReason", "validDis", "validTime",
              "signature"):
        if k in save:
            print(f"    {k:16s} {save[k]}")
    print(f"报文总键数 {len(save)}  OBS键数 {len(obs)}")
    return save, obs, loc, fp


if __name__ == "__main__":
    ckpt_raw = [
        {"glat": 31.928765, "glon": 118.883987, "lat": 31.934657, "lon": 118.890525,
         "pointName": "田径场点位1", "isFixed": 0, "id": 391},
        {"glat": 31.927624, "glon": 118.884346, "lat": 31.933522, "lon": 118.890881,
         "pointName": "田径场点位4", "isFixed": 1, "id": 392},
        {"glat": 31.928302, "glon": 118.884390, "lat": 31.934201, "lon": 118.890926,
         "pointName": "田径场点位5", "isFixed": 0, "id": 393},
        {"glat": 31.928346, "glon": 118.883604, "lat": 31.934231, "lon": 118.890144,
         "pointName": "田径场点位2", "isFixed": 0, "id": 394},
        {"glat": 31.927564, "glon": 118.883664, "lat": 31.933450, "lon": 118.890203,
         "pointName": "田径场点位3", "isFixed": 0, "id": 395},
    ]
    run_sim(6, 2410, 1300, 156)
    print()
    run_sim(1, 2400, 1300, 156, checkpoints=ckpt_raw)
