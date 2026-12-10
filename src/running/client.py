# -*- coding: utf-8 -*-
import json
import os
import sys
import time
import urllib.request
import random
import uuid
from typing import Optional, Dict, Any, Union, List, Callable

cur_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(cur_dir)
for p in [cur_dir, parent_dir]:
    if p not in sys.path:
        sys.path.insert(0, p)

from core.client import BaseNetSecClient
from profile.client import ProfileClient
from policy.client import PolicyClient
from history.client import HistoryClient
from telemetry.client import TelemetryClient
from .config import (
    URL_OBS_TEMPORARY_URL,
    URL_SAVE_RECORD,
    URL_RUN_DETAIL_CONFIG,
    OBS_BUCKET_NAME
)
from .models import RunningSubmissionResult
from .builder import RunningTrackBuilder


class RunningClient(BaseNetSecClient):
    """运动世界校园 7.3.92 跑步提交与 OBS 上传客户端"""

    def __init__(self,
                 uid: Optional[Union[int, str]] = None,
                 token: Optional[str] = None,
                 unid: Optional[Union[int, str]] = None,
                 device_config: Optional[Dict[str, Any]] = None):
        super().__init__(uid=uid, token=token, unid=unid, device_config=device_config)
        self.telemetry = TelemetryClient(device_config=self.device_config)
        self.profile = ProfileClient(uid=uid, token=token, unid=unid, device_config=self.device_config)
        self.policy = PolicyClient(uid=uid, token=token, unid=unid, device_config=self.device_config)
        self.history = HistoryClient(uid=uid, token=token, unid=unid, device_config=self.device_config)

    def set_credentials(self, uid: Optional[Union[int, str]], token: Optional[str], unid: Optional[Union[int, str]] = None):
        super().set_credentials(uid, token, unid)
        self.profile.set_credentials(uid, token, unid)
        self.policy.set_credentials(uid, token, unid)
        self.history.set_credentials(uid, token, unid)

    def request_obs_upload_url(self, object_key: str) -> dict:
        """向网关申请华为云 OBS 预签名上传地址 (/api/obs/temporary/url)"""
        body = {
            "bucketName": OBS_BUCKET_NAME,
            "objectKey": object_key,
            "method": "Put",
            "contentType": "text/plain"
        }
        res = self.execute_request("POST", URL_OBS_TEMPORARY_URL, body_plain=body)
        if isinstance(res, dict) and res.get("error") == 10000 and "data" in res:
            data = res["data"]
            if isinstance(data, str):
                try:
                    data = json.loads(data)
                except Exception:
                    pass
            return {"error": 10000, "data": data}
        return res if isinstance(res, dict) else {"error": -1, "message": str(res)}

    def upload_to_obs(self, signed_url: str, signed_headers: dict, payload: dict) -> dict:
        """直接以 PUT 请求向华为云 OBS 存储桶异步推送轨迹与步频载荷"""
        data_bytes = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        headers = dict(signed_headers or {"Content-Type": "text/plain"})
        req = urllib.request.Request(signed_url, data=data_bytes, headers=headers, method="PUT")
        try:
            with urllib.request.urlopen(req, context=self.ssl_ctx, timeout=30) as resp:
                if 200 <= resp.status < 300:
                    return {"error": 10000, "message": "轨迹上传成功"}
                return {"error": resp.status, "message": f"轨迹上传被拒绝（HTTP {resp.status}）"}
        except urllib.error.HTTPError as e:
            return {"error": e.code, "message": f"轨迹上传失败: {e.reason}"}
        except Exception as e:
            return {"error": -1, "message": f"轨迹上传网络异常: {e}"}

    def submit_record(self, save_body: dict) -> dict:
        """核心跑步记录结算上报 (/api/v70260/runnings/save/record)"""
        return self.execute_request("POST", URL_SAVE_RECORD, body_plain=save_body)

    def get_rundetail_config(self, sport_type: int = 1) -> dict:
        """拉取跑步详情页配置 (/api/v70340/activity/rundetail/config)"""
        return self.execute_request("GET", f"{URL_RUN_DETAIL_CONFIG}?sportType={sport_type}")

    def execute_full_run(self,
                         target_distance_m: int = 2100,
                         target_time_sec: int = 780,
                         sport_type: int = 1,
                         progress_callback: Optional[Callable[[str], None]] = None) -> RunningSubmissionResult:
        """按照 7.3.92 实机抓包全时序规范执行拟人跑步结算全流程"""
        def log(msg: str):
            if progress_callback:
                progress_callback(msg)

        if not self.uid or not self.token:
            return RunningSubmissionResult(success=False, message="缺少鉴权凭据 (uid/token)")

        # Use the same school policy for point issuance and record construction.
        rule = self.policy.get_run_policy(run_mode=sport_type)
        if rule is None:
            _code = getattr(self.policy, "last_policy_code", None)
            _msg = getattr(self.policy, "last_policy_message", None) or ""
            if _code in (11016, 11017, 11018):
                return RunningSubmissionResult(
                    success=False,
                    message="现在不在学校允许的跑步时段内（%s）" % (_msg or ("错误码 %s" % _code)))
            if _code not in (None, -1):
                return RunningSubmissionResult(
                    success=False, message="服务端拒绝：%s" % (_msg or ("错误码 %s" % _code)))
            return RunningSubmissionResult(
                success=False,
                message="没拿到学校规则（网络抖动，重试 3 次仍失败），过一会儿再跑一次即可")
        try:
            minimum_distance = rule.min_distance
            minimum_time = int((rule.raw.get("runRuleModel") or {}).get("minRunTime", 0))
            policy = int(rule.raw.get("policy", 1))
            if minimum_distance <= 0 or minimum_time < 0:
                raise ValueError("学校距离或时长规则无效")
        except (TypeError, ValueError, AttributeError) as exc:
            return RunningSubmissionResult(success=False, message=f"学校规则无法解析: {exc}")
        log(f"学校规则: 最低距离={minimum_distance}m 最低时长={minimum_time}s")

        # 1. 冷启动时间校准与行为埋点
        st1 = self.profile.get_server_time()
        t_now_ms = st1.server_timestamp_ms
        log(f"时钟校准: 成功 时间戳={t_now_ms} 偏差={st1.offset_seconds:+.3f}s")
        if self.unid:
            self.telemetry.send_startup_pv(uid=int(self.uid), unid=int(self.unid))
            self.telemetry.send_page_exposure(unid=int(self.unid))

        # 2. 拉取电子围栏与打卡点
        fences = self.policy.get_geo_fence()
        run_uuid = (os.environ.get("RUN_UUID", "") or "").strip() or str(uuid.uuid4())
        if os.environ.get("RUN_UUID", "").strip():
            log(f"记录号覆盖: 复用 {run_uuid}（用于覆盖/迁移历史记录）")
        checkpoints = []
        center_lat, center_lng = 0.0, 0.0  # 默认通用占位坐标
        _c = (os.environ.get("RUN_CENTER", "") or "").strip()
        if _c:
            try:
                _a, _b = _c.split(",")
                center_lat, center_lng = float(_a), float(_b)
                log(f"中心坐标覆盖: {center_lat:.6f},{center_lng:.6f}（无围栏场景）")
            except Exception:
                log("中心坐标覆盖: 格式应为 纬度,经度，已忽略")
        if fences and len(fences) > 0:
            f = fences[0]
            checkpoints = [{"lat": cp.lat, "lng": cp.lng, "name": cp.name} for cp in f.check_points]
            if f.polygon_points:
                center_lat = f.polygon_points[0].lat
                center_lng = f.polygon_points[0].lng
            if sport_type == 1 and not checkpoints:
                live = self.policy.get_checkpoints_for_run(f, uuid_str=run_uuid, rule=rule)
                if live:
                    checkpoints = [point.as_checkpoint() for point in live]
                    log(f"官方点位: 成功 来源=下发点位 点数={len(checkpoints)}")
                else:
                    log(f"官方点位: 失败 原因={self.policy.last_checkpoint_error}；继续使用本地圆形五点兜底")
            log(f"围栏关联: 成功 名称={f.fence_name} 点位数={len(checkpoints)}")
            # 随机点位自适应：服务端每次下发的点位不同，闭环周长可能超过目标距离。
            # 目标距离装不下闭环时，轨迹会漏点被判未完成，这里按实际闭环上调。
            if checkpoints:
                try:
                    from .consistency import distance as _dist
                    _ring = []
                    for _c in checkpoints:
                        _la = _c.get("glat", _c.get("lat"))
                        _lo = _c.get("glon", _c.get("lng", _c.get("lon")))
                        if _la is None or _lo is None:
                            continue
                        _ring.append((float(_la), float(_lo)))
                    if len(_ring) >= 2:
                        _ring_m = sum(_dist(_ring[i], _ring[(i + 1) % len(_ring)])
                                      for i in range(len(_ring)))
                        log(f"点位闭环: 点数={len(_ring)} 周长={_ring_m:.0f}m 目标={target_distance_m}m")
                        if _ring_m > target_distance_m + 1:
                            target_distance_m = int(round(_ring_m * 1.05))
                            log(f"距离上调: 闭环更长得走完 -> {target_distance_m}m")
                        try:
                            with open(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
                                    os.path.abspath(__file__)))), "_ckpt_last.json"), "w", encoding="utf-8") as _fh:
                                json.dump(checkpoints, _fh, ensure_ascii=False, indent=1)
                        except OSError:
                            pass
                except Exception as _exc:
                    log(f"点位闭环: 计算失败 {_exc}")
        else:
            log("围栏关联: 未命中 策略=环形合规兜底")

        # 3. 拟人运动学轨迹生成
        stop_time_ms = t_now_ms
        start_time_ms = stop_time_ms - (target_time_sec * 1000)
        _env_start = os.environ.get("RUN_START_MS", "").strip()
        if _env_start:
            try:
                start_time_ms = int(_env_start)
                stop_time_ms = start_time_ms + target_time_sec * 1000
                log(f"时间覆盖: 使用指定开始时间 start={start_time_ms} stop={stop_time_ms}")
            except ValueError:
                log(f"时间覆盖: 指定的开始时间不合法 value={_env_start}")
        # 步频优先：默认 172 步/分（人类慢跑区间 160~185），可用环境变量 RUN_STEP_FREQ 覆盖。
        # 原实现 dist/0.72 在 5:53/km 下会算出 236 步/分，超过学校 stepTop 阈值（通常 200），
        # 服务端 avgStepFreq 与 stepsPerTenSec 分桶会同时异常，属最容易被抓的破绽。
        try:
            _step_freq = int(os.environ.get("RUN_STEP_FREQ", "172") or 0)
        except ValueError:
            _step_freq = 172
        if _step_freq > 0:
            total_steps = int(_step_freq * target_time_sec / 60.0 * random.uniform(0.995, 1.005))
        else:
            total_steps = int((target_distance_m / 0.72) * random.uniform(0.96, 1.04))

        builder = RunningTrackBuilder(uid=int(self.uid), unid=int(self.unid or 0),
                                      sport_type=sport_type, uuid_str=run_uuid)
        try:
            gps_pts, five_pts = builder.generate_track_around_points(
                center_lat=center_lat,
                center_lng=center_lng,
                checkpoints=checkpoints,
                total_distance_m=target_distance_m,
                total_time_sec=target_time_sec,
                start_time_ms=start_time_ms
            )

            save_record, obs_payload, obj_key = builder.build_submission_payload(
                total_distance_m=target_distance_m,
                total_time_sec=target_time_sec,
                total_steps=total_steps,
                start_time_ms=start_time_ms,
                stop_time_ms=stop_time_ms,
                gps_points=gps_pts,
                five_points=five_pts,
                sel_distance_m=minimum_distance,
                sel_run_time_s=minimum_time,
                policy=policy,
                run_area_id=self.policy.last_checkpoint_area_id,
                geo_fences_json=json.dumps([f.raw for f in fences], separators=(",", ":"))
            )
        except (TypeError, ValueError) as exc:
            return RunningSubmissionResult(success=False, message=f"本地一致性校验失败: {exc}")
        log(f"轨迹合成: 成功 距离={target_distance_m}m 耗时={target_time_sec}s 点数={len(gps_pts)} 步数={total_steps} 配速={save_record['speed']}")

        # 4. 云存储预签名上传
        obs_res = self.request_obs_upload_url(object_key=obj_key)
        if obs_res.get("error") != 10000 or not obs_res.get("data"):
            err = obs_res.get("message", "上传凭证申请失败")
            log(f"轨迹上传: 失败 原因={err}")
            return RunningSubmissionResult(success=False, message=f"申请轨迹上传凭证失败: {err}", raw=obs_res)

        obs_info = obs_res["data"]
        signed_url = obs_info.get("signedUrl")
        signed_headers = obs_info.get("actualSignedRequestHeaders") or {"Content-Type": "text/plain"}
        put_res = self.upload_to_obs(signed_url, signed_headers, obs_payload)
        if put_res.get("error") != 10000:
            err = put_res.get("message", "推送失败")
            log(f"轨迹上传: 失败 原因={err}")
            return RunningSubmissionResult(success=False, message=f"轨迹推送失败: {err}", raw=put_res)
        log(f"轨迹上传: 成功 对象={obj_key}")

        # 5. 核心跑步结算上报 (save/record)
        sub_res = self.submit_record(save_record)
        if not isinstance(sub_res, dict) or sub_res.get("error") != 10000:
            code = sub_res.get("error", -1) if isinstance(sub_res, dict) else -1
            msg = sub_res.get("message", "结算上报失败") if isinstance(sub_res, dict) else str(sub_res)
            log(f"成绩结算: 失败 code={code} 原因={msg}")
            return RunningSubmissionResult(success=False, error_code=code, message=msg, raw=sub_res)

        data = sub_res.get("data") or {}
        rrid = data.get("rrid") or data.get("id")
        log(f"成绩结算: 成功 rrid={rrid}")

        # 6. 跑后实时成绩与状态回查
        time.sleep(0.5)
        record_detail = self.history.get_one_record(rrid=rrid) if rrid else None
        is_valid = record_detail.is_valid if record_detail else True
        
        # 跑后触发详情配置与看盘回刷
        self.get_rundetail_config(sport_type=sport_type)
        if self.unid:
            self.telemetry.send_page_exposure(unid=int(self.unid))

        log(f"判定结果: {'达标' if is_valid else '未达标'}")
        return RunningSubmissionResult(
            success=True,
            rrid=rrid,
            error_code=10000,
            message="跑步提交与结算完成",
            total_distance=float(target_distance_m),
            total_time=int(target_time_sec),
            is_valid=is_valid,
            raw=sub_res
        )
