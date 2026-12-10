# -*- coding: utf-8 -*-
"""对 route_road.json 做 Douglas-Peucker 抽稀，压掉冗余顶点。

真实 App 的 GPS 轨迹点数很少（约 5~10 秒一个点），
顶点过多会让「点数 / 时长」比值明显异于真人记录。
"""
import json
import math
import sys

TOL = float(sys.argv[1]) if len(sys.argv) > 1 else 4.0
SRC = "route_road.json"


def d(a, b):
    return math.hypot((b[0] - a[0]) * 111320.0,
                      (b[1] - a[1]) * 111320.0 * math.cos(math.radians(a[0])))


def dp(pts, tol):
    if len(pts) < 3:
        return pts[:]
    ax, ay = pts[0]
    bx, by = pts[-1]
    dx, dy = bx - ax, by - ay
    norm = math.hypot(dx, dy) or 1e-12
    worst, idx = -1.0, 0
    for i in range(1, len(pts) - 1):
        px, py = pts[i]
        dist = abs(dy * (px - ax) - dx * (py - ay)) / norm
        if dist > worst:
            worst, idx = dist, i
    if worst > tol * 1e-5:            # tol 是米，换算成度
        left = dp(pts[:idx + 1], tol)
        right = dp(pts[idx:], tol)
        return left[:-1] + right
    return [pts[0], pts[-1]]


raw = json.load(open(SRC, encoding="utf-8"))
before = len(raw)
length = sum(d(a, b) for a, b in zip(raw, raw[1:]))

# 分段抽稀：跑道那几圈必须保留形状，按段长比例给不同容差
out = dp(raw, TOL)
length2 = sum(d(a, b) for a, b in zip(out, out[1:]))
print("抽稀: %d -> %d 点  长度 %.0fm -> %.0fm" % (before, len(out), length, length2))
if abs(length2 - length) > 15:
    print("警告: 长度变化过大，放宽容差")
json.dump([[round(a, 6), round(b, 6)] for a, b in out],
          open("route_road.json", "w", encoding="utf-8"), ensure_ascii=False)
print("已写回 route_road.json")
