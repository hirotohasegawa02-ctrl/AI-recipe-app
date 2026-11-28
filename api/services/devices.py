# -*- coding: utf-8 -*-
"""FCM デバイストークン。複数端末を user_devices で保持する。"""
from __future__ import annotations

import sqlite3

from fastapi import HTTPException

from ..schemas import DeviceTokenIn, DeviceTokenOut
from .common import as_dict, fetch_all, fetch_one, now_iso


def upsert_device(conn: sqlite3.Connection, user_id: int, payload: DeviceTokenIn) -> DeviceTokenOut:
    token = str(payload.fcm_token or "").strip()
    if len(token) < 8:
        raise HTTPException(status_code=400, detail="fcm_token が短すぎます")
    now = now_iso()
    conn.execute(
        "UPDATE user_devices SET is_active = 0, last_seen_at = ? WHERE fcm_token = ? AND user_id != ?",
        (now, token, user_id),
    )
    existing = fetch_one(
        conn,
        "SELECT * FROM user_devices WHERE user_id = ? AND fcm_token = ?",
        (user_id, token),
    )
    if existing:
        conn.execute(
            "UPDATE user_devices SET platform = CASE WHEN ? != '' THEN ? ELSE platform END, "
            "device_name = CASE WHEN ? != '' THEN ? ELSE device_name END, "
            "is_active = 1, last_seen_at = ? WHERE id = ?",
            (
                payload.platform,
                payload.platform,
                payload.device_name,
                payload.device_name,
                now,
                existing["id"],
            ),
        )
        row_id = int(existing["id"])
    else:
        cur = conn.execute(
            "INSERT INTO user_devices (user_id, fcm_token, platform, device_name, is_active, last_seen_at, created_at) "
            "VALUES (?,?,?,?,1,?,?)",
            (user_id, token, payload.platform.strip(), payload.device_name.strip(), now, now),
        )
        row_id = int(cur.lastrowid)
    row = as_dict(fetch_one(conn, "SELECT * FROM user_devices WHERE id = ?", (row_id,)))
    return DeviceTokenOut(
        id=int(row["id"]),
        user_id=int(row["user_id"]),
        fcm_token=row["fcm_token"],
        platform=row.get("platform") or "",
        device_name=row.get("device_name") or "",
        is_active=bool(row.get("is_active")),
        last_seen_at=row.get("last_seen_at") or "",
    )


def list_devices(conn: sqlite3.Connection, user_id: int) -> list[DeviceTokenOut]:
    rows = fetch_all(
        conn,
        "SELECT * FROM user_devices WHERE user_id = ? AND is_active = 1 ORDER BY last_seen_at DESC",
        (user_id,),
    )
    return [
        DeviceTokenOut(
            id=int(row["id"]),
            user_id=int(row["user_id"]),
            fcm_token=row["fcm_token"],
            platform=row["platform"] or "",
            device_name=row["device_name"] or "",
            is_active=True,
            last_seen_at=row["last_seen_at"] or "",
        )
        for row in rows
    ]
