"""Android 侧入口：被 Java 通过 Chaquopy 调用。

每个函数都返回 JSON 字符串，所有异常都吃掉转成 {"ok": false, ...}，
不让 Android 进程崩。进度通过 UiBridge.log 实时推给界面。
"""
import json
import math
import os
import sys
import time
import traceback

APP_DATA = None
SESSION = {"token": None, "uid": None, "unid": None, "phone": None,
           "name": None, "gender": None}


def _push(msg: str) -> None:
    try:
        from java import jclass
        jclass("com.yjy.campusrun.UiBridge").log(str(msg))
    except Exception:
        pass


def _session_file():
    return os.path.join(APP_DATA or ".", "session.json")


def _save_session() -> None:
    try:
        with open(_session_file(), "w", encoding="utf-8") as fh:
            json.dump(SESSION, fh, ensure_ascii=False)
    except Exception:
        pass


def _load_session() -> None:
    try:
        with open(_session_file(), encoding="utf-8") as fh:
            SESSION.update(json.load(fh))
    except Exception:
        pass


def init(data_dir: str) -> str:
    global APP_DATA
    APP_DATA = data_dir
    if data_dir:
        for p in (data_dir, os.path.join(data_dir, "py")):
            if p not in sys.path:
                sys.path.insert(0, p)
    _load_session()
    return ping()


def ping() -> str:
    info = {"python": sys.version.split()[0], "platform": sys.platform, "data": APP_DATA}
    try:
        import requests
        info["requests"] = requests.__version__
    except Exception as exc:  # pragma: no cover
        info["requests"] = "missing: %s" % exc
    return json.dumps(info, ensure_ascii=False)


def _ok(**kw):
    kw.setdefault("ok", True)
    return json.dumps(kw, ensure_ascii=False)


def _coord(o, *names, default=0.0):
    """从 GeoPoint / dict 里取坐标，字段名可能是 lat/lng/lon/longitude。"""
    for n in names:
        v = None
        if isinstance(o, dict):
            v = o.get(n)
        if v is None:
            v = getattr(o, n, None)
        if v is not None:
            try:
                return float(v)
            except (TypeError, ValueError):
                continue
    return default


def _records(data):
    """服务端的记录列表有好几种套法：直接 list、data.records、data 就是 list。"""
    if isinstance(data, list):
        return data
    if not isinstance(data, dict):
        return []
    inner = data.get("data")
    if isinstance(inner, list):
        return inner
    if isinstance(inner, dict):
        for k in ("records", "list", "items", "rows", "content"):
            v = inner.get(k)
            if isinstance(v, list):
                return v
    for k in ("records", "list", "items", "rows", "content"):
        v = data.get(k)
        if isinstance(v, list):
            return v
    return []


_AUTH_HINTS = ("unauthorized", "token有误", "token 有误", "缓存中token", "token不存在",
               "登录已失效", "请重新登录", "token is invalid")


def _auth_error(data) -> bool:
    """服务端 401 / token 失效：这种情况重试和翻页都没意义，直接让用户重新登录。"""
    if not isinstance(data, dict):
        return False
    if data.get("status") == 401 or data.get("error") == 401 or data.get("code") == 401:
        return True
    blob = ("%s %s %s" % (data.get("error") or "", data.get("message") or "",
                          data.get("msg") or "")).lower()
    return any(h in blob for h in _AUTH_HINTS)


def _fail(msg, detail=""):
    """失败时顺手把 detail 的关键几行推给界面，省得为了看堆栈切到日志页。"""
    if detail:
        try:
            lines = [ln.strip() for ln in str(detail).strip().splitlines() if ln.strip()]
            for ln in lines[-6:]:
                _push("  " + ln)
        except Exception:
            pass
    return json.dumps({"ok": False, "msg": msg, "detail": detail}, ensure_ascii=False)


CKPT = [
    {"name": "点位1", "glat": 31.928765, "glon": 118.883987, "isFixed": 0},
    {"name": "点位2", "glat": 31.928346, "glon": 118.883604, "isFixed": 0},
    {"name": "点位3", "glat": 31.927564, "glon": 118.883664, "isFixed": 0},
    {"name": "点位4", "glat": 31.927624, "glon": 118.884346, "isFixed": 1},
    {"name": "点位5", "glat": 31.928302, "glon": 118.884390, "isFixed": 0},
]


# ---------------------------------------------------------------- 登录

def login(phone: str, password: str) -> str:
    try:
        from login.client import LoginClient
        _push("开始登录 %s" % phone)
        client = LoginClient()
        res = client.login(phone, password, progress_callback=_push)
        if not res.success:
            return _fail("登录失败: %s" % res.message, "code=%s" % res.error_code)
        user = res.user
        SESSION.update({
            "token": getattr(user, "token", None) or _find_token(res.raw),
            "uid": getattr(user, "uid", None),
            "unid": getattr(user, "unid", None),
            "phone": phone,
            "name": getattr(user, "name", None),
        })
        _save_session()
        _upsert_account()
        _push("登录成功: %s uid=%s" % (SESSION["name"], SESSION["uid"]))
        return _ok(name=SESSION["name"], uid=SESSION["uid"], unid=SESSION["unid"],
                   school=getattr(user, "campus_name", None) or "")
    except Exception:
        return _fail("登录异常", traceback.format_exc())


def _find_token(raw):
    try:
        data = (raw or {}).get("data") or {}
        return data.get("token")
    except Exception:
        return None


def logout() -> str:
    SESSION.update({"token": None, "uid": None, "unid": None, "phone": None, "name": None})
    _save_session()
    return _ok(msg="已退出")


def state() -> str:
    return _ok(logged=bool(SESSION.get("token")), phone=SESSION.get("phone"),
               name=SESSION.get("name"), uid=SESSION.get("uid"))


# ---------------------------------------------------------------- 规则

def _running_client():
    from running.client import RunningClient
    return RunningClient(uid=SESSION.get("uid"), token=SESSION.get("token"),
                         unid=SESSION.get("unid"))


def rules(mode=1) -> str:
    try:
        client = _running_client()
        rule = client.policy.get_run_policy(run_mode=int(mode))
        if rule is None:
            code = getattr(client.policy, "last_policy_code", None)
            msg = getattr(client.policy, "last_policy_message", "")
            if code in (11016, 11017, 11018):
                return _fail("学校现在不允许跑: %s" % msg, "时段限制，不是网络问题")
            return _fail("没拿到学校规则", "code=%s %s" % (code, msg))
        fences = client.policy.get_geo_fence() or []
        _push("规则: 模式=%s 最低=%sm 配速=%s~%s" % (
            "计分跑" if int(mode) == 1 else "自由跑",
            getattr(rule, "min_distance", "-"),
            getattr(rule, "speed_bottom", "-"), getattr(rule, "speed_top", "-")))
        return _ok(mode=int(mode),
                   min_distance=int(getattr(rule, "min_distance", 0) or 0),
                   speed_bottom=str(getattr(rule, "speed_bottom", "-")),
                   speed_top=str(getattr(rule, "speed_top", "-")),
                   step_bottom=str(getattr(rule, "step_bottom", "-")),
                   step_top=str(getattr(rule, "step_top", "-")),
                   fences=len(fences))
    except Exception:
        return _fail("查询规则异常", traceback.format_exc())


# ---------------------------------------------------------------- 跑

def plan_only(gender="male", pace_min=8) -> str:
    try:
        from running.plan import build_plan
        plan = build_plan(gender, int(pace_min))
        return _ok(report=plan.report(), ok_all=plan.ok,
                   distance=plan.distance_m, pace=plan.pace_sec, time=plan.time_sec)
    except Exception:
        return _fail("生成方案异常", traceback.format_exc())


def run(mode=1, gender="male", pace_min=0, distance=0) -> str:
    try:
        if not SESSION.get("token"):
            return _fail("还没有登录")
        from running.plan import build_plan
        client = _running_client()
        rule = client.policy.get_run_policy(run_mode=int(mode))
        pm = int(pace_min) if pace_min else None
        want = int(distance) if distance else 0
        if int(mode) == 6 and not want:
            try:
                quota = json.loads(free_quota())
                if quota.get("ok") and quota.get("cap"):
                    remain = float(quota.get("remain") or 0)
                    min_d = int(quota.get("min_distance") or 100)
                    if remain < min_d:
                        return _fail("今天的自由跑额度已经用完了（上限 %s m）"
                                     % quota.get("cap"))
                    if remain < 2400:
                        want = max(min_d, int(remain * 0.95))
                        _push("按剩余额度调整距离: %d m" % want)
            except Exception:
                pass
        plan = build_plan(gender or "male", pm, rule,
                          distance_m=(want or None))
        _push(plan.report())
        if not plan.ok:
            return _fail("方案校验不通过: %s" % "、".join(plan.failed()), plan.report())
        res = client.execute_full_run(
            target_distance_m=plan.distance_m,
            target_time_sec=plan.time_sec,
            sport_type=int(mode),
            progress_callback=_push,
        )
        return _ok(success=bool(res.success), rrid=res.rrid, valid=bool(res.is_valid),
                   distance=res.total_distance, time=res.total_time,
                   message=res.message, code=res.error_code)
    except Exception:
        return _fail("跑步异常", traceback.format_exc())


def history(sport=1) -> str:
    try:
        from history.client import HistoryClient
        client = HistoryClient(uid=SESSION.get("uid"), token=SESSION.get("token"),
                               unid=SESSION.get("unid"))
        data = None
        for _try in range(2):
            try:
                data = client.get_run_records(page_num=1, page_size=10, sport_type=sport)
                break
            except Exception as e:
                if _try == 1:
                    raise
                _push("查记录: 第 1 次失败（%s），重试" % e)
                time.sleep(0.9)
        if isinstance(data, list):
            data = {"data": {"records": data}}
        data = data or {}
        if _auth_error(data):
            _push("查记录: 服务端说登录态失效（%s）"
                  % (data.get("message") or data.get("msg") or "token 不对"))
            return _fail("这个号的登录已经过期了，在登录框重新输一次密码就好")
        err = data.get("error")
        if err not in (None, 0, 10000):
            msg = data.get("message") or data.get("msg") or ""
            _push("查记录: 服务端返回 %s %s" % (err, msg))
            if err in (11016, 11017, 11018):
                return _fail("学校现在不在跑步时段（%s），记录还是能查的，稍后再试" % msg)
            return _fail("查记录失败（%s %s）" % (err, msg))
        rows = []
        for it in _records(data):
            if not isinstance(it, dict):
                continue
            rows.append({
                "rrid": it.get("rrid"),
                "distance": it.get("totalDis"),
                "time": it.get("totalTime"),
                "status": it.get("status"),
                "date": it.get("startTime"),
            })
        return _ok(count=len(rows), items=rows)
    except Exception:
        return _fail("查询记录异常", traceback.format_exc())


# ---------------------------------------------------------------- 账号库

def _accounts_file():
    return os.path.join(APP_DATA or ".", "accounts.json")


def _load_accounts():
    try:
        with open(_accounts_file(), encoding="utf-8") as fh:
            data = json.load(fh)
            if isinstance(data, dict) and "items" in data:
                return data
    except Exception:
        pass
    return {"active": None, "items": []}


def _save_accounts(data):
    try:
        with open(_accounts_file(), "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1)
    except Exception:
        pass


def _upsert_account():
    if not SESSION.get("phone"):
        return
    data = _load_accounts()
    items = [it for it in data.get("items", []) if it.get("phone") != SESSION["phone"]]
    _old = None
    for it in data.get("items", []):
        if it.get("phone") == SESSION["phone"]:
            _old = it
            break
    _g = SESSION.get("gender") or (_old or {}).get("gender") or "male"
    SESSION["gender"] = _g
    items.insert(0, {
        "phone": SESSION["phone"],
        "token": SESSION.get("token"),
        "uid": SESSION.get("uid"),
        "unid": SESSION.get("unid"),
        "name": SESSION.get("name"),
        "gender": _g,
        "at": int(time.time()),
    })
    data["items"] = items[:12]
    data["active"] = SESSION["phone"]
    _save_accounts(data)


def accounts() -> str:
    try:
        data = _load_accounts()
        rows = []
        for it in data.get("items", []):
            rows.append({
                "phone": it.get("phone"),
                "name": it.get("name") or "",
                "uid": it.get("uid"),
                "has_token": bool(it.get("token")),
                "gender": it.get("gender") or "",
                "active": it.get("phone") == SESSION.get("phone"),
            })
        return _ok(items=rows, count=len(rows))
    except Exception:
        return _fail("读取账号库异常", traceback.format_exc())


def switch_account(phone: str) -> str:
    """用库里缓存的令牌直接切号，不重过滑块。"""
    try:
        data = _load_accounts()
        target = None
        for it in data.get("items", []):
            if it.get("phone") == phone:
                target = it
                break
        if not target:
            return _fail("账号库里没有 %s" % phone)
        if not target.get("token"):
            return _fail("这个号没有缓存令牌，需要输一次密码")
        SESSION.update({
            "token": target.get("token"),
            "uid": target.get("uid"),
            "unid": target.get("unid"),
            "phone": target.get("phone"),
            "name": target.get("name"),
            "gender": target.get("gender") or "male",
        })
        _save_session()
        data["active"] = phone
        _save_accounts(data)
        # 验证令牌是否还有效
        fresh = False
        try:
            from history.client import HistoryClient
            hc = HistoryClient(uid=SESSION["uid"], token=SESSION["token"], unid=SESSION["unid"])
            probe = hc.get_run_records(page_num=1, page_size=1)
            fresh = not _auth_error(probe)
        except Exception as e:
            _push("令牌探活失败（%s），当作需要重新登录" % e)
            fresh = False
        if fresh:
            _push("已切换到 %s（令牌有效，免滑块）" % (SESSION.get("name") or phone))
            return _ok(name=SESSION.get("name"), phone=phone, token_fresh=True)
        # 令牌失效：清掉这个号的 token，别让它反复报同一句
        for it in data.get("items", []):
            if it.get("phone") == phone:
                it["token"] = None
                break
        _save_accounts(data)
        SESSION["token"] = None
        _save_session()
        _push("这个号的令牌已经失效了（服务端说 token 不对），输一次密码就能继续用")
        return _ok(name=SESSION.get("name"), phone=phone, token_fresh=False, need_login=True)
    except Exception:
        return _fail("切换账号异常", traceback.format_exc())


def set_gender(phone: str, gender: str) -> str:
    """给账号库里的号标记性别；传空串表示不记（按男性规则算）。"""
    try:
        g = (gender or "").strip().lower()
        if g in ("m", "male", "男", "男生"):
            g = "male"
        elif g in ("f", "female", "女", "女生"):
            g = "female"
        elif g == "":
            g = ""
        else:
            return _fail("性别只能填 male 或 female")
        data = _load_accounts()
        hit = False
        for it in data.get("items", []):
            if it.get("phone") == phone:
                it["gender"] = g
                hit = True
                break
        if not hit:
            return _fail("账号库里没有 %s" % phone)
        _save_accounts(data)
        if SESSION.get("phone") == phone:
            SESSION["gender"] = g or "male"
        label = {"male": "男（最低 2.4 公里）", "female": "女（最低 2.0 公里）"}.get(g, "未标记")
        _push("已把 %s 标记为 %s" % (phone, label))
        return _ok(phone=phone, gender=g)
    except Exception:
        return _fail("标记性别异常", traceback.format_exc())


def current_gender() -> str:
    """当前账号的性别，没标记就当男。"""
    g = SESSION.get("gender")
    if not g:
        data = _load_accounts()
        for it in data.get("items", []):
            if it.get("phone") == SESSION.get("phone"):
                g = it.get("gender")
                break
    return g or "male"


def forget_account(phone: str) -> str:
    try:
        data = _load_accounts()
        data["items"] = [it for it in data.get("items", []) if it.get("phone") != phone]
        if data.get("active") == phone:
            data["active"] = None
        _save_accounts(data)
        return _ok(msg="已移除 %s" % phone)
    except Exception:
        return _fail("移除账号异常", traceback.format_exc())


# ---------------------------------------------------------------- 今日 / 记录 / 点位

def today() -> str:
    """今日已跑多少：计分跑条数与自由跑里程，避免白占当天名额。"""
    try:
        from history.client import HistoryClient
        from datetime import datetime, timezone, timedelta
        bj = timezone(timedelta(hours=8))
        hc = HistoryClient(uid=SESSION.get("uid"), token=SESSION.get("token"),
                           unid=SESSION.get("unid"))
        out = {"scored": 0, "scored_distance": 0.0, "free": 0, "free_distance": 0.0}
        for sport in (1, 6):
            data = hc.get_run_records(page_num=1, page_size=20, sport_type=sport) or {}
            if _auth_error(data):
                return _fail("这个号的登录已经过期了，在登录框重新输一次密码就好")
            for it in _records(data):
                if not isinstance(it, dict):
                    continue
                ms = it.get("startTime") or 0
                try:
                    day = datetime.fromtimestamp(int(ms) / 1000.0, bj).date()
                except Exception:
                    continue
                if day != datetime.now(bj).date():
                    continue
                key = "scored" if sport == 1 else "free"
                out[key] += 1
                out[key + "_distance"] += float(it.get("totalDis") or 0)
        return _ok(**out)
    except Exception:
        return _fail("查询今日记录异常", traceback.format_exc())


def checkpoints() -> str:
    """只读：官方下发的点位（计分跑必经点）。"""
    try:
        client = _running_client()
        fences = client.policy.get_geo_fence() or []
        rows = []
        for f in fences:
            try:
                pts = client.policy.get_checkpoints_for_run(f)
            except Exception:
                pts = None
            if not pts:
                continue
            for p in pts:
                data = p if isinstance(p, dict) else vars(p)
                rows.append({
                    "name": data.get("name") or data.get("pointName") or "",
                    "lat": data.get("glat") or data.get("lat"),
                    "lng": data.get("glon") or data.get("lon") or data.get("lng"),
                    "fixed": int(data.get("isFixed") or 0),
                })
        return _ok(items=rows, count=len(rows))
    except Exception:
        return _fail("查询点位异常", traceback.format_exc())


# ---------------------------------------------------------------- 学期 / 额度

def semester(mode=1) -> str:
    """学期进度与目标（学校没开学分目标时会返回空）。"""
    try:
        client = _running_client()
        summary = {}
        goals = {}
        try:
            summary = client.policy.get_semester_summary() or {}
        except Exception as exc:
            _push("学期汇总读取失败: %s" % exc)
        try:
            goals = client.policy.get_run_goals() or {}
        except Exception as exc:
            _push("跑步目标读取失败: %s" % exc)
        info = None
        try:
            info = client.policy.get_semester_info(run_mode=int(mode))
        except Exception:
            pass
        flat = {}
        for src in (summary, goals):
            data = src.get("data") if isinstance(src, dict) else None
            if isinstance(data, dict):
                for k, v in data.items():
                    if isinstance(v, (str, int, float)) and len(flat) < 10:
                        flat[k] = v
        if info is not None:
            for k in ("semester_name", "start_date", "end_date", "total_distance", "finish_times"):
                v = getattr(info, k, None)
                if v not in (None, ""):
                    flat[k] = v
        if not flat:
            return _ok(empty=True, msg="这个账号没有学期目标数据")
        return _ok(data=flat)
    except Exception:
        return _fail("查询学期进度异常", traceback.format_exc())


def free_quota() -> str:
    """自由跑今天还能跑多少米。"""
    try:
        client = _running_client()
        rule = client.policy.get_run_policy(run_mode=6)
        cap = int(getattr(rule, "day_goal", 0) or 0) if rule else 0
        min_d = int(getattr(rule, "min_distance", 0) or 0) if rule else 0
        done = 0.0
        try:
            from history.client import HistoryClient
            from datetime import datetime, timezone, timedelta
            bj = timezone(timedelta(hours=8))
            hc = HistoryClient(uid=SESSION.get("uid"), token=SESSION.get("token"),
                               unid=SESSION.get("unid"))
            data = hc.get_run_records(page_num=1, page_size=20, sport_type=6) or {}
            for it in _records(data):
                if not isinstance(it, dict):
                    continue
                try:
                    day = datetime.fromtimestamp(int(it.get("startTime") or 0) / 1000.0, bj).date()
                except Exception:
                    continue
                if day == datetime.now(bj).date():
                    done += float(it.get("totalDis") or 0)
        except Exception:
            pass
        remain = max(0.0, cap - done) if cap > 0 else 1000000
        _push("自由跑额度: 上限 %sm 今日已跑 %.0fm 剩余 %.0fm" % (cap or "不限", done, remain))
        return _ok(cap=cap, done=round(done, 1), remain=round(remain, 1), min_distance=min_d)
    except Exception:
        return _fail("查询自由跑额度异常", traceback.format_exc())


# ---------------------------------------------------------------- 多号串行

def run_all(mode=1, gender="male", pace_min=0) -> str:
    """账号库里所有带令牌的号，依次跑一次；每号每天只有一次计分机会。"""
    try:
        if not SESSION.get("token"):
            return _fail("还没有登录")
        data = _load_accounts()
        targets = [it for it in data.get("items", []) if it.get("token")]
        if not targets:
            return _fail("账号库里没有带令牌的号")
        keep = dict(SESSION)
        results = []
        for it in targets:
            phone = it.get("phone")
            _push("—— 开始 %s ——" % phone)
            SESSION.update({
                "token": it.get("token"), "uid": it.get("uid"),
                "unid": it.get("unid"), "phone": phone, "name": it.get("name"),
            })
            _save_session()
            try:
                from running.plan import build_plan
                client = _running_client()
                rule = client.policy.get_run_policy(run_mode=int(mode))
                plan = build_plan(gender or "male", int(pace_min) or None, rule)
                if not plan.ok:
                    results.append({"phone": phone, "ok": False,
                                    "msg": "方案不通过: %s" % "、".join(plan.failed())})
                    continue
                res = client.execute_full_run(
                    target_distance_m=plan.distance_m,
                    target_time_sec=plan.time_sec,
                    sport_type=int(mode),
                    progress_callback=_push,
                )
                results.append({
                    "phone": phone, "name": it.get("name"),
                    "ok": bool(res.success), "rrid": res.rrid,
                    "valid": bool(res.is_valid),
                    "distance": res.total_distance, "time": res.total_time,
                    "msg": res.message,
                })
            except Exception as exc:
                results.append({"phone": phone, "ok": False, "msg": str(exc)[:120]})
        SESSION.update(keep)
        _save_session()
        done = sum(1 for r in results if r.get("ok"))
        _push("批量结束: %d/%d 成功" % (done, len(results)))
        return _ok(total=len(results), success=done, results=results)
    except Exception:
        return _fail("批量跑异常", traceback.format_exc())


# ---------------------------------------------------------------- 轨迹预览

def preview_route(mode=1, gender="male", pace_min=0) -> str:
    """只算轨迹不提交，给界面画图用。规则/围栏拿不到也照画，用默认值兜底。"""
    try:
        if not SESSION.get("token"):
            return _fail("还没有登录")
        from running.plan import build_plan
        from running.builder import RunningTrackBuilder

        client = _running_client()
        rule = None
        try:
            rule = client.policy.get_run_policy(run_mode=int(mode))
        except Exception as exc:
            _push("预览: 没拿到学校规则（%s），按默认规则画" % exc.__class__.__name__)
        if rule is None:
            _push("预览: 用默认规则 —— 距离按组别最低，配速按你选的档位")

        plan = build_plan(gender or "male", int(pace_min) or None, rule)
        if not plan.ok:
            return _fail("方案不通过: %s" % "、".join(plan.failed()), plan.report())

        checkpoints = []
        center_lat, center_lng = 31.928120, 118.883998
        fences = []
        try:
            fences = client.policy.get_geo_fence() or []
        except Exception:
            fences = []
        fences_n = len(fences)

        if int(mode) == 1:
            for f in fences:
                try:
                    pts = client.policy.get_checkpoints_for_run(f) or []
                except Exception as exc:
                    _push("预览: 点位查询失败（%s），试试下一个围栏" % exc.__class__.__name__)
                    pts = []
                for cp in pts:
                    try:
                        d = dict(cp) if isinstance(cp, dict) else dict(vars(cp))
                    except Exception:
                        continue
                    checkpoints.append(d)
                if checkpoints:
                    poly = getattr(f, "polygon_points", None) or []
                    if poly:
                        center_lat = sum(_coord(p, "lat", "latitude") for p in poly) / len(poly)
                        center_lng = sum(_coord(p, "lng", "lon", "longitude") for p in poly) / len(poly)
                    break
            if not checkpoints:
                _push("预览: 这个号没取到官方点位，按自由路线画（形状仍是闭环）")

        _push("预览: %d m / %s，点位 %d 个，围栏 %d 个" % (
            plan.distance_m, "%d'%02d\"" % (plan.pace_sec // 60, plan.pace_sec % 60),
            len(checkpoints), fences_n))

        start_ms = int(time.time() * 1000) - plan.time_sec * 1000
        b = RunningTrackBuilder(uid=SESSION.get("uid") or 1,
                                unid=SESSION.get("unid") or 114201,
                                sport_type=int(mode), uuid_str="preview-0001")
        pts, five = b.generate_track_around_points(
            center_lat=center_lat, center_lng=center_lng, checkpoints=checkpoints,
            total_distance_m=plan.distance_m, total_time_sec=plan.time_sec,
            start_time_ms=start_ms)
        if not pts:
            return _fail("轨迹是空的，没画出来")

        step = max(1, len(pts) // 160)
        path = [[round(p.lat, 6), round(p.lon, 6)] for p in pts[::step]]
        last = [round(pts[-1].lat, 6), round(pts[-1].lon, 6)]
        if path[-1] != last:
            path.append(last)
        marks = []
        if checkpoints:            # 没取到官方点位就别画点，免得以为要打卡
            for f in five:
                marks.append([round(f.lat, 6), round(f.lon, 6), 1 if f.isFixed else 0])

        lats = [q[0] for q in path]
        lngs = [q[1] for q in path]
        box = [min(lats), min(lngs), max(lats), max(lngs)]
        _push("预览: 画出 %d 个点（原始 %d 点），覆盖 %.0f×%.0f m" % (
            len(path), len(pts),
            (box[2] - box[0]) * 111195,
            (box[3] - box[1]) * 111195 * math.cos(math.radians(box[0]))))
        return _ok(path=path, marks=marks, box=box,
                   distance=plan.distance_m, time=plan.time_sec,
                   pace="%d'%02d\"" % (plan.pace_sec // 60, plan.pace_sec % 60),
                   points=len(pts), fences=fences_n)
    except Exception:
        return _fail("轨迹预览异常", traceback.format_exc())


# ---------------------------------------------------------------- 自检

def selftest() -> str:
    """离线自检：方案 → 轨迹 → 报文 → 一致性校验，全程不联网。"""
    try:
        from running.plan import build_plan
        from running.builder import RunningTrackBuilder
        from running.consistency import check_track, distance

        plan = build_plan("male", 8)
        if not plan.ok:
            return _fail("方案校验不通过", plan.report())

        start = int(time.time() * 1000) - plan.time_sec * 1000
        b = RunningTrackBuilder(uid=1, unid=114201, sport_type=1, uuid_str="selftest-0001")
        pts, five = b.generate_track_around_points(
            center_lat=31.928120,
            center_lng=118.883998,
            checkpoints=CKPT,
            total_distance_m=plan.distance_m,
            total_time_sec=plan.time_sec,
            start_time_ms=start,
        )
        geo = sum(distance((a.lat, a.lon), (c.lat, c.lon)) for a, c in zip(pts, pts[1:]))
        check_track(pts, geo, plan.time_sec, start, start + plan.time_sec * 1000, five)
        save, obs, obj_key = b.build_submission_payload(
            total_distance_m=int(round(geo)),
            total_time_sec=plan.time_sec,
            total_steps=plan.steps,
            start_time_ms=start,
            stop_time_ms=start + plan.time_sec * 1000,
            gps_points=pts,
            five_points=five,
        )
        return _ok(
            python=sys.version.split()[0],
            plan="%d m / %s / %d s" % (plan.distance_m,
                                        "%d'%02d\"" % (plan.pace_sec // 60, plan.pace_sec % 60),
                                        plan.time_sec),
            points=len(pts),
            checkpoints=len(five),
            distance=round(geo, 1),
            total_dis=save.get("totalDis"),
            total_time=save.get("totalTime"),
            total_steps=save.get("totalSteps"),
            speed=save.get("speed"),
            status=save.get("status"),
            obs_keys=len(obs),
            obs_key=obj_key,
        )
    except Exception:
        return _fail("自检失败", traceback.format_exc())
