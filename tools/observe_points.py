# -*- coding: utf-8 -*-
"""开跑前的点位观察：判断点位分布、必经点、跑道拟合、起点选择。

用法：
    python observe_points.py                # 用内置真实点位（南工程田径场）
    python observe_points.py --fence 31.9,118.8   # 或用某个围栏中心
输出一份判断结论，决定这趟怎么跑。
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "src", "7.3.92"))

REAL = [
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

MLAT = 111195.0


def hav(a, b, c, d):
    r = 6371000.0
    p1, p2 = math.radians(a), math.radians(c)
    dp, dl = p2 - p1, math.radians(d - b)
    x = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(x)))


def observe(points):
    lats = [p["glat"] for p in points]
    lngs = [p["glon"] for p in points]
    c_lat = sum(lats) / len(lats)
    c_lng = sum(lngs) / len(lngs)
    mlng = MLAT * math.cos(math.radians(c_lat))

    print(f"质心 {c_lat:.6f},{c_lng:.6f}   点位数 {len(points)}")
    print(f"{'点位':<12s}{'必过':<6s}{'角度':<9s}{'半径':<9s}{'相邻间距':<10s}{'相邻角度差':<10s}")
    pol = []
    for p in points:
        dy = (p["glat"] - c_lat) * MLAT
        dx = (p["glon"] - c_lng) * mlng
        ang = math.degrees(math.atan2(dy, dx)) % 360
        rad = math.hypot(dx, dy)
        pol.append((ang, rad, p))
    pol.sort()
    gaps = []
    for i, (ang, rad, p) in enumerate(pol):
        na, nrad, np_ = pol[(i + 1) % len(pol)]
        gap = hav(p["glat"], p["glon"], np_["glat"], np_["glon"])
        dago = (na - ang) % 360
        gaps.append((gap, dago))
        print(f"{p['pointName']:<12s}{'是' if p['isFixed'] else '否':<6s}"
              f"{ang:<9.1f}{rad:<9.1f}{gap:<10.1f}{dago:<10.1f}")

    total = sum(g for g, _ in gaps)
    rads = [r for _a, r, _p in pol]
    print(f"\n闭环周长 {total:.1f} m   半径 {min(rads):.1f}~{max(rads):.1f} m "
          f"(极差 {max(rads)-min(rads):.1f} m)")
    print(f"最大相邻间距 {max(g for g,_ in gaps):.1f} m   最小 {min(g for g,_ in gaps):.1f} m")

    # 判断形状
    spread = (max(rads) - min(rads)) / (sum(rads) / len(rads))
    if spread < 0.18:
        shape = "接近圆形，可当操场环线处理"
    elif spread < 0.45:
        shape = "椭圆/跑道形，用极坐标插值拟合"
    else:
        shape = "不规则，建议按点位顺序连线并做圆角过渡"

    fixed = [p["pointName"] for p in points if p["isFixed"]]
    print(f"\n判断：")
    print(f"  形状：{shape}")
    print(f"  必经点：{', '.join(fixed) if fixed else '无 isFixed=1，全部点位都要过'}")
    print(f"  建议起跑点：最大间距那一段的中点（不在点位上，避免起点正好是打卡点）")
    best = max(range(len(gaps)), key=lambda i: gaps[i][0])
    a0, r0, p0 = pol[best]
    a1, r1, p1 = pol[(best + 1) % len(pol)]
    mid_a = math.radians((a0 + (gaps[best][1]) / 2.0) % 360)
    mid_r = (r0 + r1) / 2.0
    s_lat = c_lat + mid_r * math.sin(mid_a) / MLAT
    s_lng = c_lng + mid_r * math.cos(mid_a) / mlng
    print(f"    最大间距 {gaps[best][0]:.1f} m 在 {p0['pointName']} → {p1['pointName']} 之间")
    print(f"    起点约 {s_lat:.6f},{s_lng:.6f}")
    print(f"  一圈 {total:.0f} m，跑 2400 m 约 {2400/total:.1f} 圈")
    return {"center": (c_lat, c_lng), "ring": total, "polar": pol,
            "start": (s_lat, s_lng), "fixed": fixed}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", help="点位 json 文件（含 glat/glon/isFixed）")
    a = ap.parse_args()
    pts = REAL
    if a.json and os.path.isfile(a.json):
        with open(a.json, encoding="utf-8") as fh:
            pts = json.load(fh)
    observe(pts)
