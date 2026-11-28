# -*- coding: utf-8 -*-
"""Flutter（iOS/Android）向け FastAPI サーバー。"""
from __future__ import annotations

import sys
from pathlib import Path

from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pandas import DataFrame

ROOT = Path(__file__).resolve().parent.parent
STREAMLIT_APP = ROOT / "streamlit_app"
if str(STREAMLIT_APP) not in sys.path:
    sys.path.insert(0, str(STREAMLIT_APP))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ai_services import (  # noqa: E402
    AI_GENERIC_ERROR,
    DEFAULT_MEAL_SLOTS,
    GeminiCallError,
    RecipePrefs,
    analyze_nutrition_balance,
    coerce_servings,
    generate_recipe_from_inventory,
    get_configured_gemini_key,
    normalize_slot_list,
)
from database import (  # noqa: E402
    ApiQuotaExceeded,
    apply_inventory_missing,
    featured_recipe_api_payload,
    init_db,
)

from food_mbti import (  # noqa: E402
    calculation_result_payload,
    diagnose_from_calculation_input,
)

from api.schemas import (  # noqa: E402
    AnalyzeNutritionRequest,
    AnalyzeNutritionResponse,
    FeaturedRecipeResponse,
    GenerateRecipeRequest,
    GenerateRecipeResponse,
    HealthResponse,
    IngredientIn,
    MBTICalculationRequest,
    MBTICalculationResponse,
    SeasoningFlags,
    coerce_cooking_skill,
    coerce_cooking_time,
)

app = FastAPI(
    title="Smart Kitchen AI API",
    description="在庫食材からレシピを生成する API。Flutter アプリから呼び出します。",
    version="1.4.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_origin_regex=r".*",
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _ingredients_to_df(ingredients: list[IngredientIn]) -> DataFrame:
    rows = []
    for index, item in enumerate(ingredients, start=1):
        rows.append(
            {
                "id": item.id if item.id is not None else index,
                "name": item.name.strip(),
                "quantity": item.quantity,
                "unit": item.unit or "",
                "has_stock": item.has_stock,
                "expiry_date": item.expiry_date or "",
                "category": item.category or "",
            }
        )
    return DataFrame(rows)


def _merge_owned_seasonings(body: GenerateRecipeRequest) -> list[str]:
    flags = body.seasoning_flags or SeasoningFlags()
    names = list(flags.owned_names())
    seen = {n.strip() for n in names}
    for extra in body.owned_seasonings or []:
        text = str(extra or "").strip()
        if text and text not in seen:
            names.append(text)
            seen.add(text)
    return names


def _strip_recipe_radar(recipe: dict) -> dict:
    """レーダーチャート用データは栄養診断API専用。レシピ生成からは外す。"""
    data = dict(recipe or {})
    data.pop("nutrition_analysis", None)
    data.pop("radar", None)
    return data


def _feedback_payload(body: GenerateRecipeRequest) -> list[dict]:
    items = []
    for fb in body.past_feedback or []:
        items.append(
            {
                "recipe_name": fb.recipe_name,
                "portion": fb.portion,
                "taste_intensity": fb.taste_intensity,
                "rating": fb.rating,
                "comment": fb.comment,
            }
        )
    return items


@app.get("/health", response_model=HealthResponse, tags=["system"])
def health() -> HealthResponse:
    """サーバーが起動しているかの確認用。"""
    return HealthResponse(status="ok")


@app.get(
    "/api/v1/featured-recipe",
    response_model=FeaturedRecipeResponse,
    tags=["recipe"],
)
def featured_recipe(
    target_month: Optional[str] = Query(
        None,
        description='対象月。例: "2026-11"。未指定なら当月',
    ),
) -> FeaturedRecipeResponse:
    """月イチ特集レシピを1件返す。ネイティブアプリのホームバナー用。"""
    init_db()
    payload = featured_recipe_api_payload(target_month)
    if not payload:
        raise HTTPException(
            status_code=404,
            detail="指定した月の特集レシピはありません。",
        )
    return FeaturedRecipeResponse.model_validate(payload)


@app.post(
    "/api/v1/calculate-mbti",
    response_model=MBTICalculationResponse,
    tags=["mbti"],
)
def calculate_mbti(body: MBTICalculationRequest) -> MBTICalculationResponse:
    """自己申告・調理要約・お気に入りから食のMBTIを判定する。"""
    prefs = body.taste_preferences
    logs = body.cooking_logs_summary
    result = diagnose_from_calculation_input(
        taste_preferences={
            "seasoning": prefs.seasoning,
            "cooking_style": prefs.cooking_style,
            "health_priority": prefs.health_priority,
            "adventure_level": prefs.adventure_level,
        },
        cooking_logs_summary={
            "total_cooked": logs.total_cooked,
            "quick_recipes_count": logs.quick_recipes_count,
            "healthy_recipes_count": logs.healthy_recipes_count,
            "adventurous_recipes_count": logs.adventurous_recipes_count,
        },
        favorites=list(body.favorites or []),
        user_id=body.user_id,
    )
    return MBTICalculationResponse.model_validate(calculation_result_payload(result))


@app.post(
    "/api/v1/generate-recipe",
    response_model=GenerateRecipeResponse,
    tags=["recipe"],
)
def generate_recipe(body: GenerateRecipeRequest) -> GenerateRecipeResponse:
    """選択された食材リストからレシピを生成して JSON で返す。"""
    api_key, _source = get_configured_gemini_key()
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="Gemini API Key が未設定です。環境変数 GEMINI_API_KEY を設定してください。",
        )

    ingredients = [
        item
        for item in body.ingredients
        if (item.name or "").strip() and item.has_stock
    ]
    if not ingredients:
        raise HTTPException(
            status_code=400,
            detail="在庫あり（has_stock=true）の食材がありません。",
        )

    slots = normalize_slot_list(body.meal_slots) or list(DEFAULT_MEAL_SLOTS)
    selected_ids = [
        item.id if item.id is not None else index
        for index, item in enumerate(ingredients, start=1)
        if item.priority
    ]
    cooking_time = coerce_cooking_time(body.cooking_time)
    cooking_skill = coerce_cooking_skill(body.cooking_skill)
    prefs = RecipePrefs(
        servings=coerce_servings(body.servings),
        meal_slots=slots,
        allergies=body.allergies or "",
        meal_styles=list(body.meal_styles or []),
        owned_seasonings=_merge_owned_seasonings(body),
        staple_type=body.staple_type or "指定なし",
        cooking_time=cooking_time,
        cooking_skill=cooking_skill,
        daily_calorie_limit=body.daily_calorie_limit,
        past_feedback=_feedback_payload(body),
    )

    inventory_df = _ingredients_to_df(ingredients)
    try:
        recipe = generate_recipe_from_inventory(
            inventory_df,
            api_key,
            genre=body.genre or "指定なし",
            cooking_time=cooking_time,
            free_request=body.free_request or "",
            selected_ids=selected_ids,
            prioritize_expiry=body.prioritize_expiry,
            nutrition_priority_ingredients=body.nutrition_priority_ingredients or [],
            meal_slots=slots,
            prefs=prefs,
        )
    except ApiQuotaExceeded as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except GeminiCallError:
        raise HTTPException(status_code=502, detail=AI_GENERIC_ERROR) from None
    except Exception:
        raise HTTPException(status_code=502, detail=AI_GENERIC_ERROR) from None

    recipe = apply_inventory_missing(recipe, inventory_df)
    return GenerateRecipeResponse.model_validate(_strip_recipe_radar(recipe))


@app.post(
    "/api/v1/analyze-nutrition",
    response_model=AnalyzeNutritionResponse,
    tags=["nutrition"],
)
def analyze_nutrition(body: AnalyzeNutritionRequest) -> AnalyzeNutritionResponse:
    """調理履歴から栄養バランス診断（レーダーチャート用 1〜5 を含む）。"""
    api_key, _source = get_configured_gemini_key()
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="Gemini API Key が未設定です。環境変数 GEMINI_API_KEY を設定してください。",
        )
    history = []
    for item in body.history or []:
        history.append(
            {
                "recipe_name": item.recipe_name,
                "ingredients": list(item.ingredients or []),
                "cooked_at": item.cooked_at,
                "source": item.source or "調理完了",
            }
        )
    if not history:
        raise HTTPException(status_code=400, detail="診断する調理履歴がありません。")
    profile = {
        "gender": body.profile.gender if body.profile else "",
        "age_group": body.profile.age_group if body.profile else "",
        "activity_level": body.profile.activity_level if body.profile else "",
    }
    try:
        result = analyze_nutrition_balance(
            history,
            api_key,
            profile=profile,
            meal_styles=list(body.meal_styles or []),
        )
    except ApiQuotaExceeded as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except GeminiCallError:
        raise HTTPException(status_code=502, detail=AI_GENERIC_ERROR) from None
    except Exception:
        raise HTTPException(status_code=502, detail=AI_GENERIC_ERROR) from None
    return AnalyzeNutritionResponse.model_validate(result)
