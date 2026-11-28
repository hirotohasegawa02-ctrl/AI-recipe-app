# -*- coding: utf-8 -*-
from __future__ import annotations

import sqlite3
from typing import Optional

from fastapi import HTTPException, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from ..models import STAPLE_SEASONINGS
from .common import (
    TOKEN_DAYS,
    as_dict,
    fetch_one,
    hash_passcode,
    new_token,
    now_iso,
    plus_days_iso,
    verify_passcode,
)

bearer = HTTPBearer(auto_error=False)


def _ensure_profile(conn: sqlite3.Connection, user_id: int) -> None:
    now = now_iso()
    conn.execute(
        "INSERT OR IGNORE INTO user_profiles (user_id, updated_at) VALUES (?, ?)",
        (user_id, now),
    )
    conn.execute(
        "INSERT OR IGNORE INTO user_stats (user_id, updated_at) VALUES (?, ?)",
        (user_id, now),
    )
    conn.execute(
        "INSERT OR IGNORE INTO taste_profiles (user_id, updated_at) VALUES (?, ?)",
        (user_id, now),
    )
    conn.execute(
        "INSERT OR IGNORE INTO food_mbti (user_id, updated_at) VALUES (?, ?)",
        (user_id, now),
    )


def _seed_group_defaults(conn: sqlite3.Connection, group_id: int) -> None:
    now = now_iso()
    conn.execute(
        "INSERT OR IGNORE INTO household_settings (group_id, updated_at) VALUES (?, ?)",
        (group_id, now),
    )
    for name in STAPLE_SEASONINGS:
        conn.execute(
            "INSERT OR IGNORE INTO owned_seasonings (group_id, name) VALUES (?, ?)",
            (group_id, name),
        )


def create_personal_group(conn: sqlite3.Connection, user_id: int, label: str) -> int:
    now = now_iso()
    cur = conn.execute(
        "INSERT INTO groups (name, is_personal, is_active, created_at) VALUES (?, 1, 1, ?)",
        (f"{label}のキッチン", now),
    )
    group_id = int(cur.lastrowid)
    conn.execute(
        "INSERT INTO group_members (group_id, user_id, role, joined_at) VALUES (?, ?, 'admin', ?)",
        (group_id, user_id, now),
    )
    conn.execute(
        "UPDATE users SET family_group_id = ?, updated_at = ? WHERE id = ?",
        (group_id, now, user_id),
    )
    _seed_group_defaults(conn, group_id)
    return group_id


def issue_token(conn: sqlite3.Connection, user_id: int) -> str:
    token = new_token()
    conn.execute(
        "INSERT INTO auth_tokens (token, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
        (token, user_id, plus_days_iso(TOKEN_DAYS), now_iso()),
    )
    return token


def public_name(user: dict) -> str:
    return str(user.get("display_name") or user.get("nickname") or user.get("username") or "").strip()


def get_user_by_id(conn: sqlite3.Connection, user_id: int) -> dict:
    row = fetch_one(conn, "SELECT * FROM users WHERE id = ?", (user_id,))
    if not row:
        raise HTTPException(status_code=401, detail="ユーザーが見つかりません")
    data = as_dict(row)
    data["display_name"] = public_name(data)
    return data


def require_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Security(bearer),
) -> dict:
    from ..db import connect

    if credentials is None or not credentials.credentials:
        raise HTTPException(status_code=401, detail="認証が必要です")
    conn = connect()
    try:
        row = fetch_one(
            conn,
            "SELECT t.token, t.expires_at, u.* FROM auth_tokens t "
            "JOIN users u ON u.id = t.user_id WHERE t.token = ?",
            (credentials.credentials,),
        )
        if not row:
            raise HTTPException(status_code=401, detail="トークンが無効です")
        data = as_dict(row)
        if str(data.get("expires_at") or "") < now_iso():
            raise HTTPException(status_code=401, detail="トークンの期限が切れています")
        data["display_name"] = public_name(data)
        return data
    finally:
        conn.close()


def create_guest(conn: sqlite3.Connection, device_id: str, display_name: str = "") -> dict:
    device_id = str(device_id or "").strip()
    if len(device_id) < 4:
        raise HTTPException(status_code=400, detail="device_id が短すぎます")
    existing = fetch_one(
        conn,
        "SELECT * FROM users WHERE device_id = ? AND is_anonymous = 1",
        (device_id,),
    )
    if existing:
        user = as_dict(existing)
        user["display_name"] = public_name(user)
        token = issue_token(conn, int(user["id"]))
        return {**user, "token": token}
    now = now_iso()
    username = f"guest_{device_id[:24]}"
    name = str(display_name or "").strip() or "ゲスト"
    cur = conn.execute(
        "INSERT INTO users (username, device_id, is_anonymous, nickname, display_name, created_at, updated_at) "
        "VALUES (?, ?, 1, ?, ?, ?, ?)",
        (username, device_id, name, name, now, now),
    )
    user_id = int(cur.lastrowid)
    _ensure_profile(conn, user_id)
    create_personal_group(conn, user_id, name)
    user = get_user_by_id(conn, user_id)
    token = issue_token(conn, user_id)
    return {**user, "token": token}


def register_user(conn: sqlite3.Connection, display_name: str, password: str, device_id: str = "") -> dict:
    name = str(display_name or "").strip()
    if len(name) < 2:
        raise HTTPException(status_code=400, detail="表示名は2文字以上必要です")
    taken = fetch_one(
        conn,
        "SELECT id FROM users WHERE username = ? OR display_name = ?",
        (name, name),
    )
    if taken:
        raise HTTPException(status_code=409, detail="その表示名は使われています")
    now = now_iso()
    salt, digest = hash_passcode(password)
    cur = conn.execute(
        "INSERT INTO users (username, device_id, passcode_salt, passcode_hash, is_anonymous, "
        "nickname, display_name, created_at, updated_at) VALUES (?, ?, ?, ?, 0, ?, ?, ?, ?)",
        (name, device_id.strip(), salt, digest, name, name, now, now),
    )
    user_id = int(cur.lastrowid)
    _ensure_profile(conn, user_id)
    create_personal_group(conn, user_id, name)
    user = get_user_by_id(conn, user_id)
    token = issue_token(conn, user_id)
    return {**user, "token": token}


def login_user(conn: sqlite3.Connection, display_name: str, password: str) -> dict:
    name = str(display_name or "").strip()
    row = fetch_one(
        conn,
        "SELECT * FROM users WHERE username = ? OR display_name = ?",
        (name, name),
    )
    if not row:
        raise HTTPException(status_code=401, detail="ログインに失敗しました")
    user = as_dict(row)
    user["display_name"] = public_name(user)
    if not verify_passcode(password, user.get("passcode_salt") or "", user.get("passcode_hash") or ""):
        raise HTTPException(status_code=401, detail="ログインに失敗しました")
    token = issue_token(conn, int(user["id"]))
    return {**user, "token": token}


def update_display_name(conn: sqlite3.Connection, user_id: int, display_name: str) -> dict:
    name = str(display_name or "").strip()
    if not name:
        return get_user_by_id(conn, user_id)
    taken = fetch_one(
        conn,
        "SELECT id FROM users WHERE (username = ? OR display_name = ?) AND id != ?",
        (name, name, user_id),
    )
    if taken:
        raise HTTPException(status_code=409, detail="その表示名は使われています")
    conn.execute(
        "UPDATE users SET username = ?, display_name = ?, nickname = ?, updated_at = ? WHERE id = ?",
        (name, name, name, now_iso(), user_id),
    )
    return get_user_by_id(conn, user_id)


def require_group_id(user: dict) -> int:
    gid = user.get("family_group_id")
    if not gid:
        raise HTTPException(status_code=400, detail="ファミリーグループが未設定です")
    return int(gid)


def member_role(conn: sqlite3.Connection, group_id: int, user_id: int) -> str:
    row = fetch_one(
        conn,
        "SELECT role FROM group_members WHERE group_id = ? AND user_id = ?",
        (group_id, user_id),
    )
    return str(row["role"]) if row else ""
