# -*- coding: utf-8 -*-
from __future__ import annotations

import sqlite3
from typing import Optional

from ..models import normalize_origin
from ..schemas import InventoryLotIn
from .common import as_dict, fetch_all, fetch_one, names_match, now_iso, unit_family
from .pricing import judge_unit_price


def list_lots(conn: sqlite3.Connection, group_id: int, active_only=True) -> list[dict]:
    sql = "SELECT * FROM inventory_lots WHERE group_id = ?"
    params: list = [group_id]
    if active_only:
        sql += " AND is_active = 1"
    sql += " ORDER BY CASE WHEN expiry_date = '' THEN 1 ELSE 0 END, expiry_date, name, id"
    rows = []
    for row in fetch_all(conn, sql, params):
        item = as_dict(row)
        judged = judge_unit_price(
            conn,
            group_id,
            item["name"],
            item.get("unit") or "",
            item.get("origin") or "",
            item.get("unit_price"),
        )
        item["price_band"] = judged["band"]
        item["price_reason"] = judged["reason"]
        item["has_stock"] = bool(item.get("has_stock"))
        item["is_active"] = bool(item.get("is_active"))
        rows.append(item)
    return rows


def add_lot(conn: sqlite3.Connection, group_id: int, payload: InventoryLotIn, user_id: Optional[int] = None) -> dict:
    origin = normalize_origin(payload.origin)
    now = now_iso()
    qty = payload.quantity if payload.quantity is not None else 0
    has_stock = 1 if payload.has_stock else 0
    existing = None
    if payload.quantity is not None and payload.quantity > 0:
        existing = fetch_one(
            conn,
            "SELECT * FROM inventory_lots WHERE group_id = ? AND is_active = 1 AND name = ? "
            "AND origin = ? AND unit = ? AND has_stock = 1 ORDER BY id DESC",
            (group_id, payload.name.strip(), origin, payload.unit.strip()),
        )
    if existing and origin == (existing["origin"] or "") and unit_family(existing["unit"]) == unit_family(payload.unit):
        new_qty = float(existing["quantity"] or 0) + float(qty)
        conn.execute(
            "UPDATE inventory_lots SET quantity = ?, unit_price = COALESCE(?, unit_price), "
            "purchase_price = purchase_price + ?, expiry_date = CASE WHEN ? != '' THEN ? ELSE expiry_date END "
            "WHERE id = ?",
            (
                new_qty,
                payload.unit_price,
                int(payload.purchase_price or 0),
                payload.expiry_date or "",
                payload.expiry_date or "",
                existing["id"],
            ),
        )
        lot_id = int(existing["id"])
    else:
        cur = conn.execute(
            "INSERT INTO inventory_lots (group_id, name, quantity, unit, category, expiry_date, origin, "
            "unit_price, purchase_price, has_stock, is_active, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,1,?)",
            (
                group_id,
                payload.name.strip(),
                qty,
                payload.unit.strip(),
                payload.category.strip(),
                payload.expiry_date or "",
                origin,
                payload.unit_price,
                int(payload.purchase_price or 0),
                has_stock,
                now,
            ),
        )
        lot_id = int(cur.lastrowid)
    conn.execute(
        "INSERT INTO purchases (group_id, user_id, name, quantity, unit, price, unit_price, origin, image_url, purchased_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        (
            group_id,
            user_id,
            payload.name.strip(),
            payload.quantity,
            payload.unit.strip(),
            int(payload.purchase_price or 0),
            payload.unit_price,
            origin,
            str(payload.image_url or "").strip(),
            now,
        ),
    )
    return as_dict(fetch_one(conn, "SELECT * FROM inventory_lots WHERE id = ?", (lot_id,)))


def matching_lots(conn: sqlite3.Connection, group_id: int, name: str) -> list[dict]:
    rows = fetch_all(
        conn,
        "SELECT * FROM inventory_lots WHERE group_id = ? AND is_active = 1 AND has_stock = 1 "
        "ORDER BY CASE WHEN expiry_date = '' THEN 1 ELSE 0 END, expiry_date, id",
        (group_id,),
    )
    return [as_dict(row) for row in rows if names_match(row["name"], name)]


def restock_shopping(conn: sqlite3.Connection, group_id: int, name: str, unit: str = "") -> None:
    existing = fetch_one(
        conn,
        "SELECT id FROM shopping_items WHERE group_id = ? AND is_active = 1 AND is_bought = 0 AND name = ?",
        (group_id, name),
    )
    if existing:
        return
    conn.execute(
        "INSERT INTO shopping_items (group_id, name, unit, added_reason, created_at) VALUES (?,?,?,?,?)",
        (group_id, name, unit, "在庫切れ", now_iso()),
    )


def deduct_ingredient(
    conn: sqlite3.Connection,
    group_id: int,
    name: str,
    quantity: Optional[float],
    unit: str = "",
) -> list[dict]:
    lots = matching_lots(conn, group_id, name)
    if not lots:
        return []
    remaining = float(quantity) if quantity is not None else None
    deductions = []
    for lot in lots:
        before = float(lot.get("quantity") or 0)
        after = before
        depleted = False
        if remaining is None or remaining <= 0:
            after = 0
            depleted = True
            remaining = 0
        else:
            take = min(before if before > 0 else remaining, remaining)
            if before <= 0:
                after = 0
                depleted = True
                remaining = 0
            else:
                after = max(0.0, before - take)
                remaining -= take
                depleted = after <= 0
        conn.execute(
            "UPDATE inventory_lots SET quantity = ?, has_stock = ? WHERE id = ?",
            (after, 0 if depleted else 1, lot["id"]),
        )
        if depleted:
            restock_shopping(conn, group_id, lot["name"], lot.get("unit") or unit)
        deductions.append(
            {
                "lot_id": int(lot["id"]),
                "name": lot["name"],
                "quantity_before": before,
                "quantity_after": after,
                "unit": lot.get("unit") or unit,
                "depleted": depleted,
            }
        )
        if remaining is not None and remaining <= 0:
            break
    return deductions
