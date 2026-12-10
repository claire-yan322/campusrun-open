# -*- coding: utf-8 -*-
"""拉历史列表原始 JSON，逐条打印判定相关字段。"""
import json
import os
import sys

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "src", "7.3.92")
if BASE not in sys.path:
    sys.path.insert(0, BASE)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from sport_client import SportClient792  # noqa: E402

s = json.load(open(".session.json", encoding="utf-8"))
c = SportClient792(uid=str(s["uid"]), token=s["token"], unid=str(s["unid"]))
raw = c.get_history_records(1, 20)

data = raw.get("data") if isinstance(raw, dict) else raw
rows = None
if isinstance(data, dict):
    for k in ("list", "records", "rows", "data"):
        if isinstance(data.get(k), list):
            rows = data[k]
            break
if rows is None and isinstance(data, list):
    rows = data

print("== 原始顶层键 ==", list(raw.keys()) if isinstance(raw, dict) else type(raw))
if rows is None:
    print(json.dumps(raw, ensure_ascii=False, indent=2, default=str)[:4000])
    raise SystemExit

print("== 条数 %d ==" % len(rows))
keys = ["rrid", "sportType", "totalDis", "validDis", "totalTime", "validTime",
        "status", "statusInfo", "unCompleteReason", "reasonList", "isCheat",
        "stepFreqStatus", "passStatus", "isValid", "complete", "speed", "avgStepFreq"]
for r in rows:
    print("-" * 60)
    for k in keys:
        if k in r:
            print("  %-16s %s" % (k, json.dumps(r[k], ensure_ascii=False, default=str)[:200]))
    extra = [k for k in r if k not in keys]
    print("  其他键:", ", ".join(extra))
