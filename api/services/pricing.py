# -*- coding: utf-8 -*-
"""単価判定。産地未設定は平均計算から必ず除外する。"""
from __future__ import annotations

import sqlite3
from typing import Optional

from ..models import UNIT_PRICE_BAND, origin_usable_for_unit_price, normalize_origin
from .common import fetch_all, unit_family


def comparable_unit_prices(
    conn: sqlite3.Connection,
    group_id: int,
    name: str,
    unit: str,
    origin: str,
) -> list[float]:
    origin = normalize_origin(origin)
    if not origin_usable_for_unit_price(origin):
        return []
    family = unit_family(unit)
    rows = fetch_all(
        conn,
        "SELECT unit_price, unit, origin FROM purchases "
        "WHERE group_id = ? AND name = ? AND unit_price IS NOT NULL AND unit_price > 0",
        (group_id, name),
    )
    samples = []
    for row in rows:
        if not origin_usable_for_unit_price(row["origin"]):
            continue
        if normalize_origin(row["origin"]) != origin:
            continue
        if unit_family(row["unit"]) != family:
            continue
        samples.append(float(row["unit_price"]))
    return samples


def judge_unit_price(
    conn: sqlite3.Connection,
    group_id: int,
    name: str,
    unit: str,
    origin: str,
    unit_price: Optional[float],
) -> dict:
    origin = normalize_origin(origin)
    ignored = not origin_usable_for_unit_price(origin)
    if ignored:
        return {
            "band": "unknown",
            "reason": "産地が未設定のため、底値・高値の平均計算から除外しました",
            "sample_count": 0,
            "average": None,
            "origin": origin,
            "ignored_unset_origin": True,
        }
    if unit_price is None or float(unit_price) <= 0:
        return {
            "band": "unknown",
            "reason": "単価が未入力です",
            "sample_count": 0,
            "average": None,
            "origin": origin,
            "ignored_unset_origin": False,
        }
    samples = comparable_unit_prices(conn, group_id, name, unit, origin)
    if len(samples) < 2:
        return {
            "band": "unknown",
            "reason": "同じ産地の比較サンプルが不足しています",
            "sample_count": len(samples),
            "average": (sum(samples) / len(samples)) if samples else None,
            "origin": origin,
            "ignored_unset_origin": False,
        }
    avg = sum(samples) / len(samples)
    price = float(unit_price)
    if price < avg * (1 - UNIT_PRICE_BAND):
        band, reason = "bottom", "同じ産地の平均より15%以上安い"
    elif price > avg * (1 + UNIT_PRICE_BAND):
        band, reason = "high", "同じ産地の平均より15%以上高い"
    else:
        band, reason = "standard", "同じ産地の平均の範囲内"
    return {
        "band": band,
        "reason": reason,
        "sample_count": len(samples),
        "average": round(avg, 2),
        "origin": origin,
        "ignored_unset_origin": False,
    }
