# -*- coding: utf-8 -*-
"""离线演示：不联网，直接跑轨迹合成 + 31 字段报文组装，检查参数是否落在学校常见阈值内。
用法: python demo_track.py [距离米] [耗时秒] [模式1|6]
"""
import sys, os, json, math

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src", "7.3.92"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src", "7.3.92", "running"))

from running.builder import RunningTrackBuilder          # noqa: E402
from running.consistency import distance, time_buckets   # noqa: E402

CENTER = (30.274100, 120.155100)   # 占位坐标，换成你校区的第一个围栏顶点

dist = int(sys.argv[1]) if len(sys.argv) > 1 else 2150
secs = int(sys.argv[2]) if len(sys.argv) > 2 else 760
mode = int(sys.argv[3]) if len(sys.argv) > 3 else 1

b = RunningTrackBuilder(uid=100001, unid=1, sport_type=mode)
pts, five = b.generate_track_around_points(
    center_lat=CENTER[0], center_lng=CENTER[1],
    checkpoints=None, total_distance_m=dist, total_time_sec=secs, start_time_ms=0)

def fmt_pace(sec, meters):
    p = sec / (meters / 1000.0)
    return "%d:%04.1f/km" % (int(p // 60), p % 60)

speeds = [p.speed for p in pts]
total = sum(distance((a.lat, a.lon), (c.lat, c.lon)) for a, c in zip(pts, pts[1:]))
print("点数=%d 打卡点=%d 轨迹长=%.1fm 目标=%dm 误差=%.2f%%" % (len(pts), len(five), total, dist, abs(total - dist) / dist * 100))
print("耗时=%ds 平均配速=%s 平均速度=%.2fm/s" % (secs, fmt_pace(secs, total), dist / secs))
print("瞬时速度 min=%.2f max=%.2f m/s (%.1f~%.1f km/h)" % (min(speeds), max(speeds), min(speeds) * 3.6, max(speeds) * 3.6))

buckets = list(time_buckets(secs, int(dist / 0.72), 0, secs * 1000, dist))
print("10s 分桶数=%d 首桶=%.1fm 末桶=%.1fm 桶内速度=%.1f~%.1f km/h" % (
    len(buckets), buckets[0][3], buckets[-1][3],
    min(x[3] / ((x[1] - x[0]) / 1000.0) * 3.6 for x in buckets),
    max(x[3] / ((x[1] - x[0]) / 1000.0) * 3.6 for x in buckets)))

steps = int(int(os.environ.get("RUN_STEP_FREQ", "150") or 150) * secs / 60.0)
print("步数=%d 步频=%.0f 步/分 步幅=%.2fm" % (steps, steps * 60.0 / secs, dist / steps))

save, obs, key = b.build_submission_payload(
    total_distance_m=dist, total_time_sec=secs, total_steps=steps,
    start_time_ms=0, stop_time_ms=secs * 1000, gps_points=pts, five_points=five,
    sel_distance_m=2000, sel_run_time_s=0)
print("signature=%s" % save["signature"])
print("报文键数=%d OBS键=%s" % (len(save), key))
print("complete=%s avgStepFreq=%s speed=%s" % (save["complete"], save["avgStepFreq"], save["speed"]))
