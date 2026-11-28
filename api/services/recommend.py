# -*- coding: utf-8 -*-
"""レシピ単体の不足栄養を、登録済みレシピから補う。AIテキストは使わない。"""
from __future__ import annotations

from ..schemas import Recipe, RecipeRecommendation, RecipeRecommendationsOut
from .boost import boost_foods_for
from .common import looks_like_staple

MAIN_OR_STAPLE_ROLES = {"main", "staple", "set"}

PROTEIN_HINTS = ("豚", "鶏", "牛", "卵", "豆腐", "魚", "肉", "納豆", "鮭", "さば", "ツナ")
FIBER_HINTS = ("キャベツ", "ブロッコリー", "きのこ", "ごぼう", "れんこん", "野菜", "もやし", "ほうれん草")
VITAMIN_HINTS = ("トマト", "にんじん", "小松菜", "ピーマン", "レモン", "果物")
CALCIUM_HINTS = ("牛乳", "チーズ", "ヨーグルト", "小松菜", "豆腐", "しらす")
IRON_HINTS = ("レバー", "ほうれん草", "あさり", "ひじき")
CARB_HINTS = ("ごはん", "ご飯", "米", "パン", "麺", "うどん", "パスタ", "じゃがいも")


def _blob(recipe: Recipe) -> str:
    names = " ".join(item.name for item in list(recipe.ingredients) + list(recipe.seasonings))
    return f"{recipe.name} {recipe.genre} {recipe.role} {recipe.point} {names}"


def _has_any(blob: str, hints: tuple[str, ...]) -> bool:
    return any(hint in blob for hint in hints)


def missing_nutrients(recipe: Recipe) -> list[str]:
    found = []
    for item in recipe.nutrition.missing_nutrients:
        text = str(item).strip()
        if text and text not in found:
            found.append(text)
    n = recipe.nutrition
    blob = _blob(recipe)
    if n.protein_g < 12 and not _has_any(blob, PROTEIN_HINTS):
        found.append("たんぱく質")
    if n.fiber_g < 3 and not _has_any(blob, FIBER_HINTS):
        found.append("食物繊維")
    if n.carbohydrate_g < 20 and recipe.role != "staple" and not _has_any(blob, CARB_HINTS):
        found.append("炭水化物")
    if not _has_any(blob, VITAMIN_HINTS) and "ビタミン" not in found:
        found.append("ビタミン")
    if not _has_any(blob, CALCIUM_HINTS) and "カルシウム" not in found:
        found.append("カルシウム")
    if not _has_any(blob, IRON_HINTS) and "鉄分" not in found:
        found.append("鉄分")
    # 重複除去（順序維持）
    out = []
    for item in found:
        if item not in out:
            out.append(item)
    return out[:4]


def _fills(candidate: Recipe, nutrient: str) -> bool:
    blob = _blob(candidate)
    n = candidate.nutrition
    if nutrient == "たんぱく質":
        return n.protein_g >= 12 or _has_any(blob, PROTEIN_HINTS)
    if nutrient == "食物繊維":
        return n.fiber_g >= 3 or _has_any(blob, FIBER_HINTS)
    if nutrient == "炭水化物":
        return n.carbohydrate_g >= 20 or candidate.role == "staple" or _has_any(blob, CARB_HINTS)
    if nutrient == "ビタミン":
        return _has_any(blob, VITAMIN_HINTS)
    if nutrient == "カルシウム":
        return _has_any(blob, CALCIUM_HINTS)
    if nutrient == "鉄分":
        return _has_any(blob, IRON_HINTS)
    included = " ".join(candidate.nutrition.included_nutrients)
    return nutrient in included or nutrient in blob


def _is_main_or_staple(recipe: Recipe) -> bool:
    if recipe.role in MAIN_OR_STAPLE_ROLES:
        return True
    return looks_like_staple(recipe.name, recipe.genre, recipe.role)


def recommend_for_recipe(source: Recipe, catalog: list[Recipe], limit: int = 6) -> RecipeRecommendationsOut:
    missing = missing_nutrients(source)
    source_is_main = _is_main_or_staple(source)
    ranked = []
    for candidate in catalog:
        if candidate.id == source.id or candidate.name == source.name:
            continue
        if source_is_main and _is_main_or_staple(candidate):
            continue
        filled = [item for item in missing if _fills(candidate, item)]
        if not filled:
            continue
        score = len(filled) * 10 + (candidate.nutrition.protein_g / 10)
        ranked.append((score, candidate, filled))
    ranked.sort(key=lambda row: row[0], reverse=True)
    items = []
    for _score, candidate, filled in ranked[:limit]:
        reason = "不足しやすい「" + "・".join(filled) + "」を補えます"
        items.append(RecipeRecommendation(recipe=candidate, reason=reason, fills_nutrients=filled))
    if not items:
        for candidate in catalog:
            if candidate.id == source.id:
                continue
            if source_is_main and _is_main_or_staple(candidate):
                continue
            items.append(
                RecipeRecommendation(
                    recipe=candidate,
                    reason="別の定番レシピです",
                    fills_nutrients=[],
                )
            )
            if len(items) >= min(limit, 3):
                break
    return RecipeRecommendationsOut(
        recipe_id=source.id,
        missing_nutrients=missing,
        items=items,
        boost_foods=boost_foods_for(missing),
    )
