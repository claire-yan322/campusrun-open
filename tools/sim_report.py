# -*- coding: utf-8 -*-
"""计分跑完整模拟校验：点位命中、轨迹合法性、报文与 OBS 一致性、真人度指标。"""
from __future__ import annotations

import base64
import gzip
import json
import math
import os
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "src", "7.3.92"))

from running.builder import RunningTrackBuilder
from running.consistency import check_track, distance
from observe_points import REAL

CKPT = [dict(p, pointName=p["pointName"].replace("田径场", "P")) for p in REAL]


def ungz(v):
    return gzip.decompress(base64.b64decode(v)).decode("utf-8")


def main(mode=1, dist=2400, secs=1300, freq=156):
    start = 1380013800180
    b = RunningTrackBuilder(uid=10000003, unid=114201, sport_type=mode,
                            uuid_str="00000000-0000-4000-8000-000000000004")
    cps = CKPT if mode == 1 else []
    pts, five = b.generate_track_around_points(
        center_lat=31.921118, center_lng=118.888210, checkpoints=cps,
        total_distance_m=dist, total_time_sec=secs, start_time_ms=start)
    total_steps = int(freq * secs / 60.0)
    save, obs, key = b.build_submission_payload(
        total_distance_m=dist, total_time_sec=secs, total_steps=total_steps,
        start_time_ms=start, stop_time_ms=start + secs * 1000, gps_points=pts,
        five_points=five, sel_distance_m=dist, sel_run_time_s=0, run_area_id=-1, policy=1)

    print(f"==== 模式 {mode} | {dist}m / {secs}s / 步频 {freq} ====")

    # 1) 轨迹合法性
    t = [p.time for p in pts]
    coords = [(p.lat, p.lon) for p in pts]
    try:
        _geo = sum(distance((pts[i].lat, pts[i].lon), (pts[i+1].lat, pts[i+1].lon))
                   for i in range(len(pts)-1))
        actual = check_track(pts, _geo, secs, start, start + secs * 1000, five)
        print(f"check_track: 通过  实测 {actual:.2f} m / 报文 totalDis {save['totalDis']} m（差 {abs(actual-save['totalDis']):.2f} m）/ 目标 {dist} m")
    except ValueError as exc:
        print(f"check_track: 失败  {exc}")

    # 2) 点位命中
    if five:
        print("\n点位命中：")
        for p in five:
            best = min(range(len(pts)), key=lambda i: distance((p.lat, p.lon), coords[i]))
            dd = distance((p.lat, p.lon), coords[best])
            print(f"  {p.pointName:<4s} isFixed={p.isFixed} 最近 {dd:5.2f} m  "
                  f"t={int((t[best]-start)/1000):4d}s  已跑 {save['totalDis']*0:0.0f}"
                  f"{(sum(distance(coords[i], coords[i+1]) for i in range(best))):6.0f}m")

    # 3) 报文
    print(f"\n报文: status={save['status']} complete={save['complete']} "
          f"totalDis={save['totalDis']} totalTime={save['totalTime']} "
          f"totalSteps={save['totalSteps']} speed={save['speed']}(配速 {save['speed']/1000:.1f} 分/km) "
          f"avgStepFreq={save['avgStepFreq']} 键数={len(save)}")

    # 4) OBS 一致性
    loc = json.loads(json.loads(ungz(obs["run_data"]))["allLocJson"])
    sp = json.loads(ungz(obs["speed_json"]))
    sf = json.loads(ungz(obs["step_freq_json"]))
    sg = json.loads(ungz(obs["segment_json"]))
    laps = json.loads(ungz(obs["laps_json"]))
    print(f"OBS: run_data {len(obs['run_data'])} 字符 / {len(loc)} 点  key={key}")
    print(f"  桶合计 {sum(x['distance'] for x in sp):.1f}m  vs totalDis {loc[-1]['totalDis']:.1f}m "
          f"-> {'一致' if abs(sum(x['distance'] for x in sp)-loc[-1]['totalDis'])<0.5 else '不一致'}")
    print(f"  speed_json {len(sp)} 条 / step_freq {len(sf)} 条 / segment {len(sg)} 条 / laps {len(laps)} 条")
    print(f"  每 10 秒步数 合计 {sum(x['stepsNum'] for x in sf)} -> 双脚步数 {sum(x['stepsNum'] for x in sf)*2} "
          f"(报文 {save['totalSteps']})")

    # 5) 真人度
    gaps = [t[i + 1] - t[i] for i in range(len(t) - 1)]
    v = [distance(coords[i], coords[i + 1]) / (gaps[i] / 1000.0) for i in range(len(gaps)) if gaps[i] > 0]
    body = [x for x in v[:] if 0.1 < x < 8]
    print(f"\n真人度：")
    print(f"  起终点直线 {distance(coords[0], coords[-1]):.0f} m")
    print(f"  点间隔 中位 {st.median(gaps)/1000:.1f}s  最大 {max(gaps)/1000:.1f}s")
    print(f"  瞬时速度 均值 {st.mean(body):.2f} 标准差 {st.pstdev(body):.2f} "
          f"变异系数 {st.pstdev(body)/st.mean(body)*100:.0f}%")
    print(f"  首 30s 均速 {st.mean(body[:10]):.2f}  末 30s 均速 {st.mean(body[-10:]):.2f}")
    print(f"  每 10s 桶距离 {min(x['distance'] for x in sp):.1f}~{max(x['distance'] for x in sp):.1f} m "
          f"(真实样本 5.7~39.7)")
    return save, obs


if __name__ == "__main__":
    main(1, 2400, 1300, 156)
    print()
    main(6, 2410, 1300, 156)
