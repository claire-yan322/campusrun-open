# -*- coding: utf-8 -*-
"""多账号令牌库：登录一次，之后切号不用再输密码、不用再过滑块。

存的是服务端下发的 token 而不是密码 —— token 是会话凭据，泄露后果与密码
等价，所以文件权限本身不设防的情况下，请把它当成密码同等对待。
文件放在程序目录 accounts.json，一个账号一条，最新使用的排在最前。
"""
import io
import json
import os
import sys
import time
from typing import Any, Dict, List, Optional


def app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


ACCOUNTS_FILE = os.path.join(app_dir(), "accounts.json")


def _empty() -> Dict[str, Any]:
    return {"active": "", "items": []}


def load() -> Dict[str, Any]:
    try:
        with io.open(ACCOUNTS_FILE, encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return _empty()
    if not isinstance(data, dict):
        return _empty()
    data.setdefault("active", "")
    if not isinstance(data.get("items"), list):
        data["items"] = []
    data["items"] = [it for it in data["items"] if isinstance(it, dict) and it.get("phone")]
    return data


def save(data: Dict[str, Any]) -> bool:
    try:
        with io.open(ACCOUNTS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return True
    except OSError:
        return False


def items() -> List[Dict[str, Any]]:
    return load()["items"]


def get(phone: str) -> Optional[Dict[str, Any]]:
    phone = (phone or "").strip()
    if not phone:
        return None
    for it in load()["items"]:
        if str(it.get("phone")) == phone:
            return it
    return None


def active() -> Optional[Dict[str, Any]]:
    data = load()
    phone = data.get("active") or ""
    for it in data["items"]:
        if str(it.get("phone")) == phone:
            return it
    return data["items"][0] if data["items"] else None


def upsert(phone: str, token: Optional[str], uid: Any = None, unid: Any = None,
           name: Optional[str] = None) -> bool:
    """有 token 就更新/新增；token 为空只更新展示名。"""
    phone = (phone or "").strip()
    if not phone:
        return False
    data = load()
    target = None
    for it in data["items"]:
        if str(it.get("phone")) == phone:
            target = it
            break
    if target is None:
        if not token:
            return False
        target = {"phone": phone}
        data["items"].insert(0, target)
    if token:
        target["token"] = token
        target["at"] = int(time.time())
    if uid:
        target["uid"] = uid
    if unid:
        target["unid"] = unid
    if name:
        target["name"] = name
    data["active"] = phone
    # 最近用的放最前
    data["items"].sort(key=lambda it: (str(it.get("phone")) != phone, -int(it.get("at") or 0)))
    return save(data)


def set_active(phone: str) -> bool:
    data = load()
    if not any(str(it.get("phone")) == phone for it in data["items"]):
        return False
    data["active"] = phone
    return save(data)


def remove(phone: str) -> bool:
    data = load()
    before = len(data["items"])
    data["items"] = [it for it in data["items"] if str(it.get("phone")) != phone]
    if data.get("active") == phone:
        data["active"] = data["items"][0]["phone"] if data["items"] else ""
    return save(data) if len(data["items"]) != before else False


def describe(it: Dict[str, Any]) -> str:
    name = it.get("name") or "未命名"
    phone = str(it.get("phone") or "")
    masked = phone[:3] + "****" + phone[-4:] if len(phone) >= 8 else phone
    has_token = "已登录" if it.get("token") else "待登录"
    return "%s  %s  %s" % (name, masked, has_token)
