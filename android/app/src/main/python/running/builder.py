import base64
import gzip
import hashlib
import json
import math
import os
import random
import time
import uuid
from typing import List, Tuple, Dict, Any, Optional, Union

from .consistency import sample_route, check_track, time_buckets, validate_totals, distance
from .config import SPORT_STATIC_SALT
from .models import GpsPoint, FivePoint, StepBucket, SpeedBucket


def compute_sport_signature(field_map: Dict[str, Union[str, int, float, bool, None]],
                            salt: str = SPORT_STATIC_SALT) -> str:
    """计算 31 参数运动学加盐 MD5 校验签名"""
    valid_items = []
    for k, v in field_map.items():
        if v is None:
            continue
        if k.lower() == "signature":
            continue
        valid_items.append((k, str(v).lower() if isinstance(v, bool) else str(v)))
    
    valid_items.sort(key=lambda x: (x[0].lower(), x[0]))
    canonical_str = "&".join(f"{k}={v}" for k, v in valid_items)
    to_hash = (canonical_str + salt).encode("utf-8")
    return hashlib.md5(to_hash).hexdigest().lower()


def compute_original_sign(field_map: Dict[str, Union[str, int, float, bool, None]]) -> str:
    """计算原始参数键值对拼接串"""
    valid_items = []
    for k, v in field_map.items():
        if v is None:
            continue
        if k.lower() == "signature":
            continue
        valid_items.append((k, str(v).lower() if isinstance(v, bool) else str(v)))
    
    valid_items.sort(key=lambda x: x[0])
    return "&".join(f"{k}={v}" for k, v in valid_items)


def gzip_base64_encode(data: Union[str, bytes]) -> str:
    """Gzip 压缩并转为 Base64 字符串"""
    if isinstance(data, str):
        data_bytes = data.encode("utf-8")
    else:
        data_bytes = data
    compressed = gzip.compress(data_bytes)
    return base64.b64encode(compressed).decode("ascii")


def _f32(v):
    """模拟 Java float 精度（真实 App 的 speed 是 float32 再转 double）"""
    import struct
    return struct.unpack("f", struct.pack("f", float(v)))[0]

class RunningTrackBuilder:
    """运动轨迹、传感器步频分桶与 7.3.92 报文组装构建器"""

    def __init__(self, uid: int, unid: int, sport_type: int = 1, uuid_str: Optional[str] = None):
        self.uid = int(uid)
        self.unid = int(unid)
        # sport_type: 1 为计分跑（校园考核），6 为自由跑（阳光跑/课外自由锻炼）
        self.sport_type = int(sport_type)
        self.uuid_str = uuid_str or str(uuid.uuid4())

    def generate_track_around_points(self,
                                    center_lat: float,
                                    center_lng: float,
                                    checkpoints: Optional[List[Dict[str, Any]]] = None,
                                    total_distance_m: int = 2100,
                                    total_time_sec: int = 760,
                                    start_time_ms: int = 0) -> Tuple[List[GpsPoint], List[FivePoint]]:
        """根据模式 (sportType=1 计分跑 vs sportType=6 自由跑) 生成真实平滑的 GPS 坐标序列"""
        validate_totals(total_time_sec, 0, start_time_ms,
                        start_time_ms + total_time_sec*1000, total_distance_m)
        points = []

        waypoints = []
        five_points = []
        
        # 1. 计分跑 (sportType=1)：必须绑定打卡点
        if self.sport_type == 1 and checkpoints and len(checkpoints) > 0:
            _cps = []
            for idx, cp in enumerate(checkpoints[:5]):
                # 随机点位：轨迹坐标优先 glat/glon（gcj02），原始 lat/lon 只回传
                c_lat = float(cp.get("glat", cp.get("lat", cp.get("latitude", center_lat))))
                c_lng = float(cp.get("glon", cp.get("lng", cp.get("longitude", center_lng))))
                _cps.append((c_lat, c_lng, cp, idx))
            # 真人沿跑道跑、点位标在跑道边线上 → 轨迹离点位 1~3 m 擦过，不是精确重合。
            # 把轨迹路线的锚点朝质心收一点点，点位坐标本身保持原样用于回传与判定。
            _n = len(_cps)
            _clat = sum(x[0] for x in _cps) / _n
            _clng = sum(x[1] for x in _cps) / _n
            _m_lat = 111194.9
            _m_lon = 111194.9 * math.cos(math.radians(_clat))
            for c_lat, c_lng, cp, idx in _cps:
                _off = random.uniform(1.0, 2.8)
                _dy = (c_lat - _clat) * _m_lat
                _dx = (c_lng - _clng) * _m_lon
                _nn = math.hypot(_dx, _dy) or 1.0
                waypoints.append((c_lat - (_dy / _nn) * _off / _m_lat,
                                  c_lng - (_dx / _nn) * _off / _m_lon))
                five_points.append(FivePoint(
                    lat=c_lat,
                    lon=c_lng,
                    isFixed=cp.get("isFixed", 1),
                    isPass=True,
                    pointName=str(cp.get("name") or cp.get("pointName") or f"P_{idx+1}"),
                    position=cp.get("position", idx + 1),
                    raw={k: v for k, v in cp.items() if k not in ("name",)}
                ))
        elif self.sport_type == 1:
            # 计分跑默认标准操场 5 必经点
            radius_deg = 0.00135
            for i in range(5):
                ang = (2 * math.pi * i) / 5
                c_lat = center_lat + radius_deg * math.cos(ang)
                c_lng = center_lng + radius_deg * math.sin(ang)
                waypoints.append((c_lat, c_lng))
                five_points.append(FivePoint(
                    lat=round(c_lat, 6),
                    lon=round(c_lng, 6),
                    isFixed=1,
                    isPass=True,
                    pointName=f"CheckPoint_{i+1}",
                    position=i + 1
                ))
        else:
            # 2. 自由跑 (sportType=6)：优先读外部路线文件 RUN_ROUTE_FILE（[[lat,lng],...]），
            #    没有则生成自然公路环线（8 点，半径约 222m）。
            route_file = os.environ.get("RUN_ROUTE_FILE", "")
            waypoints = []
            if route_file and os.path.isfile(route_file):
                try:
                    with open(route_file, "r", encoding="utf-8") as fh:
                        raw_pts = json.load(fh)
                    waypoints = [(float(p[0]), float(p[1])) for p in raw_pts]
                except (OSError, ValueError, TypeError, IndexError):
                    waypoints = []
            # 起点小幅前移（只截头、不接尾），保证路线仍是"校园路段→操场"的开放轨迹；
            # 截得太多会让剩余长度不够 target，sample_route 会回绕造成瞬移，所以只允许很小的比例
            if len(waypoints) >= 2:
                _shift = float(os.environ.get("RUN_ROUTE_SHIFT", "0") or 0)
                if 0.0 < _shift < 1.0:
                    _k = int(len(waypoints) * min(_shift, 0.03))
                    if _k > 0:
                        waypoints = waypoints[_k:]
            if len(waypoints) < 2:
                radius_deg = float(os.environ.get('RUN_RADIUS_DEG', '0.0020') or 0.0020)
                waypoints = []
                for i in range(8):
                    ang = (2 * math.pi * i) / 8
                    c_lat = center_lat + radius_deg * math.cos(ang)
                    c_lng = center_lng + radius_deg * math.sin(ang)
                    waypoints.append((c_lat, c_lng))
            five_points = []

        # Sample by traveled distance and keep every route corner.
        # Fixed checkpoint coordinates are never moved to fit the target.
        if five_points:
            # 计分跑：按点位顺序绕闭环，用闭合 Catmull-Rom 样条插值，
            # 保证「每个必经点都被真实经过」（曲线上精确定位），同时像真人跑出的弧线。
            lats = [p.lat for p in five_points]
            lngs = [p.lon for p in five_points]
            c_lat = sum(lats) / len(lats)
            c_lng = sum(lngs) / len(lngs)
            m_per_lat = 111195.0
            m_per_lng = 111195.0 * math.cos(math.radians(c_lat))
            pm = [((p.lon - c_lng) * m_per_lng, (p.lat - c_lat) * m_per_lat) for p in five_points]
            # 1) 观察：按极角排序，形成一条不自交的环
            pm.sort(key=lambda t: math.atan2(t[1], t[0]))
            n = len(pm)
            # 2) 找最大间距段，起点取其中点（不落在点位上）
            def _seg(a, b):
                return math.hypot(b[0] - a[0], b[1] - a[1])
            best, best_gap = 0, -1.0
            for i in range(n):
                g = _seg(pm[i], pm[(i + 1) % n])
                if g > best_gap:
                    best, best_gap = i, g
            a0, a1 = pm[best], pm[(best + 1) % n]
            start_xy = ((a0[0] + a1[0]) / 2.0, (a0[1] + a1[1]) / 2.0)
            order = [start_xy] + [pm[(best + 1 + k) % n] for k in range(n)]
            # 3) 闭合 Catmull-Rom 样条：曲线严格通过每个控制点
            def _catmull(ctrl, steps=10):
                out = []
                m = len(ctrl)
                for i in range(m):
                    p0 = ctrl[(i - 1) % m]
                    p1 = ctrl[i]
                    p2 = ctrl[(i + 1) % m]
                    p3 = ctrl[(i + 2) % m]
                    for j in range(steps):
                        t = j / float(steps)
                        t2, t3 = t * t, t * t * t
                        x = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t
                                   + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2
                                   + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
                        y = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t
                                   + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2
                                   + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
                        out.append((x, y))
                return out
            ring_xy = _catmull(order, steps=6)
            waypoints = [(c_lat + y / m_per_lat, c_lng + x / m_per_lng) for x, y in ring_xy]
        # 抽稀会吃掉零点几个百分点，生成时按比例补回来，保证实际长度 >= 目标
        # 目标：实际折线长度 >= 目标，且尽量贴近整数（报文 totalDis 是整数，
        # 差超过 0.24m 会被 check_track 判不通过）
        _best = None
        for _factor in (1.000, 1.003, 1.006, 1.009, 1.012, 1.015, 1.018, 1.021, 1.024, 1.027, 1.030):
            _cand = sample_route(waypoints, total_distance_m*_factor, total_time_sec,
                                 start_time_ms, require_all=bool(five_points))
            _geo = sum(distance(_cand[i][:2], _cand[i+1][:2]) for i in range(len(_cand)-1))
            if _geo < total_distance_m:
                continue
            # 既要贴近整数，也不能离目标太远（超目标太多同样是破绽）
            _err = abs(_geo - round(_geo)) + 0.15*max(0.0, _geo - total_distance_m)
            if _best is None or _err < _best[0]:
                _best = (_err, _cand)
            if _err < 0.06:
                break
        samples = _best[1] if _best else _cand
        # 真人是"擦着点位过"：最近距离 0.7~7 m（实测样本），不是精确重合。
        # 这里只把「贴得太近（<1 m）」的采样点沿径向推开到 1.0~1.6 m，
        # 点位坐标本身不动，判定容差 10 m 依然稳过。
        if five_points and samples:
            samples = list(samples)
            _mlat = 111194.9
            _mlon = 111194.9 * math.cos(math.radians(center_lat or 0.0))
            for _p in five_points:
                for _si in range(len(samples)):
                    _la, _lo, _ts = samples[_si]
                    if distance((_la, _lo), (_p.lat, _p.lon)) >= 1.0:
                        continue
                    _dy = (_la - _p.lat) * _mlat
                    _dx = (_lo - _p.lon) * _mlon
                    _nn = math.hypot(_dx, _dy)
                    if _nn < 1e-6:
                        _ang = random.uniform(0.0, 2.0 * math.pi)
                        _dx, _dy, _nn = math.cos(_ang), math.sin(_ang), 1.0
                    _target = random.uniform(1.0, 1.6)
                    samples[_si] = (_p.lat + (_dy / _nn) * _target / _mlat,
                                    _p.lon + (_dx / _nn) * _target / _mlon,
                                    _ts)
        if False and five_points and samples:
            samples = list(samples)
            # 全局贪心：先把距离最近的一对锁住，避免两个点位抢同一个采样点
            _pairs = []
            for _pi, _p in enumerate(five_points):
                for _si in range(len(samples)):
                    _pairs.append((distance(samples[_si][:2], (_p.lat, _p.lon)), _pi, _si))
            _pairs.sort()
            _got_p, _got_s = set(), set()
            for _d, _pi, _si in _pairs:
                if _pi in _got_p or _si in _got_s:
                    continue
                # 真人是「擦着点位跑过」，最近距离 0.7~7 m（实测样本），不是精确重合；
                # 这里把采样点挪到离点位 1.2~6.5 m 的位置，方向沿用原来的偏移方向
                _cp = five_points[_pi]
                _lat0, _lon0, _ts = samples[_si]
                _off = random.uniform(1.2, 6.5)
                _dy = _lat0 - _cp.lat
                _dx = _lon0 - _cp.lon
                _norm = math.hypot(_dx, _dy)
                if _norm < 1e-12:
                    _ang = random.uniform(0.0, 2.0 * math.pi)
                    _dx, _dy, _norm = math.cos(_ang), math.sin(_ang), 1.0
                _m_lat = 111194.9
                _m_lon = 111194.9 * math.cos(math.radians(_cp.lat))
                samples[_si] = (_cp.lat + _dy / _norm * _off / _m_lat,
                                _cp.lon + _dx / _norm * _off / _m_lon,
                                _ts)
                _got_p.add(_pi)
                _got_s.add(_si)
                if len(_got_p) == len(five_points):
                    break
        # 时间戳必须严格递增：重复/回退的时间戳会让 App 算出无穷大的瞬时配速
        # （之前图上「最快配速 1'11"」就是这个尖刺）
        samples = list(samples)
        _min_dt = 1500
        for _i in range(1, len(samples)):
            _la, _lo, _ts = samples[_i]
            _pt = samples[_i - 1][2]
            if _ts <= _pt:
                samples[_i] = (_la, _lo, _pt + _min_dt)
        _tail = start_time_ms + total_time_sec * 1000
        if samples and samples[-1][2] != _tail:
            samples[-1] = (samples[-1][0], samples[-1][1], _tail)
        # 相邻点距离不该差太多：超长的段按中点补点，避免出现瞬移
        _fixed = [samples[0]]
        for _i in range(1, len(samples)):
            _a, _b = _fixed[-1], samples[_i]
            _d = distance(_a[:2], _b[:2])
            if _d > 45.0:
                _add = int(_d // 30.0)
                for _k in range(1, _add + 1):
                    _f = _k / float(_add + 1)
                    _fixed.append((_a[0] + (_b[0] - _a[0]) * _f,
                                   _a[1] + (_b[1] - _a[1]) * _f,
                                   int(_a[2] + (_b[2] - _a[2]) * _f)))
            _fixed.append(_b)
        samples = _fixed
        for index, (lat, lon, timestamp) in enumerate(samples):
            if index:
                previous = samples[index-1]
                speed = distance(previous[:2], (lat, lon))*1000/(timestamp-previous[2])
            else:
                speed = total_distance_m/total_time_sec
            points.append(GpsPoint(lat=lat, lon=lon, time=timestamp,
                                   speed=speed, accuracy=3.0, isValid=True))
        # 抽稀/插值后实际折线长度才是 App 会累加的值：以它为准（真实记录同样如此）
        geo = sum(distance(samples[i][:2], samples[i+1][:2]) for i in range(len(samples)-1))
        actual_m = round(geo, 1)
        self._actual_distance_m = actual_m
        check_track(points, actual_m, total_time_sec, start_time_ms,
                    start_time_ms+total_time_sec*1000, five_points)

        return points, five_points

    def build_submission_payload(self,
                                total_distance_m: int,
                                total_time_sec: int,
                                total_steps: int,
                                start_time_ms: int,
                                stop_time_ms: int,
                                gps_points: List[GpsPoint],
                                five_points: List[FivePoint],
                                sel_distance_m: int = 2000,
                                sel_run_time_s: int = 0,
                                calorie: int = 135,
                                avg_power: int = 150,
                                run_area_id: int = -1,
                                geo_fences_json: Optional[str] = None,
                                policy: int = 1) -> Tuple[dict, dict, str]:
        """组装完整的 save/record 报文、OBS 上传大对象与相对路径"""
        # 轨迹实际折线长度优先（抽稀后与目标值有零点几米差异）
        # 直接按传进来的轨迹算长度：报文 totalDis 取整（带小数会让签名 10501），
        # 本地几何校验用真实折线长度
        dist_for_check = sum(distance((a.lat, a.lon), (b.lat, b.lon))
                            for a, b in zip(gps_points, gps_points[1:]))
        if abs(dist_for_check - float(total_distance_m)) < max(3.0, float(total_distance_m)*0.02):
            total_distance_m = int(round(dist_for_check))
        validate_totals(total_time_sec, total_steps, start_time_ms, stop_time_ms, total_distance_m)
        check_track(gps_points, dist_for_check, total_time_sec, start_time_ms, stop_time_ms, five_points)
        complete = (total_distance_m >= sel_distance_m) and (total_time_sec >= sel_run_time_s)
        un_complete_reason = 0 if complete else 10
        avg_step_freq = round(total_steps * 60.0 / total_time_sec) if total_time_sec > 0 else 165
        # speed 字段的真实语义是「配速分钟数/公里」（实测真实记录 2396m/3517s -> speed=24.46），不是 m/s
        # 报文 speed = 配速(分钟/公里) × 1000，服务端会除以 1000 得到 24.46 这样的分钟数
        speed_val = int(round((total_time_sec / 60.0) / (total_distance_m / 1000.0) * 1000)) if total_time_sec > 0 else 6000

        # 1. 签名参数字典 (严格按照 7.3.92 规则)
        sign_map = {
            "address": "",
            "avgPower": avg_power,
            "avgStepFreq": avg_step_freq,
            "calorie": calorie,
            "complete": complete,
            "errorCode": 0,
            "faceCheck": 0,
            "geeToken": "",
            "getPrize": False,
            "goalId": "null",
            "policy": 1,
            "selDistance": sel_distance_m,
            "selRunTime": sel_run_time_s,
            "selectedUnid": self.unid,
            "speed": speed_val,
            "sportType": self.sport_type,
            "startTime": start_time_ms,
            "status": 0,
            "stopTime": stop_time_ms,
            "themeId": 0,
            "totalAscent": 0,
            "totalDis": total_distance_m,
            "totalSteps": total_steps,
            "totalTime": total_time_sec,
            "uid": self.uid,
            "unCompleteReason": un_complete_reason,
            "unauthorized": 0,
            "useMobilityTools": 0,
            "uuid": self.uuid_str,
            "validDis": total_distance_m,
            "validTime": total_time_sec
        }
        sign_map["policy"] = policy
        signature = compute_sport_signature(sign_map)
        original_sign = compute_original_sign(sign_map)

        # 2. 生成 10 秒步频与速度分桶
        speed_buckets = []
        step_buckets = []
        for i, (begin, end, count, length) in enumerate(time_buckets(
                total_time_sec, total_steps, start_time_ms, stop_time_ms, total_distance_m)):
            speed_buckets.append(SpeedBucket(length, begin, end, queueNum=i + 1))
            step_buckets.append(StepBucket(count, begin, end, queueNum=i + 1))

        all_loc_json = json.dumps([p.to_dict() for p in gps_points], separators=(",", ":"))
        five_pt_json = json.dumps([p.to_dict() for p in five_points], separators=(",", ":")) if five_points else "[]"
        # Android CreditRunPIml serializes PointJsonEntity, not the point array.
        # The inner fivePointJson remains a JSON string in this envelope.
        if self.sport_type == 1:
            envelope = {"useZip": False, "fivePointJson": five_pt_json,
                        "runAreaId": run_area_id, "freedomShowFence": False}
            if geo_fences_json is not None:
                envelope["geoFencesJson"] = geo_fences_json
            five_pt_json = json.dumps(envelope, separators=(",", ":"))
        speed_json = json.dumps([b.to_dict() for b in speed_buckets], separators=(",", ":"))
        step_json = json.dumps([b.to_dict() for b in step_buckets], separators=(",", ":"))

        # 3. 组装 save/record 报文体
        first_pt = gps_points[0] if gps_points else GpsPoint(0.0, 0.0, start_time_ms)
        save_record = {
            "address": "",
            "allLocJson": all_loc_json,
            "avgPower": avg_power,
            "avgStepFreq": avg_step_freq,
            "calorie": calorie,
            "complete": complete,
            "errorCode": 0,
            "faceCheck": 0,
            "fivePointJson": five_pt_json,
            "geeToken": "",
            "getPrize": False,
            "goalId": None,
            "isUpload": True,
            "latitude": first_pt.lat,
            "longitude": first_pt.lon,
            "maxRunTime": 7200,
            "minSteps": 2000,
            "originalSign": original_sign,
            "policy": 1,
            "recordUrl": "",
            "roomId": 0,
            "segmentJson": "[]",
            "selDistance": sel_distance_m,
            "selRunTime": sel_run_time_s,
            "selectedUnid": self.unid,
            "signature": signature,
            "speed": speed_val,
            "speedPerTenSec": [b.to_dict() for b in speed_buckets],
            "sportType": self.sport_type,
            "startTime": start_time_ms,
            "status": 0,
            "stepsPerTenSec": [b.to_dict() for b in step_buckets],
            "stopTime": stop_time_ms,
            "themeId": 0,
            "totalAscent": 0,
            "totalDis": total_distance_m,
            "totalSteps": total_steps,
            "totalTime": total_time_sec,
            "uid": self.uid,
            "unCompleteReason": un_complete_reason,
            "unauthorized": 0,
            "useMobilityTools": 0,
            "uuid": self.uuid_str,
            "validDis": total_distance_m,
            "validTime": total_time_sec
        }

        save_record["policy"] = policy

        # 4. 组装 OBS Gzip-Base64 载荷（严格按真实 App 样本结构，见 obs_real.py）
        from .obs_real import build_real_obs
        obs_payload = build_real_obs(
            gps_points,
            start_time_ms,
            self.uid,
            self.uuid_str,
            rrid="",
            five_points=five_points,
            step_freq=int(avg_step_freq) if avg_step_freq else 172,
        )

        # 5. 生成 OBS 目标对象 Key：真实样本按「北京时间小时目录 / uuid.json」
        hour_str = time.strftime("%Y%m%d%H", time.gmtime(start_time_ms / 1000.0 + 8 * 3600))
        object_key = f"run_data/{hour_str}/{self.uuid_str}.json"

        return save_record, obs_payload, object_key
