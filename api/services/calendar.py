# -*- coding: utf-8 -*-
"""日ごと・食事枠ごとのジャンル/気分/リクエストで献立を割り当てる。"""
from __future__ import annotations

from datetime import date, timedelta

from ..schemas import CalendarSlotPref, Recipe


SLOT_LABELS = ("朝", "昼", "夜")
SLOT_KEYS = {"朝": "breakfast", "昼": "lunch", "夜": "dinner", "晩": "dinner"}


def _pref_map(prefs: list[CalendarSlotPref]) -> dict[tuple[str, str], CalendarSlotPref]:
    out = {}
    for pref in prefs or []:
        day = str(pref.date or "").strip()
        slot = str(pref.slot or "").strip()
        if day and slot:
            out[(day, slot)] = pref
    return out


def _score(recipe: Recipe, genre: str, mood: str, free_request: str, used_ids: set[str]) -> int:
    score = 0
    blob = f"{recipe.name} {recipe.genre} {recipe.role} {recipe.point}"
    if recipe.id in used_ids:
        score -= 40
    if genre and genre in (recipe.genre or blob):
        score += 30
    if mood == "時短" and (recipe.wash_level == 1 or (recipe.cooking_minutes or 99) <= 20):
        score += 20
    if mood == "ヘルシー" and (recipe.nutrition.calories or 0) <= 450:
        score += 16
    if mood == "ガッツリ" and (recipe.nutrition.calories or 0) >= 480:
        score += 16
    if mood == "さっぱり" and recipe.wash_level <= 2:
        score += 10
    if mood == "こってり" and (recipe.nutrition.fat_g or 0) >= 10:
        score += 12
    if free_request and free_request in blob:
        score += 25
    score += {"朝": 0, "main": 4, "side": 2}.get(recipe.role, 0)
    return score


def resolve_catalog_recipe(catalog: list[Recipe], ref) -> Recipe | None:
    if ref is None:
        return None
    if isinstance(ref, Recipe):
        return next((item for item in catalog if item.id == ref.id), ref)
    if isinstance(ref, dict):
        rid = str(ref.get("recipe_id") or ref.get("id") or "").strip()
        name = str(ref.get("title") or ref.get("name") or ref.get("recipe_name") or "").strip()
    else:
        rid = str(ref or "").strip()
        name = ""
    if rid:
        for item in catalog:
            if item.id == rid:
                return item
    if name:
        for item in catalog:
            if item.name == name:
                return item
    return None


def apply_ai_plan(
    start: date,
    days: int,
    catalog: list[Recipe],
    prefs: list[CalendarSlotPref],
    ai_plan: dict | None,
) -> list[dict]:
    """AI が返した recipe_id をカタログの実データに結合する。欠けた枠はスコア選定で埋める。"""
    lookup = _pref_map(prefs)
    used: set[str] = set()
    by_slot: dict[tuple[str, str], Recipe] = {}
    for day_row in list((ai_plan or {}).get("days_plan") or []):
        if not isinstance(day_row, dict):
            continue
        day_s = str(day_row.get("date") or "").strip()
        for slot in SLOT_LABELS:
            key = SLOT_KEYS.get(slot, "dinner")
            raw = day_row.get(slot) or day_row.get(key)
            recipe = resolve_catalog_recipe(catalog, raw)
            if recipe and day_s:
                by_slot[(day_s, slot)] = recipe
                used.add(recipe.id)
    rows = []
    for i in range(days):
        day = start + timedelta(days=i)
        day_s = day.isoformat()
        for slot in SLOT_LABELS:
            pref = lookup.get((day_s, slot)) or CalendarSlotPref(date=day_s, slot=slot)
            recipe = by_slot.get((day_s, slot))
            if recipe is None:
                recipe = pick_recipe(catalog, pref.genre, pref.mood, pref.free_request, used)
            used.add(recipe.id)
            if len(used) >= len(catalog):
                used = {recipe.id}
            rows.append(
                {
                    "date": day_s,
                    "slot": slot,
                    "genre": pref.genre,
                    "mood": pref.mood,
                    "free_request": pref.free_request,
                    "recipe": recipe,
                }
            )
    return rows


def pick_recipe(catalog: list[Recipe], genre: str, mood: str, free_request: str, used_ids: set[str]) -> Recipe:
    if not catalog:
        raise ValueError("定番レシピがありません")
    ranked = sorted(
        catalog,
        key=lambda recipe: _score(recipe, genre, mood, free_request, used_ids),
        reverse=True,
    )
    return ranked[0]


def build_plan_days(start: date, days: int, catalog: list[Recipe], prefs: list[CalendarSlotPref]):
    lookup = _pref_map(prefs)
    used = set()
    rows = []
    for i in range(days):
        day = start + timedelta(days=i)
        day_s = day.isoformat()
        for slot in SLOT_LABELS:
            pref = lookup.get((day_s, slot)) or CalendarSlotPref(date=day_s, slot=slot)
            recipe = pick_recipe(catalog, pref.genre, pref.mood, pref.free_request, used)
            used.add(recipe.id)
            if len(used) >= len(catalog):
                used = {recipe.id}
            rows.append(
                {
                    "date": day_s,
                    "slot": slot,
                    "genre": pref.genre,
                    "mood": pref.mood,
                    "free_request": pref.free_request,
                    "recipe": recipe,
                }
            )
    return rows


def as_days_plan(rows: list[dict]) -> list[dict]:
    by_date = {}
    for row in rows:
        day = by_date.setdefault(
            row["date"],
            {"date": row["date"], "breakfast": None, "lunch": None, "dinner": None},
        )
        key = SLOT_KEYS.get(row["slot"], "dinner")
        recipe = row["recipe"]
        payload = recipe.model_dump() if hasattr(recipe, "model_dump") else dict(recipe)
        payload["recipe_name"] = payload.get("name") or row.get("recipe_name") or ""
        payload["slot_id"] = row.get("id")
        payload["genre"] = row.get("genre") or ""
        payload["mood"] = row.get("mood") or ""
        payload["free_request"] = row.get("free_request") or ""
        day[key] = payload
    return list(by_date.values())
