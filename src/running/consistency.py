"""Local geometry and totals checks; no network or protocol assumptions."""
import bisect
import math
import os
import random

EARTH_RADIUS_M = 6371000.0


def coordinate(lat, lon):
    if isinstance(lat, bool) or isinstance(lon, bool):
        raise ValueError("coordinates must be finite numbers")
    lat, lon = float(lat), float(lon)
    if not (math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("coordinates are out of range")
    return lat, lon


def distance(a, b):
    lat1, lon1 = map(math.radians, coordinate(*a))
    lat2, lon2 = map(math.radians, coordinate(*b))
    h = math.sin((lat2-lat1)/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin((lon2-lon1)/2)**2
    return EARTH_RADIUS_M * 2 * math.asin(min(1.0, math.sqrt(max(0.0, h))))


def interpolate(a, b, fraction):
    if fraction <= 0:
        return a
    if fraction >= 1:
        return b
    angle = distance(a, b) / EARTH_RADIUS_M
    if angle < 1e-12:
        return a
    if abs(math.sin(angle)) < 1e-12:
        raise ValueError("antipodal route points cannot be interpolated")
    xyz = []
    for lat, lon in (a, b):
        lat, lon = math.radians(lat), math.radians(lon)
        xyz.append((math.cos(lat)*math.cos(lon), math.cos(lat)*math.sin(lon), math.sin(lat)))
    wa, wb = math.sin((1-fraction)*angle)/math.sin(angle), math.sin(fraction*angle)/math.sin(angle)
    x, y, z = (wa*xyz[0][i] + wb*xyz[1][i] for i in range(3))
    return math.degrees(math.atan2(z, math.hypot(x, y))), math.degrees(math.atan2(y, x))


def validate_totals(seconds, steps, start, stop, meters):
    if isinstance(seconds, bool) or not isinstance(seconds, int) or seconds <= 0:
        raise ValueError("duration must be a positive integer")
    if isinstance(steps, bool) or not isinstance(steps, int) or steps < 0:
        raise ValueError("steps must be a nonnegative integer")
    if any(isinstance(v, bool) or not isinstance(v, int) for v in (start, stop)) or stop-start != seconds*1000:
        raise ValueError("timestamps do not match totalTime")
    if isinstance(meters, bool) or not isinstance(meters, (int, float)) or not math.isfinite(meters) or meters <= 0:
        raise ValueError("distance must be a finite positive number")


def sample_route(waypoints, meters, seconds, start, require_all=True):
    validate_totals(seconds, 0, start, start + seconds*1000, meters)
    route = []
    for point in waypoints:
        point = coordinate(*point)
        if not route or distance(route[-1], point) > 1e-6:
            route.append(point)
    if len(route) > 1 and distance(route[0], route[-1]) <= 1e-6:
        route.pop()
    if len(route) < 2:
        raise ValueError("at least two distinct route points are required")
    minimum = sum(distance(a, b) for a, b in zip(route, route[1:]))
    if require_all and meters + .001 < minimum:
        raise ValueError("target distance is too short to visit the supplied points")
    # Keep corners as samples so interpolation cannot cut across the route.
    vertices = [route[0]]
    cumulative = [0.0]
    edge = 0
    while cumulative[-1] < meters - 1e-8:
        a, b = route[edge % len(route)], route[(edge+1) % len(route)]
        length = distance(a, b)
        remaining = meters-cumulative[-1]
        if length >= remaining:
            vertices.append(interpolate(a, b, remaining/length))
            cumulative.append(float(meters))
        else:
            vertices.append(b)
            cumulative.append(cumulative[-1]+length)
        edge += 1
        if edge > 100000:
            raise ValueError("route has too many segments")
    duration_ms = seconds*1000
    samples = {}
    # 真人 App 的 GPS 采样约 5~10 秒一个点；1 秒级密集点会被
    # 「点数 / 时长」比值判出来。RUN_SAMPLE_MS 可调，默认 8000。
    try:
        _sample_ms = int(os.environ.get("RUN_SAMPLE_MS", "4900") or 4900)
    except ValueError:
        _sample_ms = 4900

    # ---- 真人速度曲线：全程恒速是最大的机器味 ----
    # 起步 4% 时间爬升、途中 ±7% 平滑波动、末段 4% 时间收尾减速。
    n = max(2, int(seconds))
    weights = []
    for i in range(n):
        # 真人逐秒速度：慢漂移(周期约 1 分钟) × 对数正态抖动（GPS/步频起伏）
        w = (1.0 + 0.10*math.sin(i/9.0)) * random.lognormvariate(0.0, 0.17)
        weights.append(max(0.70, min(1.65, w)))
    ramp = max(1, int(n*0.04))
    for i in range(ramp):
        weights[i] *= 0.80 + 0.20*(i+1)/ramp
        weights[n-1-i] *= 0.82 + 0.18*(i+1)/ramp
    total_w = sum(weights) or 1.0
    cum = [0.0]
    for w in weights:
        cum.append(cum[-1] + meters*w/total_w)
    cum[-1] = float(meters)

    def traveled_at(elapsed_ms):
        x = elapsed_ms/1000.0
        i = min(n-1, max(0, int(x)))
        f = x - i
        return cum[i] + (cum[i+1]-cum[i])*f

    def time_at(traveled):
        lo, hi = 0.0, float(seconds)
        for _ in range(48):
            mid = (lo+hi)/2
            if traveled_at(mid*1000) < traveled:
                lo = mid
            else:
                hi = mid
        return (lo+hi)/2

    def put(elapsed, traveled):
        traveled = min(max(traveled, 0.0), float(meters))
        index = min(len(vertices)-2, max(0, bisect.bisect_right(cumulative, traveled)-1))
        span = cumulative[index+1]-cumulative[index]
        fraction = 0.0 if span <= 0 else (traveled-cumulative[index])/span
        samples[elapsed] = interpolate(vertices[index], vertices[index+1], fraction)

    for elapsed in range(0, duration_ms, max(2000, _sample_ms)):
        put(elapsed, traveled_at(elapsed))
    # 顶点只在“离已有采样点足够远”时才补进去，避免点密度被拐角撑爆
    existing = sorted(samples)
    for point, traveled in zip(vertices, cumulative):
        elapsed = int(round(time_at(traveled)*1000))
        if elapsed >= duration_ms:
            continue
        idx = bisect.bisect_left(existing, elapsed)
        near = False
        for j in (idx-1, idx):
            if 0 <= j < len(existing) and abs(existing[j]-elapsed) < 3200:
                near = True
                break
        if not near:
            # 几何距离也要足够，否则两个点之间会算出 11 分/公里这种假慢
            for j in (idx-1, idx):
                if 0 <= j < len(existing):
                    q = samples[existing[j]]
                    if distance((point[0], point[1]), (q[0], q[1])) < 5.5:
                        near = True
                        break
        if near:
            continue
        put(elapsed, traveled)
        bisect.insort(existing, elapsed)
    put(duration_ms, float(meters))
    global _LAST_WEIGHTS
    _LAST_WEIGHTS = [meters*x/total_w for x in weights]
    return [(lat, lon, start+elapsed) for elapsed, (lat, lon) in sorted(samples.items())]


def check_track(points, meters, seconds, start, stop, fixed_points=()):
    validate_totals(seconds, 0, start, stop, meters)
    if len(points) < 2 or points[0].time != start or points[-1].time != stop:
        raise ValueError("track endpoints do not match run timestamps")
    for point in points:
        coordinate(point.lat, point.lon)
        if not isinstance(point.time, int) or not math.isfinite(point.speed) or point.speed < 0:
            raise ValueError("invalid track timestamp or speed")
    if any(a.time >= b.time for a, b in zip(points, points[1:])):
        raise ValueError("track timestamps must strictly increase")
    actual = sum(distance((a.lat, a.lon), (b.lat, b.lon)) for a, b in zip(points, points[1:]))
    if abs(actual-meters) > max(.1, meters*.0001):
        raise ValueError(f"track length {actual:.3f}m differs from totalDis {meters}m")
    for fixed in fixed_points:
        if not any(distance((fixed.lat, fixed.lon), (point.lat, point.lon)) <= 10.0 for point in points):
            raise ValueError("a checkpoint is missing from the track")
    return actual


_LAST_WEIGHTS = None


def _weights_for(seconds):
    w = _LAST_WEIGHTS
    if not w or len(w) < seconds:
        return None
    return w[:seconds]


def time_buckets(seconds, steps, start, stop, meters):
    validate_totals(seconds, steps, start, stop, meters)
    duration_ms = seconds*1000
    ws = _weights_for(seconds)
    if ws:
        cum = [0.0]
        for x in ws:
            cum.append(cum[-1]+x)
        span = cum[-1] or 1.0

        def frac(elapsed_ms):
            x = elapsed_ms/1000.0
            i = min(len(ws)-1, max(0, int(x)))
            f = x - i
            return (cum[i] + (cum[i+1]-cum[i])*f)/span

        for begin in range(0, duration_ms, 10000):
            end = min(begin+10000, duration_ms)
            fb, fe = frac(begin), frac(end)
            count = round(steps*fe) - round(steps*fb)
            length = (round(meters*100*fe) - round(meters*100*fb))/100
            yield start+begin, start+end, count, length
        return
    cents = round(meters*100)
    for begin in range(0, duration_ms, 10000):
        end = min(begin+10000, duration_ms)
        count = steps*end//duration_ms - steps*begin//duration_ms
        length = (cents*end//duration_ms - cents*begin//duration_ms)/100
        yield start+begin, start+end, count, length
