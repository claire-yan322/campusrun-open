# -*- coding: utf-8 -*-
"""把模拟出来的轨迹画成图：轨迹+打卡点、10 秒桶速度、逐点瞬时速度。"""
import base64
import gzip
import json
import math
import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "src", "7.3.92"))

from running.builder import RunningTrackBuilder
from simulate import hav

CKPT = [
    {"glat": 31.928765, "glon": 118.883987, "lat": 31.934657, "lon": 118.890525,
     "pointName": "P1", "isFixed": 0, "id": 391},
    {"glat": 31.927624, "glon": 118.884346, "lat": 31.933522, "lon": 118.890881,
     "pointName": "P4", "isFixed": 1, "id": 392},
    {"glat": 31.928302, "glon": 118.884390, "lat": 31.934201, "lon": 118.890926,
     "pointName": "P5", "isFixed": 0, "id": 393},
    {"glat": 31.928346, "glon": 118.883604, "lat": 31.934231, "lon": 118.890144,
     "pointName": "P2", "isFixed": 0, "id": 394},
    {"glat": 31.927564, "glon": 118.883664, "lat": 31.933450, "lon": 118.890203,
     "pointName": "P3", "isFixed": 0, "id": 395},
]


def ungz(v):
    return gzip.decompress(base64.b64decode(v)).decode("utf-8")


def sim(mode, dist, secs, freq, cps):
    start = 1380013800180
    b = RunningTrackBuilder(uid=10000002, unid=123401, sport_type=mode,
                            uuid_str="00000000-0000-4000-8000-000000000003")
    pts, five = b.generate_track_around_points(
        center_lat=31.921118, center_lng=118.888210, checkpoints=cps,
        total_distance_m=dist, total_time_sec=secs, start_time_ms=start)
    save, obs, key = b.build_submission_payload(
        total_distance_m=dist, total_time_sec=secs, total_steps=int(freq * secs / 60),
        start_time_ms=start, stop_time_ms=start + secs * 1000, gps_points=pts,
        five_points=five, sel_distance_m=dist, sel_run_time_s=0, run_area_id=-1, policy=1)
    loc = json.loads(json.loads(ungz(obs["run_data"]))["allLocJson"])
    sp = json.loads(ungz(obs["speed_json"]))
    sf = json.loads(ungz(obs["step_freq_json"]))
    return loc, sp, sf, save, obs


def main():
    # 自由跑：环形路线
    os.environ.pop("RUN_ROUTE_FILE", None)
    os.environ["RUN_RADIUS_DEG"] = "0.0020"
    loc6, sp6, sf6, save6, obs6 = sim(6, 2410, 1300, 156, [])
    # 计分跑：五个点
    loc1, sp1, sf1, save1, obs1 = sim(1, 2400, 1300, 156, CKPT)

    fig, axes = plt.subplots(1, 3, figsize=(16.5, 5.4))

    # 1) 计分跑轨迹 + 打卡点
    ax = axes[0]
    lat0, lng0 = loc1[0]["gLat"], loc1[0]["gLng"]
    xs = [(p["gLng"] - lng0) * 111320 * math.cos(math.radians(lat0)) for p in loc1]
    ys = [(p["gLat"] - lat0) * 110540 for p in loc1]
    ax.plot(xs, ys, "-", color="#2f7d32", lw=1.6, label="track")
    for c in CKPT:
        cx = (c["glon"] - lng0) * 111320 * math.cos(math.radians(lat0))
        cy = (c["glat"] - lat0) * 110540
        ax.plot(cx, cy, "o", ms=8, mfc="#ffd54f", mec="#b8860b", mew=1.4)
        ax.annotate(c["pointName"], (cx, cy), textcoords="offset points",
                    xytext=(6, 6), fontsize=9)
    ax.plot(xs[0], ys[0], "s", ms=10, color="#1565c0", label="start")
    ax.plot(xs[-1], ys[-1], "^", ms=11, color="#c62828", label="end")
    worst = max(min(hav(c['glat'], c['glon'], q['gLat'], q['gLng']) for q in loc1) for c in CKPT)
    ax.set_title(f"Scored run: {loc1[-1]['totalDis']:.0f} m, {len(loc1)} pts, "
                 f"5 checkpoints within {worst:.1f} m")
    ax.set_xlabel("east (m)")
    ax.set_ylabel("north (m)")
    ax.legend(fontsize=8, loc="best")
    ax.grid(alpha=0.3)
    ax.set_aspect("equal", adjustable="datalim")

    # 2) 10 秒桶距离
    ax = axes[1]
    ax.bar(range(len(sp6)), [x["distance"] for x in sp6], color="#4a90d9")
    ax.axhline(21.8, color="#c62828", ls="--", lw=1.2, label="real mean 21.8")
    ax.set_title(f"10 s buckets: {len(sp6)} x 10 s, total {sum(x['distance'] for x in sp6):.0f} m")
    ax.set_xlabel("bucket")
    ax.set_ylabel("distance (m)")
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3, axis="y")

    # 3) 配速曲线（和 App 同一口径：分/公里，蓝=累计平均，红=本 10 秒瞬时）
    ax = axes[2]
    pace_inst, pace_cum, cum_d = [], [], 0.0
    for i, b in enumerate(sp6):
        dist = b["distance"] or 0.0
        pace_inst.append((10000.0 / dist) / 60.0 if dist > 0.01 else 28.0)
        cum_d += dist
        pace_cum.append((10000.0 * (i + 1) / cum_d) / 60.0 if cum_d > 0.01 else 28.0)
    ax.plot(range(len(pace_inst)), pace_inst, lw=1.0, color="#e53935", label="instant")
    ax.plot(range(len(pace_cum)), pace_cum, lw=1.4, color="#1e88e5", label="average")
    ax.axhline(2.5, color="#1e88e5", ls=":", lw=0.9)
    ax.axhline(9.5, color="#1e88e5", ls=":", lw=0.9)
    ax.set_ylim(0, 28)
    ax.invert_yaxis()
    ax.set_title("Pace: instant %.1f-%.1f  avg %.1f min/km" % (
        min(pace_inst), max(pace_inst), pace_cum[-1]))
    ax.set_xlabel("10 s bucket")
    ax.set_ylabel("min/km")
    ax.legend(fontsize=8, loc="lower left")
    ax.grid(alpha=0.3)
    ax2 = ax.twinx()
    ax2.plot(range(len(sp6)), [b["stepsNum"] * 6 for b in sf6], lw=1.0,
             color="#2e7d32", alpha=0.75, label="cadence")
    ax2.set_ylabel("steps/min", color="#2e7d32")
    ax2.set_ylim(100, 220)
    ax2.legend(fontsize=8, loc="lower right")

    fig.tight_layout()
    out = os.path.join(HERE, "preview_track.png")
    fig.savefig(out, dpi=130)
    print("saved", out)
    print("freed:", save6["totalDis"], save6["speed"], save6["avgStepFreq"],
          "| scored:", save1["totalDis"], save1["speed"], len(save1))
    print("stepsNum per bucket:", sf1[0]["stepsNum"], "-> cadence", sf1[0]["stepsNum"] * 6)


if __name__ == "__main__":
    main()
