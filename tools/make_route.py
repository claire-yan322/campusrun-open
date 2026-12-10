# -*- coding: utf-8 -*-
"""生成跑步路线 waypoints（route.json），供 RUN_ROUTE_FILE 使用。

三种来源：
  1) 描边模式：拉本校电子围栏多边形，按序当路线，可向质心收缩避开边界
     python make_route.py -t TOKEN --uid UID --unid UNID --from-fence --shrink 0.92 --distance 2400
  2) 跑道模式（轨迹最像真路跑）：标准 400m 田径场，两条直道 + 两个半圆
     python make_route.py --track --center lat,lng --heading 30 --lane 2 --distance 2410
  3) 圆形模式（无网络/手填坐标，轨迹是几何圆，最假）
     python make_route.py --center 30.2741,120.1551 --radius 220 --distance 2400

输出: route.json = [[lat,lng], ...]，并打印周长与需要绕几圈。
用法后接:
  $env:RUN_ROUTE_FILE='D:\\LocationSpoofer-Deploy\\03-campus-run\\route.json'
  .\\run.ps1 -Run -Mode 6 -Distance 2400 -TimeSec 936
"""
import argparse
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.join(HERE, "src", "7.3.92")
if BASE not in sys.path:
    sys.path.insert(0, BASE)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from running.consistency import distance as geo_distance   # noqa: E402

EARTH_R = 6371000.0


def perimeter(pts):
    if len(pts) < 2:
        return 0.0
    return sum(geo_distance(a, b) for a, b in zip(pts, pts[1:])) + geo_distance(pts[-1], pts[0])


def shrink_to(pts, factor):
    """向质心收缩，避开围栏边界（服务端会判越界，留 3~8% 余量）。"""
    if not (0.5 < factor <= 1.0):
        raise SystemExit("--shrink 取值 (0.5, 1.0]")
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    return [(cx + (p[0] - cx) * factor, cy + (p[1] - cy) * factor) for p in pts]


def circle_points(center, radius_m, n=12):
    lat0, lng0 = center
    dlat = radius_m / 111320.0
    dlng = radius_m / (111320.0 * math.cos(math.radians(lat0)))
    return [(lat0 + dlat * math.cos(2 * math.pi * i / n),
             lng0 + dlng * math.sin(2 * math.pi * i / n)) for i in range(n)]


def track_points(center, heading_deg=0.0, lane=1, straight=84.39, radius=36.5, seg=24):
    """标准 400m 田径场跑道（一圈）。

    两条直道 + 两个半圆，默认第 1 道（内沿 36.5m）。heading_deg 是直道朝向，
    0 = 东西向（直道沿经线方向行走时为 90）。
    """
    lat0, lng0 = center
    r = radius + (lane - 1) * 1.22          # 每条道宽 1.22m
    half = straight / 2.0
    th = math.radians(heading_deg)
    cos_t, sin_t = math.cos(th), math.sin(th)

    def to_geo(x, y):
        """局部平面(m) → 经纬度，x 沿 heading，y 垂直于 heading。"""
        dx = x * cos_t - y * sin_t
        dy = x * sin_t + y * cos_t
        return (lat0 + dy / 111320.0,
                lng0 + dx / (111320.0 * math.cos(math.radians(lat0))))

    pts = []
    # 直道 A：(-half,-r) → (+half,-r)
    for i in range(seg // 2):
        pts.append(to_geo(-half + straight * i / (seg // 2), -r))
    # 半圆 A（右端）
    for i in range(seg):
        a = -math.pi / 2 + math.pi * i / seg
        pts.append(to_geo(half + r * math.cos(a), r * math.sin(a)))
    # 直道 B：(+half,+r) → (-half,+r)
    for i in range(seg // 2):
        pts.append(to_geo(half - straight * i / (seg // 2), r))
    # 半圆 B（左端）
    for i in range(seg):
        a = math.pi / 2 + math.pi * i / seg
        pts.append(to_geo(-half + r * math.cos(a), r * math.sin(a)))
    return pts



def fence_points(token, uid, unid):
    from sport_client import SportClient792
    c = SportClient792(uid=uid, token=token, unid=unid)
    fences = c.get_geo_fences()
    if not fences:
        raise SystemExit("未取到电子围栏：检查 token/uid/unid，或学校未配置围栏")
    f = fences[0]
    pts = [(p.lat, p.lng) for p in f.polygon_points]
    if len(pts) < 3:
        raise SystemExit(f"围栏 {f.fence_name} 无有效多边形（点={len(pts)}）")
    print(f"围栏: {f.fence_name} 顶点={len(pts)} 原始周长={perimeter(pts):.0f}m")
    return pts


def simplify(pts, max_points=24):
    """顶点过多时等距抽稀，避免轨迹点爆量。"""
    if len(pts) <= max_points:
        return pts
    step = len(pts) / float(max_points)
    return [pts[int(i * step)] for i in range(max_points)]


def main():
    p = argparse.ArgumentParser(description="生成跑步路线 route.json")
    p.add_argument("-t", "--token")
    p.add_argument("--uid")
    p.add_argument("--unid")
    p.add_argument("--from-fence", action="store_true", help="用本校围栏多边形描边")
    p.add_argument("--center", help="圆形/跑道模式中心: lat,lng")
    p.add_argument("--radius", type=float, default=220.0, help="圆形模式半径(米)，默认 220")
    p.add_argument("--points", type=int, default=12, help="圆形模式顶点数")
    p.add_argument("--track", action="store_true", help="标准 400m 田径场跑道（一圈 400m，自动绕圈到目标距离）")
    p.add_argument("--heading", type=float, default=0.0, help="跑道直道朝向(度)，0=东西向，默认 0")
    p.add_argument("--lane", type=int, default=1, help="跑道道次 1~8，默认 1")
    p.add_argument("--shrink", type=float, default=0.92, help="向质心收缩比例，默认 0.92")
    p.add_argument("--distance", type=int, default=2400, help="目标距离(米)，用于打印圈数")
    p.add_argument("--out", default=os.path.join(HERE, "route.json"))
    a = p.parse_args()

    if a.from_fence:
        if not (a.token and a.uid):
            raise SystemExit("--from-fence 需要 -t TOKEN --uid UID")
        pts = simplify(fence_points(a.token, a.uid, a.unid))
        pts = shrink_to(pts, 1.0)
        if a.shrink != 1.0:
            pts = shrink_to(pts, a.shrink)
    elif a.track:
        if not a.center:
            raise SystemExit("--track 需要 --center lat,lng（田径场中心）")
        lat, lng = [float(x) for x in a.center.split(",")]
        pts = track_points((lat, lng), a.heading, a.lane)
    elif a.center:
        lat, lng = [float(x) for x in a.center.split(",")]
        pts = circle_points((lat, lng), a.radius, a.points)
    else:
        raise SystemExit("需要 --from-fence（配 token）或 --center lat,lng")

    if len(pts) < 3:
        raise SystemExit("路线点太少，至少 3 个")

    per = perimeter(pts)
    if per <= 0:
        raise SystemExit("路线周长异常")
    laps = a.distance / per
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump([[round(la, 6), round(ln, 6)] for la, ln in pts], fh, ensure_ascii=False)

    lats = [q[0] for q in pts]
    lngs = [q[1] for q in pts]
    print(f"路线: 点数={len(pts)} 周长={per:.0f}m 圈数={laps:.2f}")
    print(f"包围盒: lat {min(lats):.6f}~{max(lats):.6f}  lng {min(lngs):.6f}~{max(lngs):.6f}")
    print(f"已写出: {a.out}")
    print("跑之前设置环境变量：")
    print(f'  $env:RUN_ROUTE_FILE="{a.out}"')


if __name__ == "__main__":
    main()
