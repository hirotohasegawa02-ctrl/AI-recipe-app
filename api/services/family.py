# -*- coding: utf-8 -*-
"""ゲスト個人グループからファミリーグループへの合流。"""
from __future__ import annotations

import sqlite3

from fastapi import HTTPException

from ..models import INVITE_EXPIRE_DAYS
from .common import as_dict, fetch_one, new_invite_token, now_iso, plus_days_iso


def create_invite(conn: sqlite3.Connection, group_id: int, user_id: int) -> dict:
    token = new_invite_token()
    expires_at = plus_days_iso(INVITE_EXPIRE_DAYS)
    conn.execute(
        "INSERT INTO group_invites (group_id, token, invited_by_user_id, expires_at, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (group_id, token, user_id, expires_at, now_iso()),
    )
    return {
        "token": token,
        "group_id": group_id,
        "expires_at": expires_at,
        "invite_path": f"/join/{token}",
    }


def _discard_personal_kitchen(conn: sqlite3.Connection, group_id: int) -> dict:
    """合流元の個人在庫・世帯カスタム・買い物を破棄する。"""
    lots = conn.execute(
        "SELECT COUNT(*) AS n FROM inventory_lots WHERE group_id = ? AND is_active = 1",
        (group_id,),
    ).fetchone()["n"]
    conn.execute("UPDATE inventory_lots SET is_active = 0, has_stock = 0 WHERE group_id = ?", (group_id,))
    conn.execute("UPDATE shopping_items SET is_active = 0 WHERE group_id = ?", (group_id,))
    conn.execute("DELETE FROM household_ng WHERE group_id = ?", (group_id,))
    conn.execute("DELETE FROM owned_seasonings WHERE group_id = ?", (group_id,))
    conn.execute(
        "UPDATE household_settings SET reduce_salt = 0, high_protein = 0, low_carb = 0, "
        "kids_mild = 0, notes = '', updated_at = ? WHERE group_id = ?",
        (now_iso(), group_id),
    )
    conn.execute(
        "UPDATE prepared_meals SET has_stock = 0, servings_left = 0, updated_at = ? WHERE group_id = ?",
        (now_iso(), group_id),
    )
    conn.execute("UPDATE groups SET is_active = 0 WHERE id = ?", (group_id,))
    return {"discarded_inventory_lots": int(lots), "discarded_household_settings": True}


def join_family(conn: sqlite3.Connection, user: dict, invite_token: str) -> dict:
    token = str(invite_token or "").strip()
    invite = fetch_one(
        conn,
        "SELECT * FROM group_invites WHERE token = ? AND revoked = 0",
        (token,),
    )
    if not invite:
        raise HTTPException(status_code=404, detail="招待リンクが無効です")
    invite = as_dict(invite)
    if str(invite.get("expires_at") or "") < now_iso():
        raise HTTPException(status_code=410, detail="招待の期限が切れています")

    target_gid = int(invite["group_id"])
    target = fetch_one(conn, "SELECT * FROM groups WHERE id = ? AND is_active = 1", (target_gid,))
    if not target:
        raise HTTPException(status_code=404, detail="ファミリーグループが見つかりません")

    user_id = int(user["id"])
    old_gid = int(user["family_group_id"]) if user.get("family_group_id") else None
    discarded = {
        "discarded_personal_group_id": None,
        "discarded_inventory_lots": 0,
        "discarded_household_settings": False,
    }

    if old_gid == target_gid:
        return {
            "user_id": user_id,
            "family_group_id": target_gid,
            "message": "すでにこのファミリーグループのメンバーです",
            **discarded,
        }

    now = now_iso()
    if old_gid:
        member_count = fetch_one(
            conn,
            "SELECT COUNT(*) AS n FROM group_members WHERE group_id = ?",
            (old_gid,),
        )["n"]
        old_group = as_dict(fetch_one(conn, "SELECT * FROM groups WHERE id = ?", (old_gid,)) or {})
        personal = bool(old_group.get("is_personal")) or int(member_count or 0) <= 1
        conn.execute(
            "DELETE FROM group_members WHERE group_id = ? AND user_id = ?",
            (old_gid, user_id),
        )
        if personal:
            discarded = _discard_personal_kitchen(conn, old_gid)
            discarded["discarded_personal_group_id"] = old_gid
        discarded.setdefault("discarded_inventory_lots", 0)
        discarded.setdefault("discarded_household_settings", False)

    conn.execute(
        "INSERT OR IGNORE INTO group_members (group_id, user_id, role, joined_at) VALUES (?, ?, 'member', ?)",
        (target_gid, user_id, now),
    )
    conn.execute("UPDATE groups SET is_personal = 0 WHERE id = ?", (target_gid,))
    conn.execute(
        "UPDATE users SET family_group_id = ?, updated_at = ? WHERE id = ?",
        (target_gid, now, user_id),
    )
    return {
        "user_id": user_id,
        "family_group_id": target_gid,
        "message": "ファミリーグループに参加しました。合流先の在庫を正として読み込みます。",
        **discarded,
    }
