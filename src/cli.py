# -*- coding: utf-8 -*-
"""校园跑 7.3.92 —— 命令行 / 交互式入口。

设计要点：
1. 登录成功后把 token 缓存到 exe 同级的 .session.json，下次直接复用，
   避免反复登录触发服务端的「单设备保护」（10121，锁 1 小时）。
2. 没带任何参数运行 = 进入交互菜单；带参数运行 = 纯命令行模式。
3. 任何异常都不把 traceback 甩到屏幕上，写进 logs\\ 目录再给一句人话。
"""
import argparse
import accounts as acct
import ui
import getpass
import json
import os
import random
import re
import sys
import time
import traceback
from datetime import datetime, timedelta, timezone

# Windows 控制台默认不是 UTF-8，中文会变成乱码；stdout / stderr 都要接管
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

# ---------------------------------------------------------------- 路径

def app_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


APP_HOME = app_dir()
SESSION_FILE = os.path.join(APP_HOME, ".session.json")
LOG_DIR = os.path.join(APP_HOME, "logs")
ROUTE_FILE = os.path.join(APP_HOME, "route_road.json")

sys.path.insert(0, APP_HOME)

from sport_client import SportClient792          # noqa: E402
from history.models import parse_history_records, history_record_status  # noqa: E402

BEIJING = timezone(timedelta(hours=8))

# Windows 控制台里 getpass 走 msvcrt 逐键读取，中文输入法常把数字吞掉，
# 所以默认用普通输入（明文回显），想要遮挡再加 --mask
MASK_PASSWORD = False


ACCOUNT_FILE = os.path.join(APP_HOME, "account.txt")


def _read_line_ctrl(prompt):
    """Windows 下用 getwch 自己收键盘：回车一定生效，不受输入法候选框影响。"""
    if os.name != "nt" or not sys.stdin.isatty():
        return input(prompt)
    import msvcrt
    sys.stdout.write(prompt)
    sys.stdout.flush()
    buf = []
    while True:
        ch = msvcrt.getwch()
        if ch in ("\r", "\n"):
            sys.stdout.write("\n")
            sys.stdout.flush()
            return "".join(buf)
        if ch == "\x03":
            raise KeyboardInterrupt
        if ch == "\x1b":
            sys.stdout.write("\n")
            sys.stdout.flush()
            return ""
        if ch in ("\x00", "\xe0"):
            msvcrt.getwch()
            continue
        if ch == "\b":
            if buf:
                buf.pop()
                sys.stdout.write("\b \b")
                sys.stdout.flush()
            continue
        buf.append(ch)
        sys.stdout.write(ch)
        sys.stdout.flush()


def fix_console():
    """关掉快速编辑模式：鼠标点过窗口后，控制台会停止读取按键，看起来就是回车失灵。"""
    if os.name != "nt":
        return
    try:
        import ctypes
        from ctypes import wintypes
        k = ctypes.windll.kernel32
        h = k.GetStdHandle(-10)
        mode = wintypes.DWORD()
        if k.GetConsoleMode(h, ctypes.byref(mode)):
            new = (mode.value | 0x0080) & ~0x0040
            k.SetConsoleMode(h, new)
    except Exception:                                  # noqa: BLE001
        pass


def read_key(prompt="请选择: "):
    """单键响应：按下数字就执行，不需要回车（回车失灵时的兜底）。"""
    if os.name != "nt" or not sys.stdin.isatty():
        return safe_input(prompt).strip()
    import msvcrt
    sys.stdout.write(prompt)
    sys.stdout.flush()
    while True:
        ch = msvcrt.getwch()
        if ch == "\x03":
            raise KeyboardInterrupt
        if ch in ("\x00", "\xe0"):
            msvcrt.getwch()
            continue
        if ch in ("\r", "\n"):
            continue
        sys.stdout.write(ch + "\n")
        sys.stdout.flush()
        return ch


def disable_ime():
    """把控制台窗口的输入法摘掉：中文输入法会把回车拿去选词，导致回车无反应。"""
    if os.name != "nt":
        return False
    try:
        import ctypes
        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if not hwnd:
            return False
        ctypes.windll.imm32.ImmAssociateContext(hwnd, 0)
        return True
    except Exception:                                  # noqa: BLE001
        return False


def safe_input(prompt):
    """回车/EOF 都当成正常结束，避免管道或 Ctrl+Z 时抛异常。"""
    try:
        return _read_line_ctrl(prompt)
    except EOFError:
        return ""


def _read_password_keys(prompt):
    """密码输入：回车外的 Tab / Esc 也能结束（输入法抢走回车时的兜底）。"""
    if os.name != "nt" or not sys.stdin.isatty():
        return safe_input(prompt)
    import msvcrt
    disable_ime()
    sys.stdout.write(prompt)
    sys.stdout.flush()
    buf = []
    while True:
        ch = msvcrt.getwch()
        if ch in ("\r", "\n", "\t"):
            sys.stdout.write("\n")
            sys.stdout.flush()
            return "".join(buf)
        if ch == "\x1b":
            sys.stdout.write("\n")
            sys.stdout.flush()
            return "".join(buf)
        if ch == "\x03":
            raise KeyboardInterrupt
        if ch in ("\x00", "\xe0"):
            msvcrt.getwch()
            continue
        if ch == "\b":
            if buf:
                buf.pop()
                sys.stdout.write("\b \b")
                sys.stdout.flush()
            continue
        buf.append(ch)
        sys.stdout.write(ch)
        sys.stdout.flush()


def read_password():
    if MASK_PASSWORD:
        try:
            return getpass.getpass("密码（输入不显示，数字键失灵时请去掉 --mask）: ")
        except EOFError:
            return ""
    return _read_password_keys("密码（输入时会显示；回车没反应就按 Tab）: ")


def load_account_file():
    """account.txt：第一行手机号，第二行密码。用来绕开输入法问题。"""
    try:
        with open(ACCOUNT_FILE, "r", encoding="utf-8-sig") as fh:
            lines = [x.strip() for x in fh.read().splitlines() if x.strip()]
        if len(lines) >= 2 and not lines[0].startswith("#"):
            return lines[0], lines[1]
    except OSError:
        pass
    return None, None


def save_account_file(phone, password):
    try:
        with open(ACCOUNT_FILE, "w", encoding="utf-8") as fh:
            fh.write("%s\n%s\n" % (phone, password))
        return True
    except OSError:
        return False


def env_account():
    return (os.environ.get("CAMPUS_PHONE", "").strip(),
            os.environ.get("CAMPUS_PASS", "").strip())


# ---------------------------------------------------------------- 会话缓存

def load_session():
    try:
        with open(SESSION_FILE, "r", encoding="utf-8-sig") as fh:
            data = json.load(fh)
        if data.get("token"):
            return data
    except (OSError, ValueError):
        pass
    return {}


def save_session(uid, token, unid, phone=""):
    try:
        with open(SESSION_FILE, "w", encoding="utf-8") as fh:
            json.dump({"uid": uid, "token": token, "unid": unid, "phone": phone,
                       "saved_at": int(time.time())}, fh, ensure_ascii=False, indent=2)
        return True
    except OSError:
        return False


def clear_session():
    try:
        os.remove(SESSION_FILE)
        return True
    except OSError:
        return False


# ---------------------------------------------------------------- 日志

NET_HINTS = ("urlopen", "SSL", "timed out", "Connection", "handshake",
             "Name or service", "IncompleteRead", "UNEXPECTED_EOF", "RemoteDisconnected")


def human_hint(message):
    """把底层报错翻译成用户能照做的一句话。"""
    text = str(message)
    if any(k in text for k in NET_HINTS):
        return "看起来是网络抖动，等几秒再跑一次即可。"
    if "10121" in text or "其他设备登录" in text:
        return "这个号正被手机端占用，在 App 里退出登录后再试。"
    if "10175" in text:
        return "账号或密码不对（每次失败都会消耗试错次数，别连试）。"
    if "-10000" in text or "账号保护" in text:
        return "账号保护中，等满一小时再登录。"
    return ""


def log_error(text):
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        path = os.path.join(LOG_DIR, "error-%s.log" % datetime.now().strftime("%Y%m%d-%H%M%S"))
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        return path
    except OSError:
        return ""


# ---------------------------------------------------------------- 随机参数

def random_run_params(gender=None, pace_min=None, rule=None,
                      distance=None, time_sec=None, step_freq=None):
    """距离 / 配速 / 步频彼此关联，避免出现自相矛盾的组合。

    给了性别或配速首位时就交给 plan.build_plan：它按组别最低距离与
    配速首位（8 -> 8'00"~8'59"）生成，并把各项关系验一遍。
    """
    if gender or pace_min:
        from running.plan import build_plan
        plan = build_plan(gender or "male",
                          pace_min if pace_min else random.randint(6, 9),
                          rule,
                          distance_m=distance,
                          time_sec=time_sec,
                          step_freq=step_freq)
        return {
            "distance": plan.distance_m,
            "time_sec": plan.time_sec,
            "step_freq": plan.step_freq,
            "pace_sec": plan.pace_sec,
            "pace_text": "%d'%02d\"" % (plan.pace_sec // 60, plan.pace_sec % 60),
            "stride": plan.stride_m,
            "plan": plan,
        }
    distance = random.randint(2410, 2660)
    pace_sec = random.randint(340, 560)                 # 5'40" ~ 9'20" /km
    total_sec = int(round(distance * pace_sec / 1000.0))
    step_freq = int(round(180 - (pace_sec - 340) * (28.0 / 220.0) + random.randint(-3, 3)))
    stride = distance / max(1.0, step_freq * total_sec / 60.0)
    return {
        "distance": distance,
        "time_sec": total_sec,
        "step_freq": step_freq,
        "pace_sec": pace_sec,
        "pace_text": "%d'%02d\"" % (pace_sec // 60, pace_sec % 60),
        "stride": stride,
    }


def fmt_pace(sec):
    return "%d'%02d\"" % (sec // 60, sec % 60)


# ---------------------------------------------------------------- 客户端

def build_client(uid=None, token=None, unid=None):
    return SportClient792(uid=uid, token=token, unid=unid)


def result_user(res):
    """LoginResult 用 .user 携带档案（name/unid/campus_name 都在里面）。"""
    return getattr(res, "user", None) if res is not None else None


def user_label(res):
    user = result_user(res)
    if user is None:
        return "-"
    return getattr(user, "name", None) or getattr(user, "campus_name", None) or "-"


def do_login(phone, password, quiet=False):
    client = build_client()
    res = client.login(phone, password, progress_callback=(None if quiet else print))
    if not res.success:
        return None, res
    save_session(client.uid, client.token, client.unid, phone)
    acct.upsert(phone, client.token, client.uid, client.unid, user_label(res))
    if not quiet:
        user = result_user(res)
        print("登录成功: %s  uid=%s  unid=%s 学校=%s" % (
            user_label(res), client.uid, client.unid,
            getattr(user, "campus_name", None) or "-" if user else "-"))
        print("会话已缓存，下次不用再登录（.session.json）")
    return client, res


def ensure_client(args, interactive=False):
    """优先用缓存的 token，其次用命令行账号，最后交互式询问。"""
    sess = load_session()
    arg_token = getattr(args, "token", None)
    if arg_token:
        return build_client(getattr(args, "uid", None), arg_token,
                            getattr(args, "unid", None)), "参数"

    if sess.get("token"):
        client = build_client(sess.get("uid"), sess.get("token"), sess.get("unid"))
        alive = False
        try:
            st = client.sync_server_time()
            alive = st is not None and getattr(st, "error_code", 0) != -1
        except Exception:                             # noqa: BLE001
            alive = False
        if alive:
            if interactive:
                print("已用缓存会话登录（%s）" % (sess.get("phone") or sess.get("uid")))
            return client, "缓存"
        # token 失效，清掉再重来
        clear_session()

    phone = getattr(args, "username", None)
    password = getattr(args, "password", None)

    # 令牌库：这个号登录过就直接用它的 token，既不过滑块也不用输密码
    saved = acct.get(phone) if phone else acct.active()
    if saved and saved.get("token") and (phone or not password):
        client = build_client(saved.get("uid"), saved.get("token"), saved.get("unid"))
        try:
            st = client.sync_server_time()
            alive = st is not None and getattr(st, "error_code", 0) != -1
        except Exception:                             # noqa: BLE001
            alive = False
        if alive:
            save_session(client.uid, client.token, client.unid, saved.get("phone") or "")
            if interactive:
                print("已用令牌库里的 %s 直接登录（不过滑块）"
                      % (saved.get("name") or masked_phone(str(saved.get("phone")))))
            return client, "令牌"
        acct.upsert(str(saved.get("phone") or phone or ""), None)

    if not phone or not password:
        env_phone, env_pass = env_account()
        if env_phone and env_pass:
            phone, password = env_phone, env_pass
        else:
            file_phone, file_pass = load_account_file()
            if file_phone and file_pass:
                phone, password = file_phone, file_pass
                if interactive:
                    print("使用 account.txt 里的账号: %s" % masked_phone(phone))
            elif not interactive:
                return None, "需要账号"
            else:
                phone = safe_input("手机号: ").strip()
                if not phone:
                    return None, "需要账号"
                password = read_password()

    client, res = do_login(phone, password, quiet=not interactive)
    if client is None:
        msg = res.message or ("错误码 %s" % res.error_code)
        hint = human_hint(msg)
        return None, "%s%s" % (msg, ("（%s）" % hint) if hint else "")
    return client, "登录"


# ---------------------------------------------------------------- 今日计分跑

def records_today(client, mode=None):
    """返回 (今日里程合计, 条数)；mode=None 表示不限模式。查询失败返回 (None, None)。"""
    res = client.get_history_records(page_num=1, page_size=30)
    if not isinstance(res, dict) or res.get("error") != 10000:
        return None, None
    try:
        records = parse_history_records(res.get("data"))
    except (TypeError, ValueError):
        return None, None
    today = datetime.now(BEIJING).date()
    total, count = 0.0, 0
    for r in records:
        ms = int(r.get("startTime", 0) or 0)
        if not ms:
            continue
        if datetime.fromtimestamp(ms / 1000.0, BEIJING).date() != today:
            continue
        if mode is not None and int(r.get("sportType", 1) or 1) != mode:
            continue
        total += float(r.get("totalDis", 0) or 0)
        count += 1
    return total, count


def free_run_plan(client):
    """自由跑前先摸清今天的额度和学校限制。"""
    rule = client.get_run_policy(run_mode=6)
    used, count = records_today(client, 6)
    if used is None:
        print("今日自由跑: 记录查询失败，按不限次数处理")
        return None, 0, 0
    cap = int(getattr(rule, "day_goal", 0) or 0) if rule else 0
    low = int(getattr(rule, "min_distance", 0) or 0) if rule else 0
    text = "今日自由跑: 已跑 %d 条 / 共 %.0fm" % (count, used)
    if cap:
        text += "，单日上限 %dm，还剩 %.0fm" % (cap, max(0, cap - used))
    if low:
        text += "，单次至少 %dm" % low
    print(text)
    remain = max(0, cap - used) if cap else None
    return remain, low, cap


def scored_runs_today(client):
    """返回今天（北京时间）已提交的计分跑记录。"""
    res = client.get_history_records(page_num=1, page_size=20)
    if not isinstance(res, dict) or res.get("error") != 10000:
        return None
    try:
        records = parse_history_records(res.get("data"))
    except (TypeError, ValueError):
        return None
    today = datetime.now(BEIJING).date()
    hits = []
    for r in records:
        if int(r.get("sportType", 1) or 1) != 1:
            continue
        ms = int(r.get("startTime", 0) or 0)
        if not ms:
            continue
        d = datetime.fromtimestamp(ms / 1000.0, BEIJING).date()
        if d == today:
            hits.append(r)
    return hits


def describe(record):
    return "记录号=%s 里程=%.0fm 耗时=%ss 状态=%s" % (
        record.get("rrid"), float(record.get("totalDis", 0) or 0),
        record.get("totalTime"), history_record_status(record))


# ---------------------------------------------------------------- 动作

def show_rules(client, mode=1):
    rule = client.get_run_policy(run_mode=mode)
    fences = client.get_geo_fences()
    mode_name = "计分跑" if mode == 1 else "自由跑"
    policy = getattr(client, "policy", None)
    code = getattr(policy, "last_policy_code", None)
    message = getattr(policy, "last_policy_message", None) or ""
    if not rule:
        if code in (11016, 11017, 11018):
            print("跑步规则: 学校现在不允许跑（%s）" % (message or ("错误码 %s" % code)))
            print("          这是学校设的跑步时段限制，不是网络问题，也不是账号问题")
            print("          等时段开放再来跑，今天这条计分跑不会白占")
        elif code not in (None, -1):
            print("跑步规则: 服务端拒绝了（%s）" % (message or ("错误码 %s" % code)))
            print("          提示语是服务端原话，按它说的处理即可")
        elif code == -1:
            print("跑步规则: 没拿到（服务端返回 error=-1 无响应）")
            print("          已自动重试 3 次仍未成功，多半是网络抖动，过几十秒再点一次")
            print("          这跟账号是否绑定学校无关，不用去改设置")
        else:
            print("跑步规则: 服务端没返回规则（%s），账号可能还没绑定学校" % mode_name)
            print("          去 App 里完成学校/班级认证后再试")
        return None
    if getattr(policy, "last_policy_cached", False):
        print("注意: 服务端这次没响应，下面用的是上次成功查询缓存下来的规则")
    print("学校规则: 模式=%s 单次最低=%sm 单日上限=%sm" % (
        mode_name, rule.min_distance, rule.day_goal or "不限"))
    def _f(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return None
    _a, _b = _f(rule.speed_bottom), _f(rule.speed_top)
    if _a and _b:
        pace_txt = "%s~%s" % (min(_a, _b), max(_a, _b))
    else:
        pace_txt = "%s~%s" % (rule.speed_bottom, rule.speed_top)
    print("          配速=%s 分/km  步频=%s~%s 步/分  围栏=%d 个" % (
        pace_txt, rule.step_bottom, rule.step_top, len(fences)))
    return rule


def show_history(client, limit=5):
    res = client.get_history_records(page_num=1, page_size=limit)
    if not isinstance(res, dict) or res.get("error") != 10000:
        msg = res.get("message") if isinstance(res, dict) else "网络异常"
        print("历史记录: 查询失败（%s）" % msg)
        return
    records = parse_history_records(res.get("data"))
    print("最近 %d 条记录:" % len(records))
    for r in records:
        kind = "计分跑" if int(r.get("sportType", 1) or 1) == 1 else "自由跑"
        ms = int(r.get("startTime", 0) or 0)
        when = datetime.fromtimestamp(ms / 1000.0, BEIJING).strftime("%m-%d %H:%M") if ms else "-"
        print("  %s  %-4s %s" % (when, kind, describe(r)))


def write_run_log(lines):
    """每次提交都落一份日志，事后能照着对账。"""
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        path = os.path.join(LOG_DIR, "run-%s.log" % datetime.now().strftime("%Y%m%d-%H%M%S"))
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(str(x) for x in lines) + "\n")
        return path
    except OSError:
        return ""


def do_run(client, mode=1, distance=None, time_sec=None, step_freq=None,
           force=False, confirm=False, gender=None, pace_min=None,
           plan_only=False):
    mode_name = "计分跑" if mode == 1 else "自由跑"

    if mode == 1 and not force:
        hits = scored_runs_today(client)
        if hits:
            print("提醒: 今天已经提交过 %d 条计分跑记录，计分跑每天只有一次机会。" % len(hits))
            for r in hits:
                print("     %s" % describe(r))
            if not confirm:
                print("     仍然要继续就加 --force（可能被服务端判为今日已完成）")
                return
            ans = input("     仍然要再跑一次吗？(y/N): ").strip().lower()
            if ans not in ("y", "yes"):
                print("     已取消。")
                return
        else:
            print("今日计分跑: 还没跑过，这次机会可用。")

    remain, min_dist, cap = (None, 0, 0)
    if mode == 6:
        remain, min_dist, cap = free_run_plan(client)

    rule = None
    try:
        rule = client.get_run_policy(run_mode=mode)
    except Exception:                                  # noqa: BLE001
        rule = None

    _policy = getattr(client, "policy", None)
    _code = getattr(_policy, "last_policy_code", None)
    _msg = getattr(_policy, "last_policy_message", None) or ""
    if _code in (11016, 11017, 11018):
        print(ui.err("学校现在不允许跑（%s）" % (_msg or ("错误码 %s" % _code))))
        print(ui.info("这是跑步时段限制，不是网络问题；换个时段再来，今天这次机会没被用掉"))
        return None
    if _code not in (None, -1, 10000) and not rule:
        print(ui.err("服务端拒绝了这次请求（%s）" % (_msg or ("错误码 %s" % _code))))
        return None

    params = random_run_params(gender, pace_min, rule,
                               distance=distance, time_sec=time_sec,
                               step_freq=step_freq)
    d = distance or params["distance"]
    if mode == 6 and not distance and remain is not None and remain < d:
        # 额度不够就别硬跑，否则超出部分不计入成绩
        d = max(min_dist or 100, int(remain * 0.95))
        print("额度调整: 今天剩 %.0fm，本次按 %dm 跑（上限 %dm）" % (remain, d, cap))
        if d < (min_dist or 0):
            print("提示: 剩余额度低于学校单次最低 %dm，今天不适合再跑自由跑。" % min_dist)
            return None
        # 距离被改了，方案要按新距离重算，否则校验对不上实际提交
        params = random_run_params(gender, pace_min, rule,
                                   distance=d, time_sec=time_sec,
                                   step_freq=step_freq)
    plan = params.get("plan")
    if plan is not None:
        print(plan.report())
        print()
        if not plan.ok:
            print("方案没有通过校验，已停止（改 -g 性别或 --pace-min 首位再试）。")
            return None
        if plan_only:
            print("只出方案，不提交（去掉 --plan 才会真的跑）。")
            return None
    t = time_sec or int(round(d * params["pace_sec"] / 1000.0))
    sf = step_freq or params["step_freq"]
    shift = random.uniform(0.0, 0.022)

    os.environ["RUN_STEP_FREQ"] = str(sf)
    os.environ["RUN_ROUTE_SHIFT"] = "%.3f" % shift
    if os.path.isfile(ROUTE_FILE) and not os.environ.get("RUN_ROUTE_FILE"):
        os.environ["RUN_ROUTE_FILE"] = ROUTE_FILE

    pace = int(t * 1000.0 / max(1, d))
    stride = d / max(1.0, sf * t / 60.0)
    summary = "本次参数: 距离=%sm 耗时=%ss 配速=%s 步频=%s 步幅≈%.2fm 起点偏移≈%.0fm" % (
        d, t, fmt_pace(pace), sf, stride, shift * 2749)
    print(summary)

    if confirm:
        ans = input("回车开始，输入 n 取消: ").strip().lower()
        if ans in ("n", "no"):
            print("已取消。")
            return

    lines = ["时间: %s" % datetime.now(BEIJING).strftime("%Y-%m-%d %H:%M:%S"), summary]

    def emit(msg):
        print(msg)
        lines.append(str(msg))

    res = client.execute_run(target_distance_m=d, target_time_sec=t,
                             sport_type=mode, progress_callback=emit)
    if res.success:
        result = "提交成功: %s  记录号=%s 里程=%.0fm 耗时=%ss 判定=%s" % (
            mode_name, res.rrid, res.total_distance, res.total_time,
            "达标" if res.is_valid else "未达标")
        print(result)
        lines.append(result)
        if mode == 1 and not res.is_valid:
            msg = "提示: 未达标会占掉今天的计分跑机会，但不算成绩。"
            print(msg)
            lines.append(msg)
    else:
        result = "提交失败: %s  code=%s 原因=%s" % (mode_name, res.error_code, res.message)
        print(result)
        lines.append(result)
        hint = human_hint(res.message)
        if hint:
            print("建议: %s" % hint)
            lines.append("建议: %s" % hint)

    path = write_run_log(lines)
    if path:
        print("本次记录: %s" % path)
    return res


def show_checkpoints(client):
    """只读：把服务端下发的点位打出来，不产生任何记录。"""
    fences = [f for f in client.get_geo_fences() if f.polygon_points]
    if not fences:
        print("官方点位: 没有可用的围栏锚点（账号可能未绑定学校）")
        return
    fence = fences[max(0, min(len(fences) - 1, 1))] if len(fences) > 1 else fences[0]
    try:
        pts = client.policy.get_checkpoints_for_run(fence)
    except Exception as exc:                          # noqa: BLE001
        print("官方点位: 查询失败（%s）" % exc)
        return
    if not pts:
        err = getattr(client.policy, "last_checkpoint_error", "") or "服务端没有返回点位"
        print("官方点位: %s" % err)
        return
    print("官方点位: 共 %d 个（围栏 %s）" % (len(pts), getattr(fence, "fence_name", "-")))
    for i, p in enumerate(pts, 1):
        if isinstance(p, dict):
            name = p.get("point_name") or p.get("name") or ""
            lat = p.get("glat", p.get("lat"))
            lng = p.get("glon", p.get("lng"))
            fixed = p.get("is_fixed", p.get("isFixed"))
        else:
            name = getattr(p, "point_name", "") or ""
            lat = getattr(p, "glat", None) or getattr(p, "lat", None)
            lng = getattr(p, "glon", None) or getattr(p, "lng", None)
            fixed = getattr(p, "is_fixed", None)
        mark = "（必经）" if fixed in (1, True, "1") else ""
        print("  %d. %-10s %s%.6f,%.6f" % (i, name or "点位", mark, lat, lng))
    print("提示: 这是只读查询，没有提交任何成绩。")


# ---------------------------------------------------------------- 交互菜单

def masked_phone(phone):
    text = str(phone or "")
    if len(text) == 11:
        return text[:3] + "****" + text[-4:]
    return text or "-"


def menu_text():
    sess = load_session()
    total = len(acct.items())
    if sess.get("token"):
        phone = sess.get("phone") or ""
        saved = acct.get(phone) if phone else None
        who = (saved.get("name") or masked_phone(phone) or str(sess.get("uid")))
        state = ui.green("已登录")
    else:
        saved = acct.active()
        who = ((saved.get("name") or masked_phone(str(saved.get("phone")))) if saved else "未登录")
        state = ui.yellow("未登录")

    out = [""]
    hdr = ("账号 %s · %s" % (who, state)) if sess.get("token") else ui.yellow("未登录")
    out.append(ui.header("校园跑 7.3.92", hdr))
    with_token = len([it for it in acct.items() if it.get("token")])
    if sess.get("token"):
        out.append(ui.kv("令牌", "当前会话有效，跑之前不用重新登录", 8))
    elif with_token:
        out.append(ui.kv("令牌", "库里 %d 个账号有令牌，选 6 一键切换（免滑块）" % with_token, 8))
    else:
        out.append(ui.kv("令牌", "未保存，下次登录要走一次滑块", 8))
    out.append(ui.kv("账号库", "共 %d 个账号" % total if total else "空", 8))
    out.append(ui.rule("─", "菜单"))
    out.append(ui.item("1", "查看学校规则", "规则 / 围栏 / 配速区间"))
    out.append(ui.item("2", "跑一次计分跑", "参数随机，跑完回查判定"))
    out.append(ui.item("3", "跑一次自由跑", "不占每天一次的计分名额"))
    out.append(ui.item("4", "查看最近记录", "最近 5 条的判定与配速"))
    out.append(ui.item("5", "查看官方点位", "只读，不提交"))
    out.append(ui.item("6", "切换账号", "已存 %d 个，一键切" % total if total else "还没有存过账号"))
    out.append(ui.item("7", "登录新账号", "手机号 + 密码，成功后记住"))
    out.append(ui.item("8", "退出当前账号", "清掉本机会话，账号仍保留"))
    out.append(ui.item("0", "退出程序"))
    out.append(ui.footer())
    return "\n".join(out)


def ask_pace_min(mode=1):
    """菜单里手动填配速首位。回车=随机，支持 1 位数字（10 需按 1 再按 0）。"""
    name = "计分跑" if mode == 1 else "自由跑"
    print(ui.rule("─", "%s 参数" % name))
    print(ui.info("配速首位就是分钟的个位数：按 8 会随机出 8 分开头的配速"))
    first = read_key(ui.ask("配速首位（2~9，回车=随机）: ")).strip()
    if not first or first == "0":
        print(ui.info("配速随机"))
        return None
    if not first.isdigit():
        print(ui.warn("不是数字，本次配速随机"))
        return None
    if first == "1":
        second = read_key("").strip()
        if second == "0":
            print(ui.info("配速档: 10 分钟档"))
            return 10
        print(ui.info("配速档: 1 分钟档（大概率会被学校规则拦下）"))
        return 1
    print(ui.info("配速档: %s 分钟档" % first))
    return int(first)


def interactive():
    client = None
    while True:
        sess = load_session()
        print(menu_text())
        choice = read_key("请选择: ").strip()
        if not choice:
            # 直接回车，或输入已结束（管道/重定向）时干净退出，不空转
            print("再见。")
            return
        if choice == "0":
            print("再见。")
            return
        if choice == "8":
            clear_session()
            client = None
            print(ui.ok("已退出当前账号，本机会话已清除（账号还留在库里）"))
            print(ui.info("下次选 6 切换回来，直接免滑块登录"))
            print()
            continue

        if choice == "6":
            saved_list = acct.items()
            if not saved_list:
                print(ui.warn("账号库里还没有账号，先选 7 登录一个"))
                print()
                continue
            print(ui.rule("─", "账号库"))
            for idx, it in enumerate(saved_list, 1):
                mark = ui.green("●") if (sess.get("token") and it.get("phone") == sess.get("phone")) else ui.gray("○")
                print("   %s %d  %s" % (mark, idx, acct.describe(it)))
            print()
            pick = safe_input(ui.ask("输入序号切换（回车取消）: ")).strip()
            if not pick.isdigit() or not (1 <= int(pick) <= len(saved_list)):
                print()
                continue
            it = saved_list[int(pick) - 1]
            phone = str(it.get("phone") or "")
            new_client, res = None, None
            tok = it.get("token")
            if tok:
                probe = build_client(it.get("uid"), tok, it.get("unid"))
                try:
                    alive = probe.sync_server_time() is not None
                except Exception:                     # noqa: BLE001
                    alive = False
                if alive:
                    save_session(probe.uid, probe.token, probe.unid, phone)
                    acct.set_active(phone)
                    new_client = probe
                    print(ui.ok("已切换到 %s（令牌直连，没过滑块）" % (it.get("name")
                                                                 or masked_phone(phone))))
                    print()
                    client = new_client
                    continue
                print(ui.warn("令牌过期了，输一次密码就行（下次又会免滑块）"))
            else:
                print(ui.warn("这个账号只存了手机号，需要输一次密码"))
            password = it.get("password") or read_password()
            new_client, res = do_login(phone, password, quiet=True)
            if new_client is None:
                print(ui.err("登录失败: %s" % (res.message or ("错误码 %s" % res.error_code))))
                hint = human_hint(res.message or "")
                if hint:
                    print(ui.info("建议: %s" % hint))
                print()
                continue
            client = new_client
            acct.set_active(phone)
            print(ui.ok("已切换到 %s" % (user_label(res) if result_user(res)
                                         else masked_phone(phone))))
            print()
            continue

        if choice == "7":
            print(ui.rule("─", "登录新账号"))
            phone = safe_input(ui.ask("手机号（回车取消）: ")).strip()
            if not phone:
                print()
                continue
            password = read_password()
            new_client, res = do_login(phone, password, quiet=True)
            if new_client is None:
                print(ui.err("登录失败: %s" % (res.message or ("错误码 %s" % res.error_code))))
                hint = human_hint(res.message or "")
                if hint:
                    print(ui.info("建议: %s" % hint))
                print()
                continue
            client = new_client
            print(ui.ok("已登录: %s" % (user_label(res) if result_user(res)
                                        else masked_phone(phone))))
            print(ui.info("令牌已存进账号库，下次选 6 直接切换，不用再输密码"))
            print()
            continue
        if choice not in ("1", "2", "3", "4", "5"):
            continue

        if client is None:
            client, info = ensure_client(argparse.Namespace(), interactive=True)
            if client is None:
                print("登录失败: %s\n" % ("还没有登录，先输入账号" if info == "需要账号" else info))
                continue

        try:
            if choice == "1":
                show_rules(client)
            elif choice == "2":
                res = do_run(client, mode=1, pace_min=ask_pace_min(1), confirm=True)
                if res is not None and res.success:
                    ans = input("要现在退出登录吗？(y/N): ").strip().lower()
                    if ans in ("y", "yes"):
                        clear_session()
                        client = None
                        print("已退出登录，本地会话已清除。")
            elif choice == "3":
                res = do_run(client, mode=6, pace_min=ask_pace_min(6), confirm=True)
                if res is not None and res.success:
                    ans = input("要现在退出登录吗？(y/N): ").strip().lower()
                    if ans in ("y", "yes"):
                        clear_session()
                        client = None
                        print("已退出登录，本地会话已清除。")
            elif choice == "4":
                show_history(client)
            elif choice == "5":
                show_checkpoints(client)
        except Exception as exc:                      # noqa: BLE001
            path = log_error(traceback.format_exc())
            print("操作失败: %s" % exc)
            hint = human_hint(exc)
            if hint:
                print("建议: %s" % hint)
            if path:
                print("详细日志: %s" % path)
        print()


# ---------------------------------------------------------------- 命令行

class ChineseParser(argparse.ArgumentParser):
    """把 argparse 自带的英文（usage / options / error 前缀）换成中文。"""

    def format_usage(self):
        text = super().format_usage()
        return text.replace("usage: ", "用法: ", 1)

    def format_help(self):
        text = super().format_help()
        for old, new in (("usage: ", "用法: "),
                         ("options:", "参数:"),
                         ("positional arguments:", "位置参数:")):
            text = text.replace(old, new)
        return text

    @staticmethod
    def _translate(message):
        m = re.match(r"argument (\S+): invalid choice: '?(.+?)'? \(choose from (.+)\)", message)
        if m:
            return "参数 %s 的取值 %s 无效（可选 %s）" % (m.group(1), m.group(2), m.group(3))
        if message.startswith("unrecognized arguments:"):
            return "无法识别的参数:%s" % message.split(":", 1)[1]
        if message.startswith("the following arguments are required:"):
            return "缺少必需参数:%s" % message.split(":", 1)[1]
        if "expected one argument" in message:
            name = message.split(":", 1)[0].replace("argument ", "")
            return "参数 %s 后面需要跟一个值" % name
        if "invalid int value" in message:
            return message.replace("invalid int value", "不是合法整数").replace("for", "（参数")
        return message

    def error(self, message):
        self.print_usage(sys.stderr)
        sys.stderr.write("参数错误: %s\n" % self._translate(message))
        raise SystemExit(2)


def build_parser():
    p = ChineseParser(description="运动世界校园 7.3.92 纯协议套件",
                      add_help=False,
                      formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("-h", "--help", action="help", help="显示本帮助并退出")
    p.add_argument("-u", "--username", metavar="手机号", help="登录账号")
    p.add_argument("-p", "--password", metavar="密码", help="登录密码")
    p.add_argument("-t", "--token", metavar="令牌", help="已有登录令牌")
    p.add_argument("--uid", metavar="用户编号", help="已有用户编号")
    p.add_argument("--unid", metavar="学校编号", help="已有学校编号")
    p.add_argument("--rules", action="store_true", help="查询跑步规则与电子围栏")
    p.add_argument("--checkpoints", action="store_true", help="只查官方计分跑点位，不提交成绩")
    p.add_argument("--profile", action="store_true", help="查询学生个人档案")
    p.add_argument("--history", action="store_true", help="查询最近记录")
    p.add_argument("--run", action="store_true", help="提交一次跑步")
    p.add_argument("--mode", type=int, default=1, choices=[1, 6], metavar="1或6",
                   help="1 计分跑（默认） / 6 自由跑")
    p.add_argument("--distance", type=int, metavar="米",
                   help="目标距离，不给则随机 2410~2660")
    p.add_argument("--time-sec", type=int, metavar="秒",
                   help="耗时，不给则按随机配速换算")
    p.add_argument("-g", "--gender", metavar="男或女",
                   help="按性别分组：男 最低 2400m，女 最低 2000m（与学校规则取严）")
    p.add_argument("--pace-min", type=int, metavar="首位分钟",
                   help="配速只给首位分钟，如 8 表示 8'00\"~8'59\" 之间随机")
    p.add_argument("--plan", action="store_true",
                   help="只生成方案并校验各项关系，不提交")
    p.add_argument("--step-freq", type=int, metavar="步/分",
                   help="步频，不给则按配速推算")
    p.add_argument("--force", action="store_true", help="今天已跑过计分跑也照样提交")
    p.add_argument("--mask", action="store_true",
                   help="密码输入时隐藏（默认明文显示，避免输入法吞数字）")
    p.add_argument("--logout", action="store_true", help="清除本地缓存的会话")
    p.add_argument("--plain", action="store_true",
                   help="纯文本界面，不画框线也不上色（终端显示异常时用）")
    return p


def main():
    ui.init(plain=("--plain" in sys.argv) or bool(os.environ.get("CAMPUSRUN_PLAIN")))
    global MASK_PASSWORD
    fix_console()
    disable_ime()
    args = build_parser().parse_args()
    MASK_PASSWORD = bool(getattr(args, "mask", False))

    if args.logout:
        print("已清除本地会话。" if clear_session() else "本地没有缓存的会话。")
        return 0

    if args.plan and not args.run:
        # 只出方案时可以离线：没登录就用默认的配速/步频界限
        has_account = bool(getattr(args, "username", None) or getattr(args, "password", None)
                           or load_session() or env_account()[0] or load_account_file()[0])
        if not has_account:
            from running.plan import build_plan
            plan = build_plan(args.gender or "male",
                              args.pace_min if args.pace_min else 8,
                              None,
                              distance_m=args.distance,
                              time_sec=args.time_sec,
                              step_freq=args.step_freq)
            print(plan.report())
            return 0

    interactive_mode = not any([
        args.run, args.rules, args.history, args.profile, args.checkpoints,
        args.plan
    ])
    if interactive_mode:
        interactive()
        return 0

    client, how = ensure_client(args)
    if client is None:
        if how == "需要账号":
            print("还没有登录。加 -u 手机号 -p 密码 登录一次（之后会自动缓存），"
                  "或者不带参数运行进入菜单。")
        else:
            print("登录失败: %s" % how)
        return 2
    if how == "登录":
        print("登录成功，会话已缓存。")
    elif how == "缓存":
        print("使用缓存的会话（%s）。" % (load_session().get("phone") or client.uid))

    if args.rules:
        show_rules(client, args.mode)
    if args.profile:
        prof = client.get_user_profile()
        print("个人档案: %s" % ("%s %s %s" % (prof.name, prof.campus_name, prof.grade_class)
                               if prof else "查询为空"))
    if args.checkpoints:
        fences = [f for f in client.get_geo_fences() if f.polygon_points]
        if not fences:
            print("官方点位: 未取得围栏锚点")
        else:
            pts = client.policy.get_checkpoints_for_run(fences[0])
            print("官方点位: %s" % ("点数=%d" % len(pts) if pts
                                   else "失败（%s）" % client.policy.last_checkpoint_error))
    if args.history:
        show_history(client)
    if args.run or args.plan:
        do_run(client, mode=args.mode, distance=args.distance,
               time_sec=args.time_sec, step_freq=args.step_freq, force=args.force,
               gender=args.gender, pace_min=args.pace_min,
               plan_only=bool(args.plan and not args.run))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except EOFError:
        print("已取消。")
        sys.exit(0)
    except KeyboardInterrupt:
        print("\n已取消。")
        sys.exit(130)
    except Exception as exc:                          # noqa: BLE001
        path = log_error(traceback.format_exc())
        print("\n程序出错: %s" % exc)
        hint = human_hint(exc)
        if hint:
            print("建议: %s" % hint)
        if path:
            print("详细日志: %s" % path)
        sys.exit(1)
