# -*- coding: utf-8 -*-
"""食べた！を1トランザクションで処理する。"""
from __future__ import annotations

import sqlite3
from typing import Optional

from fastapi import HTTPException

from ..models import COOKED_WHITE_RICE_PER_100G
from ..schemas import EatMealRequest, NutritionFacts, Recipe
from .common import json_dumps, looks_like_staple, names_match, now_iso, today_iso
from .household import is_low_carb, owned_seasoning_names
from .inventory import deduct_ingredient
from .recipes import load_recipe, persist_recipe, required_items

WHITE_RICE_GRAMS = 150.0
LOW_CARB_FACTOR = 0.5


def implied_staple(recipe: Recipe, low_carb: bool, enabled: bool = True) -> Optional[dict]:
    if not enabled:
        return None
    if looks_like_staple(recipe.name, recipe.genre, recipe.role):
        return None
    grams = WHITE_RICE_GRAMS * (LOW_CARB_FACTOR if low_carb else 1.0)
    factor = grams / 100.0
    per = COOKED_WHITE_RICE_PER_100G
    return {
        "name": "ロカボ小盛りごはん" if low_carb else "白米（みなし主食）",
        "grams": grams,
        "low_carb": low_carb,
        "calories": round(per["calories"] * factor, 1),
        "protein_g": round(per["protein_g"] * factor, 2),
        "fat_g": round(per["fat_g"] * factor, 2),
        "carbohydrate_g": round(per["carbohydrate_g"] * factor, 2),
        "fiber_g": round(per["fiber_g"] * factor, 2),
        "salt_g": round(per["salt_g"] * factor, 2),
    }


def _sum_nutrition(recipe: Recipe, staple: Optional[dict], servings_ratio: float = 1.0) -> NutritionFacts:
    n = recipe.nutrition
    extra = staple or {}
    return NutritionFacts(
        calories=round((n.calories + float(extra.get("calories") or 0)) * servings_ratio, 1),
        protein_g=round((n.protein_g + float(extra.get("protein_g") or 0)) * servings_ratio, 2),
        fat_g=round((n.fat_g + float(extra.get("fat_g") or 0)) * servings_ratio, 2),
        carbohydrate_g=round((n.carbohydrate_g + float(extra.get("carbohydrate_g") or 0)) * servings_ratio, 2),
        fiber_g=round((n.fiber_g + float(extra.get("fiber_g") or 0)) * servings_ratio, 2),
        salt_g=round((n.salt_g + float(extra.get("salt_g") or 0)) * servings_ratio, 2),
        included_nutrients=list(n.included_nutrients),
        missing_nutrients=list(n.missing_nutrients),
    )


def _update_mbti(conn: sqlite3.Connection, user_id: int, recipe: Recipe) -> dict:
    now = now_iso()
    row = conn.execute("SELECT * FROM food_mbti WHERE user_id = ?", (user_id,)).fetchone()
    sample = int(row["sample_count"] if row else 0) + 1
    payload = {
        "last_recipe": recipe.name,
        "genre": recipe.genre,
        "difficulty": recipe.difficulty,
        "wash_level": recipe.wash_level,
    }
    type_code = str(row["type_code"] if row else "") or "SFHR"
    conn.execute(
        "INSERT INTO food_mbti (user_id, type_code, sample_count, payload_json, updated_at) "
        "VALUES (?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET sample_count=excluded.sample_count, "
        "payload_json=excluded.payload_json, updated_at=excluded.updated_at",
        (user_id, type_code, sample, json_dumps(payload), now),
    )
    return {"type_code": type_code, "sample_count": sample}


def eat_meal(conn: sqlite3.Connection, user: dict, req: EatMealRequest) -> dict:
    group_id = int(user["family_group_id"] or 0)
    if not group_id:
        raise HTTPException(status_code=400, detail="ファミリーグループが未設定です")
    user_id = int(user["id"])
    recipe = req.recipe
    if recipe is None and req.recipe_id:
        recipe = load_recipe(conn, req.recipe_id)
    if recipe is None and not req.prepared_meal_id:
        raise HTTPException(status_code=400, detail="recipe または recipe_id または prepared_meal_id が必要です")

    prepared = None
    if req.prepared_meal_id:
        prepared = conn.execute(
            "SELECT * FROM prepared_meals WHERE id = ? AND group_id = ? AND has_stock = 1",
            (req.prepared_meal_id, group_id),
        ).fetchone()
        if not prepared:
            raise HTTPException(status_code=404, detail="作り置きが見つかりません")
        if recipe is None:
            recipe = load_recipe(conn, prepared["recipe_id"] or "") or Recipe(
                id=str(prepared["recipe_id"] or f"prepared-{prepared['id']}"),
                source="prepared",
                name=prepared["recipe_name"],
                nutrition=NutritionFacts(
                    calories=prepared["calories_per_serving"] or 0,
                    protein_g=prepared["protein_g"] or 0,
                    fat_g=prepared["fat_g"] or 0,
                    carbohydrate_g=prepared["carbohydrate_g"] or 0,
                ),
            )

    persist_recipe(conn, recipe, owner_user_id=user_id, owner_group_id=group_id)

    eaters = list(dict.fromkeys([int(x) for x in (req.eater_ids or []) if x] + [user_id]))
    servings_ratio = 1.0
    if req.servings and recipe.servings:
        servings_ratio = float(req.servings) / max(float(recipe.servings), 1)

    deductions = []
    restocked = []
    prepared_id = None
    if prepared is not None:
        take = float(req.servings or 1)
        left = max(0.0, float(prepared["servings_left"] or 0) - take)
        conn.execute(
            "UPDATE prepared_meals SET servings_left = ?, has_stock = ?, updated_at = ? WHERE id = ?",
            (left, 0 if left <= 0 else 1, now_iso(), prepared["id"]),
        )
        prepared_id = int(prepared["id"])
        servings_ratio = take
    else:
        owned = owned_seasoning_names(conn, group_id)
        for item in required_items(recipe):
            if item.is_seasoning and any(names_match(item.name, owned_name) for owned_name in owned):
                continue
            qty = item.quantity
            if qty is not None:
                qty = float(qty) * servings_ratio
            found = deduct_ingredient(conn, group_id, item.name, qty, item.unit)
            deductions.extend(found)
            for row in found:
                if row["depleted"]:
                    restocked.append(row["name"])

    staple = implied_staple(recipe, is_low_carb(conn, group_id), enabled=req.add_implied_staple)
    nutrition = _sum_nutrition(recipe, staple, 1.0 if prepared is not None else servings_ratio)
    now = now_iso()
    difficulty = req.difficulty or recipe.difficulty or ""
    portion = str(req.portion or "").strip()
    if portion == "普通":
        portion = "ちょうどよい"
    taste = str(req.taste_intensity or "").strip()
    rating = int(req.rating) if req.rating else 0
    cur = conn.execute(
        "INSERT INTO cooking_logs (user_id, cooked_by_user_id, group_id, recipe_id, recipe_name, cooked_at, "
        "slot, source, calories, protein_g, fat_g, carbohydrate_g, fiber_g, salt_g, implied_staple_json, "
        "difficulty, memo, rating, portion, taste_intensity) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            user_id,
            user_id,
            group_id,
            recipe.id,
            recipe.name,
            now,
            req.slot,
            recipe.source,
            nutrition.calories,
            nutrition.protein_g,
            nutrition.fat_g,
            nutrition.carbohydrate_g,
            nutrition.fiber_g,
            nutrition.salt_g,
            json_dumps(staple) if staple else "",
            difficulty,
            req.memo or "",
            rating,
            portion,
            taste,
        ),
    )
    log_id = int(cur.lastrowid)
    conn.execute(
        "INSERT INTO recipe_feedback (user_id, recipe_id, recipe_name, portion, taste_intensity, "
        "rating, difficulty, comment, cooking_log_id, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (
            user_id,
            recipe.id,
            recipe.name,
            portion,
            taste,
            rating or 3,
            difficulty,
            req.memo or "",
            log_id,
            now,
        ),
    )
    for eater_id in eaters:
        conn.execute(
            "INSERT OR IGNORE INTO meal_eaters (cooking_log_id, user_id, created_at) VALUES (?,?,?)",
            (log_id, eater_id, now),
        )
        conn.execute(
            "INSERT INTO nutrition_logs (user_id, cooking_log_id, log_date, recipe_name, slot, calories, "
            "protein_g, fat_g, carbohydrate_g, fiber_g, salt_g, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                eater_id,
                log_id,
                today_iso(),
                recipe.name,
                req.slot,
                nutrition.calories,
                nutrition.protein_g,
                nutrition.fat_g,
                nutrition.carbohydrate_g,
                nutrition.fiber_g,
                nutrition.salt_g,
                now,
            ),
        )
        conn.execute(
            "INSERT INTO user_stats (user_id, cook_badge_count, updated_at) VALUES (?, 1, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET cook_badge_count = cook_badge_count + 1, updated_at = excluded.updated_at",
            (eater_id, now),
        )
    for item in recipe.ingredients:
        conn.execute(
            "INSERT INTO cooking_log_ingredients (cooking_log_id, name, quantity, unit) VALUES (?,?,?,?)",
            (log_id, item.name, item.quantity, item.unit),
        )
    mbti = _update_mbti(conn, user_id, recipe)
    stats = conn.execute("SELECT cook_badge_count FROM user_stats WHERE user_id = ?", (user_id,)).fetchone()
    return {
        "cooking_log_id": log_id,
        "recipe_id": recipe.id,
        "recipe_name": recipe.name,
        "inventory_deductions": deductions,
        "prepared_meal_id": prepared_id,
        "implied_staple": staple,
        "nutrition": nutrition,
        "restocked": sorted(set(restocked)),
        "mbti": mbti,
        "cook_badge_count": int(stats["cook_badge_count"] if stats else 0),
    }
