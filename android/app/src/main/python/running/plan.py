# -*- coding: utf-8 -*-
"""按性别分组的跑步方案与规则校验。

- 男性最低 2400 m，女性最低 2000 m（可与学校规则取严）
- 配速只给“首位分钟数”，例如 8 表示 8'00"~8'59" 之间随机
- 生成方案后逐项校验距离、配速、步频、步数、步幅是否互相自洽
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

# 组别最低距离（米）
GENDER_MIN_DISTANCE: Dict[str, int] = {
    "male": 2400,
    "female": 2000,
}
GENDER_LABEL: Dict[str, str] = {
    "male": "男性",
    "female": "女性",
}
GENDER_ALIAS: Dict[str, str] = {
    "m": "male", "男": "male", "male": "male", "man": "male",
    "f": "female", "女": "female", "female": "female", "woman": "female",
}

# 学校规则拿不到时的兜底（南工程实测：2'30"~9'30"、步频 40~300）
DEFAULT_PACE_FAST = 150      # 秒/公里，即 2'30"
DEFAULT_PACE_SLOW = 570      # 秒/公里，即 9'30"
DEFAULT_STEP_MIN = 40
DEFAULT_STEP_MAX = 300

# 步幅的人因区间（米）：5'00" 快跑步幅可到 1.2 m，慢走式跑步幅约 0.6 m
STRIDE_MIN = 0.50
STRIDE_MAX = 1.25
# 步频的合理区间（步/分）
CADENCE_MIN = 140
CADENCE_MAX = 190


def normalize_gender(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    return GENDER_ALIAS.get(str(value).strip().lower())


def _num(value, default=None):
    """学校规则里 speed_top 之类可能是 "-"、"不限" 或空，统一兜住。"""
    if value is None:
        return default
    text = str(value).strip()
    if not text or text.lower() in ("none", "null") or text in ("-", "不限", "无"):
        return default
    try:
        return float(text)
    except (TypeError, ValueError):
        return default


def pace_band(pace_min: int) -> Tuple[int, int]:
    """8 -> (480, 539) 秒/公里，即 8'00"~8'59"。"""
    lo = int(pace_min) * 60
    return lo, lo + 59


def random_pace_sec(pace_min: int, rng: random.Random,
                    hard: Tuple[int, int] = (DEFAULT_PACE_FAST, DEFAULT_PACE_SLOW)) -> int:
    """在 pace_min 这一分钟内随机一个配速，并夹到学校允许范围内。"""
    lo, hi = pace_band(pace_min)
    lo = max(lo, hard[0])
    hi = min(hi, hard[1])
    if lo > hi:                      # 该分钟整段都不合法
        lo, hi = pace_band(pace_min)
    return rng.randint(lo, hi)


def cadence_for(pace_sec: int, rng: random.Random) -> int:
    """配速越快步频越高：5'40" → 180，9'20" → 152。"""
    base = 180 - (pace_sec - 340) * (28.0 / 220.0)
    value = int(round(base + rng.randint(-3, 3)))
    return max(CADENCE_MIN, min(CADENCE_MAX, value))


@dataclass
class RunPlan:
    gender: str
    distance_m: int
    pace_sec: int
    time_sec: int
    step_freq: int
    steps: int
    stride_m: float
    min_distance_m: int
    pace_lo: int
    pace_hi: int
    hard_pace: Tuple[int, int]
    step_range: Tuple[int, int]
    checks: List[Tuple[str, bool, str]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(passed for _, passed, _ in self.checks)

    def failed(self) -> List[str]:
        return [name for name, passed, _ in self.checks if not passed]

    def report(self) -> str:
        lines = [
            "方案（%s）" % GENDER_LABEL.get(self.gender, self.gender),
            "  距离      %d m（组别最低 %d m）" % (self.distance_m, self.min_distance_m),
            "  配速      %s（目标区间 %s~%s）" % (
                fmt_pace(self.pace_sec), fmt_pace(self.pace_lo), fmt_pace(self.pace_hi)),
            "  耗时      %d s（%s）" % (self.time_sec, fmt_duration(self.time_sec)),
            "  步频      %d 步/分" % self.step_freq,
            "  步数      %d" % self.steps,
            "  步幅      %.2f m" % self.stride_m,
            "",
            "校验",
        ]
        for name, passed, detail in self.checks:
            lines.append("  [%s] %-10s %s" % ("通过" if passed else "不通过", name, detail))
        lines.append("")
        lines.append("结论: %s" % ("全部成立，可以按此方案跑" if self.ok
                                  else "有 %d 项不成立: %s" % (len(self.failed()), "、".join(self.failed()))))
        return "\n".join(lines)


def fmt_pace(sec: int) -> str:
    return "%d'%02d\"" % (sec // 60, sec % 60)


def fmt_duration(sec: int) -> str:
    return "%d 分 %d 秒" % (sec // 60, sec % 60)


def build_plan(gender: str,
               pace_min: int,
               rule: Optional[object] = None,
               rng: Optional[random.Random] = None,
               distance_m: Optional[int] = None,
               time_sec: Optional[int] = None,
               step_freq: Optional[int] = None) -> RunPlan:
    """按组别与配速首位生成方案，并算清各类关系。

    rule 可以是 None，也可以是带 min_distance / speed_top / speed_bottom /
    step_top / step_bottom 属性的对象（学校规则）。
    """
    rng = rng or random.Random()
    g = normalize_gender(gender) or "male"
    group_min = GENDER_MIN_DISTANCE[g]

    # 配速首位可能没传（None/空/0）——不指定就随机一个 6~9 分钟档，
    # 否则 pace_band(None) 会 int(None) 直接抛 TypeError。
    try:
        pace_min = int(pace_min)
    except (TypeError, ValueError):
        pace_min = 0
    if pace_min <= 0:
        pace_min = rng.randint(6, 9)

    school_min = int(_num(getattr(rule, "min_distance", None), 0) or 0)
    min_distance = max(group_min, school_min)

    # 学校配速界限：speed_bottom 是“最快”（分/公里），speed_top 是“最慢”
    _fast = _num(getattr(rule, "speed_bottom", None))
    _slow = _num(getattr(rule, "speed_top", None))
    fast = int(round(_fast * 60)) if _fast else DEFAULT_PACE_FAST
    slow = int(round(_slow * 60)) if _slow else DEFAULT_PACE_SLOW
    if fast > slow:
        fast, slow = slow, fast

    step_top = int(_num(getattr(rule, "step_top", None)) or DEFAULT_STEP_MAX)
    step_bottom = int(_num(getattr(rule, "step_bottom", None)) or DEFAULT_STEP_MIN)
    if step_bottom > step_top:
        step_bottom, step_top = step_top, step_bottom
    fast = max(1, fast)
    slow = max(fast + 1, slow)

    if distance_m is None:
        slack = max(10, int(min_distance * 0.06))     # 最多比门槛多 6%
        distance_m = min_distance + rng.randint(0, slack)
    distance_m = max(1, int(distance_m))

    if time_sec:
        # 外部指定耗时：配速由距离/时间反算，避免方案与实跑不一致
        time_sec = max(1, int(time_sec))
        pace_sec = int(round(time_sec * 1000.0 / distance_m))
    else:
        pace_sec = random_pace_sec(pace_min, rng, (fast, slow))
        time_sec = max(1, int(round(distance_m * pace_sec / 1000.0)))

    if step_freq:
        step_freq = max(1, int(step_freq))
    else:
        step_freq = cadence_for(pace_sec, rng)
    steps = max(1, int(round(step_freq * time_sec / 60.0)))
    stride = distance_m / float(steps)

    lo, hi = pace_band(pace_min)
    actual_pace = time_sec / (distance_m / 1000.0)     # 由距离/时间反算的配速

    checks: List[Tuple[str, bool, str]] = []

    checks.append((
        "组别距离",
        distance_m >= min_distance,
        "%d m ≥ %d m（%s最低 %d m，学校最低 %d m）"
        % (distance_m, min_distance, GENDER_LABEL[g], group_min, school_min),
    ))

    checks.append((
        "学校配速",
        fast <= pace_sec <= slow,
        "%s 落在 %s~%s" % (fmt_pace(pace_sec), fmt_pace(fast), fmt_pace(slow)),
    ))

    checks.append((
        "配速首位",
        lo <= pace_sec <= hi,
        "%s 落在 %s~%s（要求首位 %d）" % (fmt_pace(pace_sec), fmt_pace(lo), fmt_pace(hi), pace_min),
    ))

    checks.append((
        "时间反算",
        abs(actual_pace - pace_sec) <= 1.5,
        "距离/时间反算 %s，与设定 %s 相差 %.2f s" % (
            fmt_pace(int(round(actual_pace))), fmt_pace(pace_sec), abs(actual_pace - pace_sec)),
    ))

    checks.append((
        "步频",
        step_bottom <= step_freq <= step_top,
        "%d 步/分 落在 %d~%d" % (step_freq, step_bottom, step_top),
    ))

    checks.append((
        "步数自洽",
        abs(steps - step_freq * time_sec / 60.0) <= 1.0,
        "步数 %d = 步频 %d × 耗时 %d s ÷ 60" % (steps, step_freq, time_sec),
    ))

    # 步幅不能只看区间，还要和速度/步频自洽：步幅 = 速度 ÷ (步频/60)
    speed_mps = distance_m / float(time_sec)
    ideal_stride = speed_mps / (step_freq / 60.0)
    stride_ok = (STRIDE_MIN <= stride <= STRIDE_MAX
                 and abs(stride - ideal_stride) <= 0.03)
    checks.append((
        "步幅",
        stride_ok,
        "%.2f m（速度 %.2f m/s ÷ 步频 %d = %.2f m，人因区间 %.2f~%.2f m）"
        % (stride, speed_mps, step_freq, ideal_stride, STRIDE_MIN, STRIDE_MAX),
    ))

    return RunPlan(
        gender=g,
        distance_m=distance_m,
        pace_sec=pace_sec,
        time_sec=time_sec,
        step_freq=step_freq,
        steps=steps,
        stride_m=stride,
        min_distance_m=min_distance,
        pace_lo=lo,
        pace_hi=hi,
        hard_pace=(fast, slow),
        step_range=(step_bottom, step_top),
        checks=checks,
    )
