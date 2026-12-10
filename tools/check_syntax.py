#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按目标 Python 版本检查所有 .py 的语法，并顺手拦下两件常见的翻车：

1. 带 UTF-8 BOM —— Android 侧 3.11 的 ast 会报 invalid non-printable character U+FEFF
2. 用了 3.12 才允许的 f-string 嵌套同类引号（PEP 701），例如 f"...{"x" if a else "y"}..."

用法：
    python tools/check_syntax.py            # 检查 src/ 与 android/ 下的 .py
    python tools/check_syntax.py --ver 3.12
"""

from __future__ import annotations

import argparse
import ast
import pathlib
import sys

SKIP_DIRS = {"node_modules", "__pycache__", ".git", "build", ".gradle", "logs", "dist"}


def iter_py(roots):
    for root in roots:
        base = pathlib.Path(root)
        if not base.exists():
            continue
        for path in base.rglob("*.py"):
            if any(part in SKIP_DIRS for part in path.parts):
                continue
            yield path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ver", default="3.11", help="目标 Python 版本，默认 3.11（Android/Chaquopy 用这个）")
    ap.add_argument("roots", nargs="*", default=["src", "tools", "android"])
    args = ap.parse_args()

    major, minor = (int(x) for x in args.ver.split(".")[:2])
    bad = []
    count = 0

    for path in iter_py(args.roots):
        count += 1
        raw = path.read_bytes()
        if raw.startswith(b"\xef\xbb\xbf"):
            bad.append((path, "文件带 UTF-8 BOM，去 BOM 后再提交"))
            continue
        try:
            ast.parse(raw.decode("utf-8"), str(path), feature_version=(major, minor))
        except SyntaxError as exc:
            hint = ""
            if "f-string" in str(exc):
                hint = "（多半是 f-string 里嵌了同类引号，3.12 才允许）"
            bad.append((path, f"{exc}{hint}"))

    for path, why in bad:
        print(f"FAIL {path}: {why}")
    print(f"checked {count} files against Python {args.ver}, {len(bad)} failed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
