#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""下载极验 v4 官方前端 SDK（gt4.js + 加载图）到 src/login/assets/。

这两个文件是 Geetest 官方资源，版权归极验所有，因此不随本仓库分发。
滑块识别脚本 geetest_solver.js 会从本地 assets 目录加载它们。

用法：
    python tools/fetch_gt4.py
    python tools/fetch_gt4.py --dir /path/to/src/login/assets
"""
from __future__ import annotations

import argparse
import os
import sys
import urllib.request

ASSETS = [
    ("https://static.geetest.com/v4/gt4.js", "gt4.js"),
    ("https://static.geetest.com/v4/gt4-index.html", "gt4-index.html"),
    ("https://static.geetest.com/v4/gt4-loading.gif", "gt4-loading.gif"),
]
FALLBACK = "https://static.geetest.com/v4/static/v1.0.0/js/gee-test4.js"


def download(url: str, dst: str, timeout: int = 30) -> bool:
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36",
        "Referer": "https://www.geetest.com/",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read()
    except Exception as e:                      # noqa: BLE001 网络原因很杂，一律降级
        print("  失败 %s -> %s" % (url, e))
        return False
    if len(data) < 1024:
        print("  内容过小（%d B），跳过 %s" % (len(data), url))
        return False
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst, "wb") as fh:
        fh.write(data)
    print("  %-18s %7.1f KB" % (os.path.basename(dst), len(data) / 1024.0))
    return True


def main() -> int:
    here = os.path.dirname(os.path.abspath(__file__))
    default_dir = os.path.join(os.path.dirname(here), "src", "login", "assets")
    ap = argparse.ArgumentParser(description="下载极验 gt4 前端资源")
    ap.add_argument("--dir", default=default_dir, help="目标目录（默认 src/login/assets）")
    args = ap.parse_args()

    print("下载到 %s" % args.dir)
    ok = 0
    for url, name in ASSETS:
        if download(url, os.path.join(args.dir, name)):
            ok += 1
    if ok == 0:
        print("\n主站全失败，试备用地址：")
        if download(FALLBACK, os.path.join(args.dir, "gt4.js")):
            ok = 1
    print("\n完成 %d/%d" % (ok, len(ASSETS)))
    if ok == 0:
        print("没下到资源。可以手动打开 https://static.geetest.com/v4/gt4.js 另存为 "
              "src/login/assets/gt4.js")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
