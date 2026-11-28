# -*- coding: utf-8 -*-
"""定番・AI を同一 Recipe 構造に正規化する。"""
from __future__ import annotations

import hashlib
import re
import sqlite3
import uuid
from typing import Any, Optional

from ..models import WASH_LEVEL_NORMAL, strip_timer_fields
from ..schemas import (
    LatestCookingLog,
    NutritionFacts,
    Recipe,
    RecipeIngredient,
    RecipeProcedure,
    RecipeSet,
)
from .boost import boost_foods_for
from .common import is_seasoning_name, json_dumps, json_loads, now_iso
from .cutting import explanations_for_text, load_cutting_terms, seed_cutting_terms
from .search import build_search_keywords, recipe_matches_query

ROLE_JA = {
    "main": "主菜",
    "side": "副菜",
    "staple": "主食",
    "soup": "汁物",
    "dessert": "デザート",
    "set": "セット",
}
ROLE_MAP = {
    "主菜": "main",
    "副菜": "side",
    "主食": "staple",
    "汁物": "soup",
    "デザート": "dessert",
    "main": "main",
    "side": "side",
    "staple": "staple",
    "soup": "soup",
    "dessert": "dessert",
    "set": "set",
}
WASH_LABEL = {1: "少", 2: "普通", 3: "多"}


def _as_float(value, default=None):
    try:
        if value in (None, ""):
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _as_int(value, default=None):
    if isinstance(value, bool):
        return default
    if isinstance(value, (int, float)):
        return int(round(float(value)))
    text = str(value or "").strip()
    match = re.search(r"\d+", text)
    if not match:
        return default
    return int(match.group(0))


def _wash_level(value) -> int:
    if value in (1, 2, 3, "1", "2", "3"):
        return int(value)
    text = str(value or "").strip()
    if text in ("少", "少ない", "few", "low"):
        return 1
    if text in ("多", "多い", "many", "high"):
        return 3
    return WASH_LEVEL_NORMAL


def _difficulty(value) -> str:
    text = str(value or "").strip()
    return text if text in ("", "簡単", "普通", "難しい") else ""


def _role(value) -> str:
    return ROLE_MAP.get(str(value or "").strip(), "main")


def _ingredient_from_any(raw, seasoning_hint=False, required=True, index=0) -> RecipeIngredient:
    if isinstance(raw, str):
        raw = {"name": raw}
    data = dict(raw or {})
    name = str(data.get("name") or data.get("ingredient") or "").strip()
    qty = _as_float(data.get("quantity") if data.get("quantity") not in ("少々",) else None)
    unit = str(data.get("unit") or "").strip()
    display = str(data.get("display_amount") or "").strip()
    if not display:
        if data.get("quantity") == "少々":
            display = "少々"
        elif qty is not None:
            display = f"{qty:g}{unit}"
    is_seasoning = bool(data.get("is_seasoning")) or seasoning_hint or is_seasoning_name(name)
    aliases = [str(x).strip() for x in (data.get("aliases") or []) if str(x).strip()]
    return RecipeIngredient(
        name=name or f"材料{index + 1}",
        quantity=qty,
        unit=unit,
        display_amount=display,
        is_seasoning=is_seasoning,
        is_required=bool(data.get("is_required", required)),
        aliases=aliases,
    )


def _steps_from_any(raw_steps) -> list[RecipeProcedure]:
    steps = []
    for i, item in enumerate(raw_steps or [], start=1):
        if isinstance(item, str):
            instruction = item.strip()
        else:
            row = dict(item or {})
            instruction = str(row.get("instruction") or row.get("text") or row.get("body") or "").strip()
        if instruction:
            steps.append(RecipeProcedure(step_no=i, instruction=instruction))
    return steps


def recipe_from_payload(payload: dict, source: str = "ai") -> Recipe:
    data = strip_timer_fields(dict(payload or {}))
    nutrition_raw = data.get("nutrition") if isinstance(data.get("nutrition"), dict) else data
    ingredients = [
        _ingredient_from_any(row, index=i)
        for i, row in enumerate(data.get("ingredients") or data.get("used_ingredients") or [])
        if (row.get("name") if isinstance(row, dict) else row)
    ]
    seasonings = [
        _ingredient_from_any(row, seasoning_hint=True, index=i)
        for i, row in enumerate(data.get("seasonings") or [])
        if (row.get("name") if isinstance(row, dict) else row)
    ]
    if not seasonings:
        seasonings = [row for row in ingredients if row.is_seasoning]
        ingredients = [row for row in ingredients if not row.is_seasoning]
    name = str(data.get("name") or data.get("recipe_name") or "献立").strip()
    rid = str(data.get("id") or "").strip() or f"{source}-{uuid.uuid4().hex[:12]}"
    return Recipe(
        id=rid,
        source=source if source in ("master", "ai", "history", "featured", "prepared", "calendar") else "ai",
        name=name,
        genre=str(data.get("genre") or data.get("category") or "").strip(),
        role=_role(data.get("role") or data.get("slot")),
        difficulty=_difficulty(data.get("difficulty")),
        wash_level=_wash_level(data.get("wash_level") or data.get("wash_up_score")),
        cooking_minutes=_as_int(data.get("cooking_minutes") or data.get("time")),
        servings=_as_int(data.get("servings"), 2) or 2,
        nutrition=NutritionFacts(
            calories=_as_float(nutrition_raw.get("calories") or nutrition_raw.get("total_calories") or data.get("calories"), 0) or 0,
            protein_g=_as_float(nutrition_raw.get("protein_g") or nutrition_raw.get("protein"), 0) or 0,
            fat_g=_as_float(nutrition_raw.get("fat_g") or nutrition_raw.get("fat"), 0) or 0,
            carbohydrate_g=_as_float(nutrition_raw.get("carbohydrate_g") or nutrition_raw.get("carbs"), 0) or 0,
            fiber_g=_as_float(nutrition_raw.get("fiber_g") or nutrition_raw.get("fiber"), 0) or 0,
            salt_g=_as_float(nutrition_raw.get("salt_g") or nutrition_raw.get("salt"), 0) or 0,
            included_nutrients=list(data.get("included_nutrients") or []),
            missing_nutrients=list(data.get("missing_nutrients") or []),
        ),
        ingredients=ingredients,
        seasonings=seasonings,
        steps=_steps_from_any(data.get("steps")),
        point=str(data.get("point") or "").strip(),
        image_url=str(data.get("image_url") or data.get("image_path") or "").strip(),
        is_favorite=bool(data.get("is_favorite")),
    )


def recipe_set_from_ai(payload: dict) -> RecipeSet:
    data = strip_timer_fields(dict(payload or {}))
    dishes_raw = list(data.get("dishes") or [])
    dishes = []
    if dishes_raw:
        for row in dishes_raw:
            dish = dict(row)
            dish.setdefault("servings", data.get("servings"))
            dishes.append(recipe_from_payload(dish, source="ai"))
    else:
        dishes.append(recipe_from_payload(data, source="ai"))
    servings = _as_int(data.get("servings"), dishes[0].servings if dishes else 2) or 2
    return RecipeSet(
        id=str(data.get("id") or f"set-{uuid.uuid4().hex[:12]}"),
        name=str(data.get("name") or data.get("recipe_name") or dishes[0].name),
        leftover_rescue=bool(data.get("leftover_rescue")),
        servings=servings,
        dishes=dishes,
        household_advice=[str(x) for x in (data.get("household_advice") or []) if str(x).strip()],
    )


def _can_make_ahead(recipe: Recipe) -> bool:
    if recipe.role in ("side", "soup"):
        return True
    blob = f"{recipe.name} {recipe.point}"
    return any(key in blob for key in ("作り置き", "冷蔵", "翌日"))


def catalog_card(recipe: Recipe) -> dict:
    nutrition = recipe.nutrition
    trend = []
    if (nutrition.protein_g or 0) >= 18:
        trend.append("高タンパク")
    if nutrition.calories and nutrition.calories <= 350:
        trend.append("ヘルシー")
    if (nutrition.fiber_g or 0) >= 4:
        trend.append("食物繊維多め")
    trend.extend(list(nutrition.included_nutrients or [])[:3])
    mains = [item.name for item in recipe.ingredients if not item.is_seasoning][:5]
    return {
        "id": recipe.id,
        "title": recipe.name,
        "role": recipe.role,
        "role_label": ROLE_JA.get(recipe.role, recipe.role),
        "make_ahead": _can_make_ahead(recipe),
        "main_ingredients": mains,
        "nutrition_trend": trend[:4],
        "genre": recipe.genre,
        "cooking_minutes": recipe.cooking_minutes,
        "calories": nutrition.calories,
    }


def persist_recipe(conn: sqlite3.Connection, recipe: Recipe, owner_user_id=None, owner_group_id=None) -> Recipe:
    now = now_iso()
    existing = conn.execute("SELECT id FROM recipes WHERE id = ?", (recipe.id,)).fetchone()
    nutrition = recipe.nutrition
    keywords = recipe.search_keywords or build_search_keywords(recipe)
    recipe.search_keywords = keywords
    recipe.can_make_ahead = _can_make_ahead(recipe)
    values = (
        recipe.source,
        owner_user_id,
        owner_group_id,
        recipe.name,
        recipe.genre,
        recipe.role,
        recipe.difficulty or "",
        int(recipe.wash_level),
        recipe.cooking_minutes,
        recipe.servings,
        int(round(nutrition.calories or 0)),
        nutrition.protein_g,
        nutrition.fat_g,
        nutrition.carbohydrate_g,
        nutrition.fiber_g,
        nutrition.salt_g,
        json_dumps(nutrition.included_nutrients),
        json_dumps(nutrition.missing_nutrients),
        recipe.point,
        recipe.image_url or recipe.image_path,
        recipe.image_url or recipe.image_path,
        1 if recipe.is_favorite else 0,
        keywords,
        now,
        recipe.id,
    )
    if existing:
        conn.execute(
            "UPDATE recipes SET source=?, owner_user_id=?, owner_group_id=?, name=?, genre=?, role=?, "
            "difficulty=?, wash_level=?, cooking_minutes=?, servings=?, calories=?, protein_g=?, fat_g=?, "
            "carbohydrate_g=?, fiber_g=?, salt_g=?, included_nutrients_json=?, missing_nutrients_json=?, "
            "point=?, image_path=?, image_url=?, is_favorite=?, search_keywords=? WHERE id=?",
            values[:-2] + (recipe.id,),
        )
        conn.execute("DELETE FROM recipe_ingredients WHERE recipe_id = ?", (recipe.id,))
        conn.execute("DELETE FROM recipe_steps WHERE recipe_id = ?", (recipe.id,))
    else:
        conn.execute(
            "INSERT INTO recipes (source, owner_user_id, owner_group_id, name, genre, role, difficulty, "
            "wash_level, cooking_minutes, servings, calories, protein_g, fat_g, carbohydrate_g, fiber_g, "
            "salt_g, included_nutrients_json, missing_nutrients_json, point, image_path, image_url, is_favorite, "
            "search_keywords, created_at, id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            values,
        )
    items = [(False, row) for row in recipe.ingredients] + [(True, row) for row in recipe.seasonings]
    for i, (is_seasoning, row) in enumerate(items):
        conn.execute(
            "INSERT INTO recipe_ingredients (recipe_id, name, quantity, unit, display_amount, "
            "is_seasoning, is_required, sort_order) VALUES (?,?,?,?,?,?,?,?)",
            (
                recipe.id,
                row.name,
                row.quantity,
                row.unit,
                row.display_amount,
                1 if (is_seasoning or row.is_seasoning) else 0,
                1 if row.is_required else 0,
                i,
            ),
        )
    for step in recipe.steps:
        conn.execute(
            "INSERT INTO recipe_steps (recipe_id, step_no, instruction) VALUES (?,?,?)",
            (recipe.id, step.step_no, step.instruction),
        )
    return recipe


def load_recipe(conn: sqlite3.Connection, recipe_id: str) -> Optional[Recipe]:
    row = conn.execute("SELECT * FROM recipes WHERE id = ?", (recipe_id,)).fetchone()
    if not row:
        return None
    ings = conn.execute(
        "SELECT * FROM recipe_ingredients WHERE recipe_id = ? ORDER BY sort_order, id",
        (recipe_id,),
    ).fetchall()
    steps = conn.execute(
        "SELECT * FROM recipe_steps WHERE recipe_id = ? ORDER BY step_no",
        (recipe_id,),
    ).fetchall()
    ingredients = []
    seasonings = []
    for item in ings:
        spec = RecipeIngredient(
            name=item["name"],
            quantity=item["quantity"],
            unit=item["unit"] or "",
            display_amount=item["display_amount"] or "",
            is_seasoning=bool(item["is_seasoning"]),
            is_required=bool(item["is_required"]),
            aliases=[],
        )
        if spec.is_seasoning:
            seasonings.append(spec)
        else:
            ingredients.append(spec)
    recipe = Recipe(
        id=row["id"],
        source=row["source"],
        name=row["name"],
        genre=row["genre"] or "",
        role=row["role"] or "main",
        difficulty=row["difficulty"] or "",
        wash_level=int(row["wash_level"] or 2),
        cooking_minutes=row["cooking_minutes"],
        servings=int(row["servings"] or 2),
        nutrition=NutritionFacts(
            calories=row["calories"] or 0,
            protein_g=row["protein_g"] or 0,
            fat_g=row["fat_g"] or 0,
            carbohydrate_g=row["carbohydrate_g"] or 0,
            fiber_g=row["fiber_g"] or 0,
            salt_g=row["salt_g"] or 0,
            included_nutrients=json_loads(row["included_nutrients_json"], []),
            missing_nutrients=json_loads(row["missing_nutrients_json"], []),
        ),
        ingredients=ingredients,
        seasonings=seasonings,
        steps=[RecipeProcedure(step_no=s["step_no"], instruction=s["instruction"]) for s in steps],
        point=row["point"] or "",
        image_url=str(row["image_url"] if "image_url" in row.keys() else "") or str(row["image_path"] or ""),
        is_favorite=bool(row["is_favorite"]),
        search_keywords=str(row["search_keywords"] if "search_keywords" in row.keys() else "") or "",
        can_make_ahead=False,
        missing_nutrients=json_loads(row["missing_nutrients_json"], []),
    )
    recipe.can_make_ahead = _can_make_ahead(recipe)
    if not recipe.search_keywords:
        recipe.search_keywords = build_search_keywords(recipe)
    return recipe


def list_recipes(
    conn: sqlite3.Connection,
    source: Optional[str] = None,
    q: Optional[str] = None,
) -> list[Recipe]:
    if source:
        rows = conn.execute(
            "SELECT id FROM recipes WHERE source = ? ORDER BY name",
            (source,),
        ).fetchall()
    else:
        rows = conn.execute("SELECT id FROM recipes ORDER BY source, name").fetchall()
    out = []
    query = str(q or "").strip()
    for row in rows:
        recipe = load_recipe(conn, row["id"])
        if not recipe:
            continue
        if query and not recipe_matches_query(recipe, query):
            continue
        out.append(recipe)
    return out


def load_latest_log(conn: sqlite3.Connection, user_id: int, recipe_id: str) -> Optional[LatestCookingLog]:
    if not user_id or not recipe_id:
        return None
    log = conn.execute(
        """
        SELECT id, rating, portion, taste_intensity, memo, difficulty, cooked_at
        FROM cooking_logs
        WHERE user_id = ? AND recipe_id = ?
        ORDER BY cooked_at DESC, id DESC
        LIMIT 1
        """,
        (user_id, recipe_id),
    ).fetchone()
    feedback = conn.execute(
        """
        SELECT rating, portion, taste_intensity, comment, difficulty, created_at
        FROM recipe_feedback
        WHERE user_id = ? AND recipe_id = ?
        ORDER BY created_at DESC, id DESC
        LIMIT 1
        """,
        (user_id, recipe_id),
    ).fetchone()
    if not log and not feedback:
        return None
    memo = str((log["memo"] if log else "") or (feedback["comment"] if feedback else "") or "")
    rating = int((log["rating"] if log else 0) or 0)
    if rating <= 0 and feedback:
        rating = int(feedback["rating"] or 0)
    portion = str((log["portion"] if log else "") or (feedback["portion"] if feedback else "") or "")
    taste = str(
        (log["taste_intensity"] if log else "") or (feedback["taste_intensity"] if feedback else "") or ""
    )
    return LatestCookingLog(
        id=int(log["id"]) if log else 0,
        rating=rating,
        portion=portion,
        taste_intensity=taste,
        memo=memo,
        comment=memo,
        difficulty=str((log["difficulty"] if log else "") or (feedback["difficulty"] if feedback else "") or ""),
        cooked_at=str((log["cooked_at"] if log else "") or (feedback["created_at"] if feedback else "") or ""),
    )


def cooking_skill_for(conn: sqlite3.Connection, user_id: Optional[int]) -> str:
    if not user_id:
        return "普通"
    row = conn.execute(
        "SELECT cooking_skill FROM user_profiles WHERE user_id = ?",
        (user_id,),
    ).fetchone()
    skill = str(row["cooking_skill"] if row else "") or "普通"
    return skill if skill in ("苦手", "普通", "得意") else "普通"


def enrich_recipe_detail(conn: sqlite3.Connection, recipe: Recipe, user: Optional[dict] = None) -> Recipe:
    from .recommend import missing_nutrients

    user_id = int(user["id"]) if user and user.get("id") else None
    recipe.latest_log = load_latest_log(conn, user_id, recipe.id) if user_id else None
    missing = missing_nutrients(recipe)
    recipe.missing_nutrients = missing
    recipe.boost_foods = boost_foods_for(missing)
    recipe.can_make_ahead = _can_make_ahead(recipe)
    skill = cooking_skill_for(conn, user_id)
    if skill == "苦手":
        catalog = load_cutting_terms(conn)
        all_terms = []
        seen = set()
        for step in recipe.steps:
            found = explanations_for_text(step.instruction, catalog)
            step.term_explanations = found
            for item in found:
                if item.term not in seen:
                    seen.add(item.term)
                    all_terms.append(item)
        recipe.term_explanations = all_terms
    else:
        recipe.term_explanations = []
        for step in recipe.steps:
            step.term_explanations = []
    return recipe


def refresh_search_keywords(conn: sqlite3.Connection) -> int:
    count = 0
    rows = conn.execute("SELECT id FROM recipes").fetchall()
    for row in rows:
        recipe = load_recipe(conn, row["id"])
        if not recipe:
            continue
        keywords = build_search_keywords(recipe)
        conn.execute("UPDATE recipes SET search_keywords = ? WHERE id = ?", (keywords, recipe.id))
        count += 1
    return count


def seed_master_recipes(conn: sqlite3.Connection) -> int:
    seed_cutting_terms(conn)
    try:
        from streamlit_app import master_catalog
    except ImportError:
        empty = conn.execute(
            "SELECT COUNT(*) AS n FROM recipes WHERE TRIM(COALESCE(search_keywords, '')) = ''"
        ).fetchone()["n"]
        if empty:
            refresh_search_keywords(conn)
        return 0
    catalog = list(getattr(master_catalog, "MASTER_RECIPES", []) or [])
    catalog.extend(getattr(master_catalog, "MASTER_SIDE_RECIPES", []) or [])
    existing_ids = {
        str(row["id"]) for row in conn.execute("SELECT id FROM recipes").fetchall()
    }
    count = 0
    for item in catalog:
        payload = dict(item)
        payload["source"] = "master"
        payload.setdefault(
            "id",
            f"master-{hashlib.md5(str(item.get('name') or item.get('id')).encode('utf-8')).hexdigest()[:12]}",
        )
        payload.setdefault("wash_level", item.get("wash_up_score") or 2)
        recipe = recipe_from_payload(payload, source="master")
        if recipe.id in existing_ids:
            continue
        persist_recipe(conn, recipe)
        existing_ids.add(recipe.id)
        count += 1
    empty = conn.execute(
        "SELECT COUNT(*) AS n FROM recipes WHERE TRIM(COALESCE(search_keywords, '')) = ''"
    ).fetchone()["n"]
    if count or empty:
        refresh_search_keywords(conn)
    return count


def required_items(recipe: Recipe) -> list[RecipeIngredient]:
    items = list(recipe.ingredients) + list(recipe.seasonings)
    return [row for row in items if row.is_required]
