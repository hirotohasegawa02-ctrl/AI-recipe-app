# -*- coding: utf-8 -*-
from __future__ import annotations

import sqlite3

from ..schemas import HouseholdSettingsIn, HouseholdSettingsOut
from .common import as_dict, fetch_all, fetch_one, now_iso


def get_settings(conn: sqlite3.Connection, group_id: int) -> HouseholdSettingsOut:
    row = fetch_one(conn, "SELECT * FROM household_settings WHERE group_id = ?", (group_id,))
    if not row:
        conn.execute(
            "INSERT INTO household_settings (group_id, updated_at) VALUES (?, ?)",
            (group_id, now_iso()),
        )
        row = fetch_one(conn, "SELECT * FROM household_settings WHERE group_id = ?", (group_id,))
    ng = [r["allergen_code"] for r in fetch_all(conn, "SELECT allergen_code FROM household_ng WHERE group_id = ?", (group_id,))]
    owned = [r["name"] for r in fetch_all(conn, "SELECT name FROM owned_seasonings WHERE group_id = ? ORDER BY name", (group_id,))]
    data = as_dict(row)
    return HouseholdSettingsOut(
        group_id=group_id,
        reduce_salt=bool(data.get("reduce_salt")),
        high_protein=bool(data.get("high_protein")),
        low_carb=bool(data.get("low_carb")),
        kids_mild=bool(data.get("kids_mild")),
        notes=data.get("notes") or "",
        ng_codes=ng,
        owned_seasonings=owned,
    )


def save_settings(conn: sqlite3.Connection, group_id: int, payload: HouseholdSettingsIn) -> HouseholdSettingsOut:
    conn.execute(
        "INSERT INTO household_settings (group_id, reduce_salt, high_protein, low_carb, kids_mild, notes, updated_at) "
        "VALUES (?,?,?,?,?,?,?) ON CONFLICT(group_id) DO UPDATE SET "
        "reduce_salt=excluded.reduce_salt, high_protein=excluded.high_protein, low_carb=excluded.low_carb, "
        "kids_mild=excluded.kids_mild, notes=excluded.notes, updated_at=excluded.updated_at",
        (
            group_id,
            1 if payload.reduce_salt else 0,
            1 if payload.high_protein else 0,
            1 if payload.low_carb else 0,
            1 if payload.kids_mild else 0,
            payload.notes,
            now_iso(),
        ),
    )
    conn.execute("DELETE FROM household_ng WHERE group_id = ?", (group_id,))
    for code in payload.ng_codes:
        if str(code).strip():
            conn.execute(
                "INSERT OR IGNORE INTO household_ng (group_id, allergen_code, created_at) VALUES (?,?,?)",
                (group_id, str(code).strip(), now_iso()),
            )
    conn.execute("DELETE FROM owned_seasonings WHERE group_id = ?", (group_id,))
    for name in payload.owned_seasonings:
        if str(name).strip():
            conn.execute(
                "INSERT OR IGNORE INTO owned_seasonings (group_id, name) VALUES (?, ?)",
                (group_id, str(name).strip()),
            )
    return get_settings(conn, group_id)


def is_low_carb(conn: sqlite3.Connection, group_id: int) -> bool:
    row = fetch_one(conn, "SELECT low_carb FROM household_settings WHERE group_id = ?", (group_id,))
    return bool(row and row["low_carb"])


def owned_seasoning_names(conn: sqlite3.Connection, group_id: int) -> set[str]:
    return {r["name"] for r in fetch_all(conn, "SELECT name FROM owned_seasonings WHERE group_id = ?", (group_id,))}
