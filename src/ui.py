# -*- coding: utf-8 -*-
"""终端界面美化：颜色、框线、对齐。

Windows 的 cmd 默认不解释 ANSI 转义序列，必须先给输出句柄打开
ENABLE_VIRTUAL_TERMINAL_PROCESSING，否则满屏都是 [36m 这种乱码。
打开失败（老系统 / 重定向到文件）就自动退回纯文本模式。
"""
import os
import sys
import shutil
import unicodedata
from typing import Optional

_ENABLED = False
_PLAIN = False


def _enable_vt() -> bool:
    if os.name != "nt":
        return True
    try:
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.windll.kernel32
        handle = k32.GetStdHandle(-11)
        if handle in (0, -1):
            return False
        mode = wintypes.DWORD()
        if not k32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        # 0x0004 = ENABLE_VIRTUAL_TERMINAL_PROCESSING
        if not k32.SetConsoleMode(handle, mode.value | 0x0004):
            return False
        return True
    except Exception:                                     # noqa: BLE001
        return False


def init(plain: bool = False) -> None:
    """在程序启动时调用一次。"""
    global _ENABLED, _PLAIN
    _PLAIN = bool(plain) or bool(os.environ.get("CAMPUSRUN_PLAIN"))
    if _PLAIN:
        _ENABLED = False
        return
    # 输出被重定向到文件/管道时不着色，避免日志里全是转义符
    if not sys.stdout.isatty():
        _ENABLED = False
        return
    _ENABLED = _enable_vt()


def enabled() -> bool:
    return _ENABLED


RESET = "\033[0m"


def _wrap(text: str, code: str) -> str:
    if not _ENABLED:
        return text
    return code + text + RESET


def bold(text: str) -> str:
    return _wrap(text, "\033[1m")


def cyan(text: str) -> str:
    return _wrap(text, "\033[36m")


def green(text: str) -> str:
    return _wrap(text, "\033[32m")


def yellow(text: str) -> str:
    return _wrap(text, "\033[33m")


def red(text: str) -> str:
    return _wrap(text, "\033[31m")


def gray(text: str) -> str:
    return _wrap(text, "\033[90m")


def blue(text: str) -> str:
    return _wrap(text, "\033[34m")


def magenta(text: str) -> str:
    return _wrap(text, "\033[35m")


# ------------------------------------------------------------------ 对齐

def width(text: str) -> int:
    """终端里占几个字符宽（中文算 2）。"""
    total = 0
    for ch in text:
        if unicodedata.combining(ch):
            continue
        total += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return total


def pad(text: str, target: int, align: str = "left") -> str:
    gap = max(0, target - width(text))
    if align == "right":
        return " " * gap + text
    if align == "center":
        left = gap // 2
        return " " * left + text + " " * (gap - left)
    return text + " " * gap


def term_width(default: int = 76) -> int:
    try:
        cols = shutil.get_terminal_size((default, 24)).columns
    except OSError:
        cols = default
    return max(48, min(96, cols - 2))


# ------------------------------------------------------------------ 组件

def rule(char: str = "─", title: str = "") -> str:
    total = term_width()
    if not title:
        return gray(char * total)
    head = " %s " % title
    rest = max(0, total - width(head) - 1)
    return gray(char + head + char * rest)


def header(title: str, right: str = "") -> str:
    total = term_width()
    left = " " + bold(cyan(title)) + " "
    right_txt = (" " + gray(right) + " ") if right else ""
    fill = max(0, total - width(left) - width(right_txt))
    return cyan("┌") + left + cyan("─" * fill) + right_txt + cyan("┐")


def footer() -> str:
    return cyan("└" + "─" * term_width() + "┘")


def kv(key: str, value: str, key_width: int = 10, color=None) -> str:
    k = gray(pad(key, key_width))
    v = value if color is None else color(value)
    return "  %s %s" % (k, v)


def item(num: str, text: str, hint: str = "") -> str:
    n = cyan(bold(num if len(num) > 1 else " " + num))
    body = text
    if hint:
        body = pad(text, 28) + gray(hint)
    return "   %s  %s" % (n, body)


def ok(text: str) -> str:
    return "  " + green("✓") + " " + text


def warn(text: str) -> str:
    return "  " + yellow("!") + " " + text


def err(text: str) -> str:
    return "  " + red("✗") + " " + text


def info(text: str) -> str:
    return "  " + blue("·") + " " + text


def step(index: int, total: int, text: str) -> str:
    return "  " + magenta("[%d/%d]" % (index, total)) + " " + text


def badge(text: str, color=None) -> str:
    color = color or green
    return color("[" + text + "]")


def ask(prompt: str) -> str:
    return cyan("?") + " " + prompt
