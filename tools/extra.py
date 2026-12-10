# -*- coding: utf-8 -*-
"""7.3.92 协议套件补充入口：黑名单、学期进度、排行榜、单次记录回查。
cli.py 没暴露这些接口，这里补上，参数与 cli.py 保持一致。

用法:
  python extra.py -t TOKEN --uid UID --unid UNID --cheat
  python extra.py -t TOKEN --uid UID --semester
  python extra.py -t TOKEN --uid UID --ranks --rank-type 1
  python extra.py -t TOKEN --uid UID --record --rrid 1234567
"""
import argparse
import json
import os
import sys

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "src", "7.3.92")
if BASE not in sys.path:
    sys.path.insert(0, BASE)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from sport_client import SportClient792   # noqa: E402


def dump(title, obj):
    print(f"== {title} ==")
    if hasattr(obj, "__dict__") and not isinstance(obj, (dict, list)):
        obj = dict(vars(obj))
    if isinstance(obj, (dict, list)):
        print(json.dumps(obj, ensure_ascii=False, indent=2, default=str)[:4000])
    else:
        print(obj)


def main():
    p = argparse.ArgumentParser(description="运动世界校园 7.3.92 补充查询")
    p.add_argument("-t", "--token", required=True)
    p.add_argument("--uid", required=True)
    p.add_argument("--unid")
    p.add_argument("--cheat", action="store_true", help="查询作弊/违规通报黑名单")
    p.add_argument("--semester", action="store_true", help="查询学期进度与有效次数")
    p.add_argument("--mode", type=int, default=6, help="跑步模式：6=自由跑 1=计分跑，默认 6")
    p.add_argument("--ranks", action="store_true", help="查询排行榜")
    p.add_argument("--rank-type", default="1", help="排行榜类型，默认 1")
    p.add_argument("--record", action="store_true", help="回查单次成绩")
    p.add_argument("--rrid", help="流水号，配合 --record")
    a = p.parse_args()

    c = SportClient792(uid=a.uid, token=a.token, unid=a.unid)

    if a.cheat:
        dump("违规黑名单", c.get_cheat_blacklist())
    if a.semester:
        s = c.get_semester_progress(a.mode)
        if s:
            print(f"学期={s.semester_name} 已完成={s.total_completed_distance}km 目标={s.target_distance}km "
                  f"剩余={s.remaining_distance}km 有效次数={s.valid_count}")
        else:
            print(f"学期进度: 查询为空（mode={a.mode}）")
    if a.ranks:
        try:
            dump("排行榜", c.get_ranks(int(a.rank_type)))
        except (TypeError, ValueError):
            dump("排行榜", c.get_ranks(1))
    if a.record:
        if not a.rrid:
            print("回查: 需要 --rrid")
        else:
            dump(f"单次记录 {a.rrid}", c.get_run_record_detail(int(a.rrid)))


if __name__ == "__main__":
    main()
