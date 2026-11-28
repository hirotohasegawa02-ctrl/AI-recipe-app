# -*- coding: utf-8 -*-
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

JST = timezone(timedelta(hours=9))
PBKDF2_ROUNDS = 120_000
TOKEN_DAYS = 30

UNIT_FAMILIES = {
    "g": "weight",
    "グラム": "weight",
    "kg": "weight",
    "ml": "volume",
    "cc": "volume",
    "l": "volume",
    "個": "count",
    "本": "count",
    "枚": "count",
    "袋": "count",
    "パック": "count",
    "缶": "count",
    "丁": "count",
    "玉": "count",
    "房": "count",
    "束": "count",
}

SEASONING_HINTS = (
    "塩",
    "砂糖",
    "しょうゆ",
    "醤油",
    "みりん",
    "料理酒",
    "酢",
    "油",
    "こしょう",
    "胡椒",
    "サラダ油",
    "オリーブ",
    "味噌",
    "みそ",
    "だし",
    "コンソメ",
    "ケチャップ",
    "マヨネーズ",
    "ソース",
    "酒",
    "スパイス",
)

STAPLE_HINTS = ("ごはん", "ご飯", "白米", "飯", "パン", "麺", "うどん", "そば", "パスタ", "ラーメン")


def now_iso() -> str:
    return datetime.now(JST).replace(microsecond=0).isoformat()


def today_iso() -> str:
    return datetime.now(JST).date().isoformat()


def plus_days_iso(days: int) -> str:
    return (datetime.now(JST) + timedelta(days=days)).replace(microsecond=0).isoformat()


def hash_passcode(password: str, salt_hex: Optional[str] = None) -> tuple[str, str]:
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ROUNDS)
    return salt.hex(), digest.hex()


def verify_passcode(password: str, salt_hex: str, hash_hex: str) -> bool:
    if not salt_hex or not hash_hex:
        return False
    _, digest = hash_passcode(password, salt_hex)
    return hmac.compare_digest(digest, hash_hex)


def new_token() -> str:
    return secrets.token_urlsafe(32)


def new_invite_token() -> str:
    return secrets.token_urlsafe(16)


def as_dict(row) -> dict[str, Any]:
    if row is None:
        return {}
    return dict(row)


def json_dumps(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def json_loads(text, default=None):
    if default is None:
        default = {}
    raw = str(text or "").strip()
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return default


def normalize_name(value: str) -> str:
    return re.sub(r"\s+", "", str(value or "")).strip().lower()


def names_match(left: str, right: str) -> bool:
    a = normalize_name(left)
    b = normalize_name(right)
    if not a or not b:
        return False
    return a == b or a in b or b in a


def unit_family(unit: str) -> str:
    key = str(unit or "").strip().lower()
    return UNIT_FAMILIES.get(key) or UNIT_FAMILIES.get(str(unit or "").strip()) or key or "other"


def is_seasoning_name(name: str) -> bool:
    text = str(name or "")
    return any(hint in text for hint in SEASONING_HINTS)


def looks_like_staple(name: str, genre: str = "", role: str = "") -> bool:
    blob = f"{name} {genre} {role}"
    return any(hint in blob for hint in STAPLE_HINTS) or role == "staple"


def fetch_one(conn: sqlite3.Connection, sql: str, params=()):
    return conn.execute(sql, params).fetchone()


def fetch_all(conn: sqlite3.Connection, sql: str, params=()):
    return conn.execute(sql, params).fetchall()
