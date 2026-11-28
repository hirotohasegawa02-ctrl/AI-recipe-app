# -*- coding: utf-8 -*-
"""Gemini / stub 出力を共通 Recipe に正規化する。オリジナル創作はせず、登録済みIDを結合する。"""
from __future__ import annotations

import sqlite3
import sys
from datetime import date
from pathlib import Path

from fastapi import HTTPException

from ..models import strip_timer_fields
from ..schemas import Recipe, RecipeSet
from . import calendar as calendar_svc
from .recipes import catalog_card, persist_recipe, recipe_from_payload

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "streamlit_app") not in sys.path:
    sys.path.insert(0, str(ROOT / "streamlit_app"))

ROLE_FROM_SLOT = {
    "主菜": "main",
    "副菜": "side",
    "主食": "staple",
    "汁物": "soup",
    "デザート": "dessert",
    "付け合わせ": "side",
}


def _inventory_payload(conn: sqlite3.Connection, group_id: int, extra: dict) -> dict:
    lots = conn.execute(
        "SELECT name, quantity, unit, expiry_date, has_stock FROM inventory_lots "
        "WHERE group_id = ? AND is_active = 1",
        (group_id,),
    ).fetchall()
    ingredients = [
        {
            "name": row["name"],
            "quantity": row["quantity"],
            "unit": row["unit"],
            "expiry": row["expiry_date"],
            "has_stock": bool(row["has_stock"]),
            "priority": False,
        }
        for row in lots
        if row["has_stock"]
    ]
    household = conn.execute(
        "SELECT * FROM household_settings WHERE group_id = ?",
        (group_id,),
    ).fetchone()
    ng = [r["allergen_code"] for r in conn.execute("SELECT allergen_code FROM household_ng WHERE group_id = ?", (group_id,))]
    owned = [r["name"] for r in conn.execute("SELECT name FROM owned_seasonings WHERE group_id = ?", (group_id,))]
    payload = {
        "ingredients": ingredients,
        "servings": extra.get("servings") or 2,
        "genre": extra.get("genre") or "",
        "cooking_time": extra.get("cooking_time") or "20〜30分",
        "cooking_skill": extra.get("cooking_skill") or "普通",
        "free_request": extra.get("free_request") or "",
        "allergies": extra.get("allergies") or "、".join(ng),
        "owned_seasonings": owned,
        "leftover_rescue": bool(extra.get("leftover_rescue")),
        "meal_slots": extra.get("meal_slots") or ["主菜", "副菜"],
        "household_custom": {
            "reduce_salt": bool(household["reduce_salt"]) if household else False,
            "high_protein": bool(household["high_protein"]) if household else False,
            "low_carb": bool(household["low_carb"]) if household else False,
            "kids_mild": bool(household["kids_mild"]) if household else False,
        },
        "household": {
            "reduce_salt": bool(household["reduce_salt"]) if household else False,
            "high_protein": bool(household["high_protein"]) if household else False,
            "low_carb": bool(household["low_carb"]) if household else False,
            "kids_mild": bool(household["kids_mild"]) if household else False,
        },
    }
    return payload


def _load_ai_v2():
    try:
        from streamlit_app import ai_v2
    except ImportError:
        from importlib import import_module

        ai_v2 = import_module("ai_v2")
    return ai_v2


def _pick_by_role(catalog: list[Recipe], role: str, used: set[str]) -> Recipe | None:
    for item in catalog:
        if item.role == role and item.id not in used:
            return item
    for item in catalog:
        if item.id not in used:
            return item
    return catalog[0] if catalog else None


def hydrate_registered_menu(catalog: list[Recipe], raw: dict, extra: dict) -> RecipeSet:
    leftover = bool(extra.get("leftover_rescue") or (raw or {}).get("leftover_rescue"))
    wanted = list(extra.get("meal_slots") or ["主菜", "副菜"])
    if leftover:
        wanted = ["主菜", "副菜"]
    by_id = {item.id: item for item in catalog}
    dishes: list[Recipe] = []
    used: set[str] = set()
    for row in list((raw or {}).get("dishes") or []):
        recipe = calendar_svc.resolve_catalog_recipe(catalog, row)
        if recipe and recipe.id not in used:
            dishes.append(recipe)
            used.add(recipe.id)
    for slot in wanted:
        role = ROLE_FROM_SLOT.get(str(slot), "main")
        if any(item.role == role for item in dishes):
            continue
        picked = _pick_by_role(catalog, role, used)
        if picked:
            dishes.append(picked)
            used.add(picked.id)
    if leftover:
        main = next((item for item in dishes if item.role == "main"), None) or _pick_by_role(catalog, "main", used)
        side = next((item for item in dishes if item.role == "side"), None)
        if side is None:
            used_now = {main.id} if main else set()
            side = _pick_by_role(catalog, "side", used_now)
        dishes = [item for item in (main, side) if item]
    if not dishes:
        raise HTTPException(status_code=400, detail="定番レシピがありません")
    reason = str((raw or {}).get("reason") or "").strip()
    advice = [str(x) for x in ((raw or {}).get("household_advice") or []) if str(x).strip()]
    if reason and reason not in advice:
        advice = [reason] + advice
    name = "・".join(item.name for item in dishes[:3]) or "献立"
    return RecipeSet(
        id=str((raw or {}).get("id") or f"set-{dishes[0].id}"),
        name=str((raw or {}).get("recipe_name") or (raw or {}).get("name") or name),
        leftover_rescue=leftover,
        servings=int(extra.get("servings") or dishes[0].servings or 2),
        dishes=dishes,
        household_advice=advice,
        reason=reason or (advice[0] if advice else "登録済みの定番レシピから組み合わせました"),
    )


def generate_unified_menu(conn: sqlite3.Connection, group_id: int, extra: dict):
    from .recipes import list_recipes, seed_master_recipes

    seed_master_recipes(conn)
    catalog = list_recipes(conn, "master") or list_recipes(conn)
    if not catalog:
        raise HTTPException(status_code=400, detail="定番レシピがありません")
    payload = _inventory_payload(conn, group_id, extra or {})
    if payload.get("leftover_rescue") and not payload.get("ingredients"):
        raise HTTPException(status_code=400, detail="在庫あり（has_stock=true）の食材がありません。")
    payload["catalog"] = [catalog_card(item) for item in catalog]
    ai_v2 = _load_ai_v2()
    try:
        raw = ai_v2.select_registered_menu(payload)
    except PermissionError:
        raw = ai_v2.stub_select_registered_menu(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception:
        raw = ai_v2.stub_select_registered_menu(payload)
    menu = hydrate_registered_menu(catalog, raw if isinstance(raw, dict) else {}, extra or {})
    for dish in menu.dishes:
        persist_recipe(conn, dish, owner_group_id=group_id)
    return menu


def select_calendar_from_catalog(
    conn: sqlite3.Connection,
    group_id: int,
    start: date,
    days: int,
    catalog: list[Recipe],
    prefs,
    extra: dict | None = None,
):
    payload = _inventory_payload(conn, group_id, extra or {})
    payload["catalog"] = [catalog_card(item) for item in catalog]
    payload["days"] = days
    payload["start_date"] = start.isoformat()
    payload["slots"] = [
        pref.model_dump() if hasattr(pref, "model_dump") else dict(pref) for pref in (prefs or [])
    ]
    ai_v2 = _load_ai_v2()
    reason = ""
    raw = None
    try:
        raw = ai_v2.select_calendar_recipes(payload)
    except Exception:
        raw = None
    if isinstance(raw, dict):
        reason = str(raw.get("reason") or "").strip()
        rows = calendar_svc.apply_ai_plan(start, days, catalog, prefs, raw)
    else:
        rows = calendar_svc.build_plan_days(start, days, catalog, prefs)
        reason = "登録済みの定番レシピから、枠のジャンルと気分に合わせて選びました"
    return rows, reason


def parse_ai_recipe_json(raw: dict):
    return recipe_from_payload(strip_timer_fields(raw), source="ai")
