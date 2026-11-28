# -*- coding: utf-8 -*-
"""Smart Kitchen AI — 独立した v2 API。

現行の api/main.py・database.py・app_streamlit.py は import しない。
Flutter は本モジュールだけを呼べば、認証・在庫・食べた！・Gemini 献立/栄養/MBTI を使える。
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from typing import Any, Optional

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent
for _path in (_HERE, _ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

from ai_v2 import (
    AI_STUB_ENV,
    CALENDAR_GENRES,
    CALENDAR_MOODS,
    MAX_CALENDAR_DAYS,
    GeminiCallError,
    analyze_nutrition_balance as generate_nutrition_analysis,
    generate_meal_calendar as generate_v2_calendar,
    generate_recipe_from_inventory as generate_v2_recipe,
)
from database_v2 import (
    RETURN_RESET_TOKEN_ENV,
    add_inventory_lot,
    add_recipe_favorite,
    attach_calendar_grocery_costs,
    classify_receipt_item,
    clamp_calendar_days,
    connect_v2,
    eat_prepared_meal,
    ensure_master_recipe,
    get_daily_nutrition,
    get_household_settings,
    get_recipe_detail,
    get_user_achievements,
    get_user_stats,
    init_v2_db,
    list_cooking_history,
    list_feedback_quick_comments,
    list_feedback_stamps,
    list_group_inventory_lots,
    list_group_purchases,
    list_household_options,
    list_prepared_meals,
    list_quick_staples,
    list_recipes_ranked,
    login_v2_user,
    nutrition_dashboard,
    process_receipt,
    quantity_to_grams,
    record_meal_eaten,
    record_recipe_mbti_stamp,
    register_v2_user_with_token,
    request_password_reset,
    reset_password_with_token,
    resolve_auth_token,
    resolve_user_id_header,
    save_prepared_meal,
    upsert_food_mbti,
    upsert_household_settings,
    upsert_v2_user_body,
)
from nickname_v2 import NICKNAME_BLOCKED_MESSAGE
from food_mbti import calculation_result_payload, diagnose_from_calculation_input

from api.schemas import (
    AnalyzeNutritionRequest,
    AnalyzeNutritionResponse,
    GenerateRecipeRequest,
    GenerateRecipeResponse,
    MBTICalculationRequest,
    MBTICalculationResponse,
)

_BEARER = HTTPBearer(auto_error=False)


class AuthRequest(BaseModel):
    username: str = Field(..., min_length=1)
    nickname: str = ""
    pin: str = ""
    pin_code: str = ""
    password: str = ""
    email: str = ""

    def pin_value(self) -> str:
        return str(self.pin or self.pin_code or self.password or "")


class CreateUserRequest(AuthRequest):
    pass


class EatMealRequest(BaseModel):
    username: str = ""
    recipe_name: str = Field(..., min_length=1)
    master_recipe_id: str = ""
    saved_recipe_id: Optional[int] = None
    slot: str = "dinner"
    source: str = "calendar"
    calories: float = 0
    protein_g: Optional[float] = None
    fat_g: Optional[float] = None
    carbohydrate_g: Optional[float] = None
    stamp: str = ""
    quick_comment: str = ""
    difficulty: str = ""
    meal_plan_slot_id: Optional[int] = None
    cooked_by_user_id: Optional[int] = None
    eater_user_ids: Optional[list[int]] = None
    food_waste_g: float = 0
    saved_yen: int = 0


class RecipeFeedbackRequest(EatMealRequest):
    """POST /api/v2/recipes/feedback 用。食べた！と同じ任意フィールドを受け取る。"""


class UserProfileRequest(BaseModel):
    username: str = ""
    nickname: str = ""
    gender: str = ""
    age: Optional[int] = None
    activity_level: str = ""
    height_cm: Optional[float] = None
    weight_kg: Optional[float] = None
    daily_calorie_target: Optional[int] = None
    force_auto_calorie: bool = False


class MbtiRequest(BaseModel):
    username: str = ""
    type_code: str = Field(..., min_length=1)


class HouseholdSettingsRequest(BaseModel):
    username: str = ""
    reduce_salt: bool = False
    high_protein: bool = False
    low_carb: bool = False
    kids_mild: bool = False
    locabo: Optional[bool] = None
    kids: Optional[bool] = None


class ForgotPasswordRequest(BaseModel):
    email: str = Field(..., min_length=3)


class ResetPasswordRequest(BaseModel):
    token: str = Field(..., min_length=1)
    pin: str = ""
    pin_code: str = ""
    password: str = ""

    def pin_value(self) -> str:
        return str(self.pin or self.pin_code or self.password or "")


class CalendarGenerateRequest(BaseModel):
    days: int = Field(MAX_CALENDAR_DAYS, ge=1, le=MAX_CALENDAR_DAYS)
    start_date: str = ""
    end_date: str = ""
    extra_budget: int = 2000
    free_request: str = Field("", description="任意の自由記述")
    genres: list[str] = Field(default_factory=list, description="和食・洋食などの選択タグ")
    moods: list[str] = Field(default_factory=list, description="ガッツリ・さっぱりなどの気分タグ")
    tags: list[str] = Field(default_factory=list)
    meal_slots: list[str] = Field(default_factory=lambda: ["breakfast", "lunch", "dinner"])
    meal_styles: list[str] = Field(default_factory=list)
    ingredients: list[dict] = Field(default_factory=list)


class InventoryAddRequest(BaseModel):
    name: str = ""
    quantity: float = 1
    unit: str = "個"
    price: int = 0
    category: str = ""
    staple_id: str = ""


class FavoriteRequest(BaseModel):
    username: str = ""


class MbtiStampRequest(BaseModel):
    username: str = ""
    stamp_type: str = Field(..., min_length=1)


class ReceiptLineRequest(BaseModel):
    name: str = Field(..., min_length=1)
    quantity: float = 1
    unit: str = ""
    price: int = 0
    category: str = ""
    kind: str = ""


class ReceiptRequest(BaseModel):
    username: str = ""
    items: list[ReceiptLineRequest] = Field(default_factory=list)
    ocr_text: str = ""
    store: str = ""


class PreparedMealRequest(BaseModel):
    recipe_name: str = Field(..., min_length=1)
    master_recipe_id: str = ""
    saved_recipe_id: Optional[int] = None
    servings: float = 4
    calories: float = 0
    protein_g: Optional[float] = None
    fat_g: Optional[float] = None
    carbohydrate_g: Optional[float] = None
    ingredients: list[dict] = Field(default_factory=list)
    notes: str = ""


class PreparedMealEatRequest(BaseModel):
    servings: float = 1
    eater_user_ids: Optional[list[int]] = None


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if hasattr(value, "keys") and callable(getattr(value, "keys")):
        try:
            return {str(key): _jsonable(value[key]) for key in value.keys()}
        except Exception:
            return str(value)
    return value


def _dump(body: Any) -> dict:
    if hasattr(body, "model_dump"):
        return body.model_dump()
    if hasattr(body, "dict"):
        return body.dict()
    return dict(body or {})


def _save_eaten(db_path: str, body: EatMealRequest, user_id: int) -> dict:
    with connect_v2(db_path) as conn:
        try:
            result = record_meal_eaten(
                conn,
                user_id=user_id,
                recipe_name=body.recipe_name,
                master_recipe_id=body.master_recipe_id or None,
                saved_recipe_id=body.saved_recipe_id,
                slot=body.slot,
                source=body.source,
                calories=body.calories,
                protein_g=body.protein_g,
                fat_g=body.fat_g,
                carbohydrate_g=body.carbohydrate_g,
                stamp=body.stamp,
                quick_comment=body.quick_comment,
                difficulty=body.difficulty,
                meal_plan_slot_id=body.meal_plan_slot_id,
                cooked_by_user_id=body.cooked_by_user_id,
                eater_user_ids=body.eater_user_ids,
                food_waste_g=body.food_waste_g,
                saved_yen=body.saved_yen,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        conn.commit()
        result["ok"] = True
        result["user_id"] = user_id
        return _jsonable(result)


def _auth_error(exc: ValueError, conflict: bool = False) -> HTTPException:
    status = 409 if conflict and "既に" in str(exc) else 400
    if "違います" in str(exc):
        status = 401
    return HTTPException(status_code=status, detail=str(exc))


def create_app(db_path: Optional[str] = None) -> FastAPI:
    path = init_v2_db(db_path)
    app = FastAPI(title="Smart Kitchen API v2", version="2.1.0")
    app.state.db_path = path
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_origin_regex=r".*",
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def current_user_id(
        credentials: Optional[HTTPAuthorizationCredentials] = Depends(_BEARER),
        authorization: Optional[str] = Header(default=None),
        x_user_id: Optional[str] = Header(default=None, alias="X-User-Id"),
    ) -> int:
        token = ""
        if credentials is not None:
            token = str(credentials.credentials or "").strip()
        if not token and authorization:
            raw = str(authorization).strip()
            if raw.lower().startswith("bearer "):
                token = raw[7:].strip()
            elif raw.startswith("sk2_"):
                token = raw
        with connect_v2(path) as conn:
            user_id = resolve_auth_token(conn, token) if token else None
            if user_id is None and x_user_id:
                user_id = resolve_user_id_header(conn, x_user_id)
            conn.commit()
        if user_id is None:
            raise HTTPException(status_code=401, detail="ログインが必要です")
        return int(user_id)

    @app.get("/health")
    def health():
        return {"ok": True, "service": "api_v2"}

    @app.post("/api/v2/auth/register")
    def auth_register(body: AuthRequest):
        try:
            with connect_v2(path) as conn:
                saved = register_v2_user_with_token(
                    conn,
                    body.username,
                    body.pin_value(),
                    email=body.email,
                    nickname=body.nickname,
                )
                conn.commit()
        except ValueError as exc:
            raise _auth_error(exc, conflict=True) from exc
        saved["ok"] = True
        return _jsonable(saved)

    @app.post("/api/v2/auth/forgot-password")
    def auth_forgot_password(body: ForgotPasswordRequest):
        try:
            with connect_v2(path) as conn:
                saved = request_password_reset(conn, body.email)
                conn.commit()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        saved["ok"] = True
        return _jsonable(saved)

    @app.post("/api/v2/auth/reset-password")
    def auth_reset_password(body: ResetPasswordRequest):
        try:
            with connect_v2(path) as conn:
                saved = reset_password_with_token(conn, body.token, body.pin_value())
                conn.commit()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        saved["ok"] = True
        return _jsonable(saved)

    @app.post("/api/v2/auth/login")
    def auth_login(body: AuthRequest):
        try:
            with connect_v2(path) as conn:
                saved = login_v2_user(conn, body.username, body.pin_value())
                conn.commit()
        except ValueError as exc:
            raise _auth_error(exc) from exc
        saved["ok"] = True
        return _jsonable(saved)

    @app.get("/api/v2/feedback/options")
    def feedback_options():
        with connect_v2(path) as conn:
            return {
                "ok": True,
                "stamps": list_feedback_stamps(conn),
                "quick_comments": list_feedback_quick_comments(conn),
            }

    @app.post("/api/v2/meals/eat")
    def eat_meal(body: EatMealRequest, user_id: int = Depends(current_user_id)):
        return _save_eaten(path, body, user_id)

    @app.post("/api/v2/recipes/feedback")
    def recipe_feedback(body: RecipeFeedbackRequest, user_id: int = Depends(current_user_id)):
        return _save_eaten(path, body, user_id)

    @app.get("/api/v2/history")
    def cooking_history(
        user_id: int = Depends(current_user_id),
        limit: int = Query(50, ge=1, le=200),
    ):
        with connect_v2(path) as conn:
            items = list_cooking_history(conn, user_id, limit=limit)
            conn.commit()
        return {"ok": True, "user_id": user_id, "items": _jsonable(items), "count": len(items)}

    @app.get("/api/v2/recipes")
    def list_recipes(user_id: int = Depends(current_user_id)):
        with connect_v2(path) as conn:
            payload = list_recipes_ranked(conn, user_id)
            conn.commit()
        payload["ok"] = True
        payload["user_id"] = user_id
        return _jsonable(payload)

    @app.get("/api/v2/recipes/{recipe_id}")
    def recipe_detail(recipe_id: str, user_id: int = Depends(current_user_id)):
        with connect_v2(path) as conn:
            item = get_recipe_detail(conn, recipe_id, user_id)
            conn.commit()
        if not item:
            raise HTTPException(status_code=404, detail="recipe not found")
        item["ok"] = True
        item["user_id"] = user_id
        return _jsonable(item)

    @app.post("/api/v2/recipes/{recipe_id}/favorite")
    def favorite_recipe(
        recipe_id: str,
        body: FavoriteRequest,
        user_id: int = Depends(current_user_id),
    ):
        del body
        with connect_v2(path) as conn:
            if not conn.execute(
                "SELECT id FROM v2_master_recipes WHERE id = ?",
                (recipe_id,),
            ).fetchone():
                raise HTTPException(status_code=404, detail="recipe not found")
            count = add_recipe_favorite(conn, user_id, recipe_id)
            conn.commit()
        return {
            "ok": True,
            "recipe_id": recipe_id,
            "favorite_count": count,
            "show_favorite_count": count >= 5,
        }

    @app.post("/api/v2/recipes/{recipe_id}/mbti-stamp")
    def mbti_stamp(
        recipe_id: str,
        body: MbtiStampRequest,
        user_id: int = Depends(current_user_id),
    ):
        with connect_v2(path) as conn:
            try:
                saved = record_recipe_mbti_stamp(
                    conn, user_id=user_id, recipe_id=recipe_id, stamp_type=body.stamp_type
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            conn.commit()
        return {"ok": True, "stamp": _jsonable(saved)}

    @app.post("/api/v2/users")
    def create_user(body: CreateUserRequest):
        try:
            with connect_v2(path) as conn:
                saved = register_v2_user_with_token(
                    conn,
                    body.username,
                    body.pin_value(),
                    email=body.email,
                    nickname=body.nickname,
                )
                conn.commit()
        except ValueError as exc:
            raise _auth_error(exc, conflict=True) from exc
        saved["ok"] = True
        return _jsonable(saved)

    @app.get("/api/v2/users/stats")
    def user_stats(user_id: int = Depends(current_user_id)):
        with connect_v2(path) as conn:
            stats = get_user_stats(conn, user_id)
            achievements = get_user_achievements(conn, user_id)
            daily = get_daily_nutrition(conn, user_id)
            conn.commit()
        return {
            "ok": True,
            "user_id": user_id,
            "stats": _jsonable(stats),
            "achievements": _jsonable(achievements),
            "daily_nutrition": _jsonable(daily),
        }

    @app.get("/api/v2/inventory")
    def get_inventory(
        user_id: int = Depends(current_user_id),
        include_consumed: bool = False,
    ):
        with connect_v2(path) as conn:
            lots = list_group_inventory_lots(conn, user_id, include_consumed=include_consumed)
            conn.commit()
        public_items = []
        for row in lots:
            item = dict(row)
            public_items.append(
                {
                    "id": item.get("id"),
                    "name": item.get("display_name") or item.get("name") or "",
                    "display_name": item.get("display_name") or item.get("name") or "",
                    "quantity": item.get("quantity"),
                    "unit": item.get("unit") or "",
                    "has_stock": item.get("has_stock"),
                    "expiry_date": item.get("expiry_date") or "",
                    "price": item.get("price") or 0,
                }
            )
        return {
            "ok": True,
            "user_id": user_id,
            "items": _jsonable(public_items),
            "count": len(public_items),
        }

    @app.get("/api/v2/inventory/quick-staples")
    def inventory_quick_staples(_user_id: int = Depends(current_user_id)):
        return {"ok": True, "items": list_quick_staples()}

    @app.post("/api/v2/inventory/items")
    def add_inventory_item(body: InventoryAddRequest, user_id: int = Depends(current_user_id)):
        name = str(body.name or "").strip()
        if body.staple_id:
            staple = next(
                (row for row in list_quick_staples() if row.get("id") == body.staple_id),
                None,
            )
            if not staple:
                raise HTTPException(status_code=400, detail="不明な定番食材です")
            name = staple.get("name") or name
        if not name:
            raise HTTPException(status_code=400, detail="食材名がありません")
        with connect_v2(path) as conn:
            lot = add_inventory_lot(
                conn,
                user_id,
                name,
                quantity=body.quantity,
                unit=body.unit,
                price=body.price,
            )
            conn.commit()
        return {"ok": True, "item": _jsonable(lot), "user_id": user_id}

    @app.get("/api/v2/purchases")
    def get_purchases(
        user_id: int = Depends(current_user_id),
        limit: int = Query(100, ge=1, le=500),
    ):
        with connect_v2(path) as conn:
            rows = list_group_purchases(conn, user_id, limit=limit)
            conn.commit()
        return {"ok": True, "user_id": user_id, "items": _jsonable(rows), "count": len(rows)}

    @app.post("/api/v2/inventory/receipt")
    def post_receipt(body: ReceiptRequest, user_id: int = Depends(current_user_id)):
        lines = [
            (item.model_dump() if hasattr(item, "model_dump") else item.dict())
            for item in (body.items or [])
        ]
        if not lines and str(body.ocr_text or "").strip():
            for raw in str(body.ocr_text).splitlines():
                name = raw.strip()
                if name:
                    lines.append({"name": name, "quantity": 1, "unit": "", "price": 0})
        if not lines:
            raise HTTPException(status_code=400, detail="レシートの品目がありません")
        with connect_v2(path) as conn:
            try:
                result = process_receipt(conn, user_id, lines)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            conn.commit()
        result["ok"] = True
        result["user_id"] = user_id
        result["store"] = body.store
        return _jsonable(result)

    @app.post("/api/v2/users/me")
    def update_me(body: UserProfileRequest, user_id: int = Depends(current_user_id)):
        with connect_v2(path) as conn:
            fields = {
                "nickname": body.nickname,
                "gender": body.gender,
                "age": body.age,
                "activity_level": body.activity_level,
                "height_cm": body.height_cm,
                "weight_kg": body.weight_kg,
                "force_auto_calorie": body.force_auto_calorie,
            }
            if body.daily_calorie_target is not None:
                fields["daily_calorie_target"] = body.daily_calorie_target
            saved = upsert_v2_user_body(conn, user_id, **fields)
            conn.commit()
        saved["ok"] = True
        saved["user_id"] = user_id
        return _jsonable(saved)

    @app.post("/api/v2/users/me/mbti")
    def update_mbti(body: MbtiRequest, user_id: int = Depends(current_user_id)):
        with connect_v2(path) as conn:
            code = upsert_food_mbti(conn, user_id, body.type_code)
            conn.commit()
        return {"ok": True, "user_id": user_id, "type_code": code}

    @app.get("/api/v2/household/options")
    def household_options():
        return {"ok": True, "options": list_household_options()}

    @app.get("/api/v2/household/settings")
    def get_household(user_id: int = Depends(current_user_id)):
        with connect_v2(path) as conn:
            saved = get_household_settings(conn, user_id)
            conn.commit()
        saved["ok"] = True
        saved["user_id"] = user_id
        return _jsonable(saved)

    @app.post("/api/v2/household/settings")
    def household_settings(
        body: HouseholdSettingsRequest,
        user_id: int = Depends(current_user_id),
    ):
        low_carb = body.low_carb if body.locabo is None else body.locabo
        kids_mild = body.kids_mild if body.kids is None else body.kids
        with connect_v2(path) as conn:
            saved = upsert_household_settings(
                conn,
                user_id,
                reduce_salt=body.reduce_salt,
                high_protein=body.high_protein,
                low_carb=low_carb,
                kids_mild=kids_mild,
            )
            conn.commit()
        saved["ok"] = True
        saved["user_id"] = user_id
        return _jsonable(saved)

    @app.get("/api/v2/nutrition/dashboard")
    def nutrition(user_id: int = Depends(current_user_id), days: int = Query(7)):
        with connect_v2(path) as conn:
            payload = nutrition_dashboard(conn, user_id, days=days)
            conn.commit()
        payload["ok"] = True
        payload["user_id"] = user_id
        return _jsonable(payload)

    def _run_recipe_generate(body: GenerateRecipeRequest, user_id: int):
        payload = _dump(body)
        with connect_v2(path) as conn:
            payload["household"] = get_household_settings(conn, user_id)
        try:
            recipe = generate_v2_recipe(payload)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except GeminiCallError:
            raise HTTPException(status_code=502, detail="AIの応答処理で一時的なエラーが発生しました。") from None
        return GenerateRecipeResponse.model_validate(recipe)

    def _run_nutrition_analyze(body: AnalyzeNutritionRequest):
        payload = _dump(body)
        try:
            result = generate_nutrition_analysis(payload)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except GeminiCallError:
            raise HTTPException(status_code=502, detail="AIの応答処理で一時的なエラーが発生しました。") from None
        return AnalyzeNutritionResponse.model_validate(result)

    def _run_mbti_calculate(body: MBTICalculationRequest, user_id: int):
        payload = _dump(body)
        prefs = payload.get("taste_preferences") or {}
        logs = payload.get("cooking_logs_summary") or {}
        result = diagnose_from_calculation_input(
            taste_preferences={
                "seasoning": prefs.get("seasoning") if isinstance(prefs, dict) else getattr(prefs, "seasoning", ""),
                "cooking_style": prefs.get("cooking_style") if isinstance(prefs, dict) else getattr(prefs, "cooking_style", ""),
                "health_priority": prefs.get("health_priority") if isinstance(prefs, dict) else getattr(prefs, "health_priority", ""),
                "adventure_level": prefs.get("adventure_level") if isinstance(prefs, dict) else getattr(prefs, "adventure_level", ""),
            },
            cooking_logs_summary={
                "total_cooked": logs.get("total_cooked") if isinstance(logs, dict) else getattr(logs, "total_cooked", 0),
                "quick_recipes_count": logs.get("quick_recipes_count") if isinstance(logs, dict) else getattr(logs, "quick_recipes_count", 0),
                "healthy_recipes_count": logs.get("healthy_recipes_count") if isinstance(logs, dict) else getattr(logs, "healthy_recipes_count", 0),
                "adventurous_recipes_count": logs.get("adventurous_recipes_count") if isinstance(logs, dict) else getattr(logs, "adventurous_recipes_count", 0),
            },
            favorites=list(payload.get("favorites") or []),
            user_id=str(user_id),
        )
        code = str(result.get("code") or "").strip().upper()
        if code:
            with connect_v2(path) as conn:
                upsert_food_mbti(conn, user_id, code)
                conn.commit()
        return MBTICalculationResponse.model_validate(calculation_result_payload(result))

    @app.get("/api/v2/calendar/limits")
    def calendar_limits():
        return {
            "ok": True,
            "max_days": MAX_CALENDAR_DAYS,
            "genres": list(CALENDAR_GENRES),
            "moods": list(CALENDAR_MOODS),
        }

    @app.post("/api/v2/calendar/generate")
    def generate_calendar(body: CalendarGenerateRequest, user_id: int = Depends(current_user_id)):
        try:
            days = clamp_calendar_days(body.days, body.start_date, body.end_date)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        payload = _dump(body)
        payload["days"] = days
        if not payload.get("ingredients"):
            with connect_v2(path) as conn:
                lots = list_group_inventory_lots(conn, user_id)
            payload["ingredients"] = [
                {
                    "name": row.get("display_name") or "",
                    "quantity": row.get("quantity"),
                    "unit": row.get("unit") or "",
                    "has_stock": True,
                }
                for row in lots
                if row.get("display_name")
            ]
        with connect_v2(path) as conn:
            payload["household"] = get_household_settings(conn, user_id)
        try:
            result = generate_v2_calendar(payload)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except GeminiCallError:
            raise HTTPException(status_code=502, detail="AIの応答処理で一時的なエラーが発生しました。") from None
        with connect_v2(path) as conn:
            result = attach_calendar_grocery_costs(conn, user_id, result)
            conn.commit()
        result["ok"] = True
        result["user_id"] = user_id
        result["max_days"] = MAX_CALENDAR_DAYS
        return _jsonable(result)

    @app.post("/api/v2/recipes/generate", response_model=GenerateRecipeResponse)
    def generate_recipe(body: GenerateRecipeRequest, user_id: int = Depends(current_user_id)):
        return _run_recipe_generate(body, user_id)

    @app.post("/api/v2/generate-recipe", response_model=GenerateRecipeResponse)
    def generate_recipe_alias(body: GenerateRecipeRequest, user_id: int = Depends(current_user_id)):
        return _run_recipe_generate(body, user_id)

    @app.post("/api/v2/recipes/leftover-rescue", response_model=GenerateRecipeResponse)
    def leftover_rescue(body: GenerateRecipeRequest, user_id: int = Depends(current_user_id)):
        data = _dump(body)
        data["leftover_rescue"] = True
        return _run_recipe_generate(GenerateRecipeRequest(**data), user_id)

    @app.get("/api/v2/prepared-meals")
    def prepared_meals(user_id: int = Depends(current_user_id)):
        with connect_v2(path) as conn:
            items = list_prepared_meals(conn, user_id)
            conn.commit()
        return {"ok": True, "items": _jsonable(items), "count": len(items)}

    @app.post("/api/v2/prepared-meals")
    def create_prepared_meal(body: PreparedMealRequest, user_id: int = Depends(current_user_id)):
        with connect_v2(path) as conn:
            try:
                saved = save_prepared_meal(
                    conn,
                    user_id,
                    recipe_name=body.recipe_name,
                    master_recipe_id=body.master_recipe_id,
                    saved_recipe_id=body.saved_recipe_id,
                    servings=body.servings,
                    calories=body.calories,
                    protein_g=body.protein_g,
                    fat_g=body.fat_g,
                    carbohydrate_g=body.carbohydrate_g,
                    ingredients=body.ingredients,
                    notes=body.notes,
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            conn.commit()
        saved["ok"] = True
        return _jsonable(saved)

    @app.post("/api/v2/prepared-meals/{meal_id}/eat")
    def eat_one_prepared_serving(
        meal_id: int,
        body: PreparedMealEatRequest,
        user_id: int = Depends(current_user_id),
    ):
        with connect_v2(path) as conn:
            try:
                saved = eat_prepared_meal(
                    conn,
                    user_id,
                    meal_id,
                    servings=body.servings,
                    eater_user_ids=body.eater_user_ids,
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            conn.commit()
        saved["ok"] = True
        return _jsonable(saved)

    @app.post("/api/v2/nutrition/analyze", response_model=AnalyzeNutritionResponse)
    def analyze_nutrition(body: AnalyzeNutritionRequest, _user_id: int = Depends(current_user_id)):
        return _run_nutrition_analyze(body)

    @app.post("/api/v2/analyze-nutrition", response_model=AnalyzeNutritionResponse)
    def analyze_nutrition_alias(body: AnalyzeNutritionRequest, _user_id: int = Depends(current_user_id)):
        return _run_nutrition_analyze(body)

    @app.post("/api/v2/mbti/calculate", response_model=MBTICalculationResponse)
    def calculate_mbti(body: MBTICalculationRequest, user_id: int = Depends(current_user_id)):
        return _run_mbti_calculate(body, user_id)

    @app.post("/api/v2/calculate-mbti", response_model=MBTICalculationResponse)
    def calculate_mbti_alias(body: MBTICalculationRequest, user_id: int = Depends(current_user_id)):
        return _run_mbti_calculate(body, user_id)

    return app


app = create_app()


TEST_PIN = "2468"


def _expect(ok: bool, name: str, detail: str = "") -> bool:
    passed_flag = bool(ok)
    mark = "OK" if passed_flag else "NG"
    extra = f" ({detail})" if detail else ""
    print(f"  [{mark}] {name}{extra}")
    return passed_flag


def _register_login(client: TestClient, username: str, pin: str = TEST_PIN):
    res = client.post("/api/v2/auth/register", json={"username": username, "pin": pin})
    if res.status_code == 409:
        res = client.post("/api/v2/auth/login", json={"username": username, "pin": pin})
    body = res.json() if res.status_code == 200 else {}
    token = body.get("token") or ""
    return {"Authorization": f"Bearer {token}"}, body, res


def run_self_tests() -> bool:
    tmp = tempfile.mkdtemp(prefix="sk_v2_api_")
    db_path = os.path.join(tmp, "smart_kitchen_v2.db")
    previous_stub = os.environ.get(AI_STUB_ENV)
    os.environ[AI_STUB_ENV] = "1"
    test_app = create_app(db_path)
    client = TestClient(test_app)
    passed = True
    accounts: dict[str, dict] = {}

    def account(name: str):
        if name not in accounts:
            headers, body, res = _register_login(client, name)
            accounts[name] = {"headers": headers, "res": res, **body}
        return accounts[name]

    def headers_for(name: str):
        return account(name)["headers"]

    print("api_v2 疎通テスト")
    print(f"  一時DB: {db_path}")

    try:
        health = client.get("/health")
        passed &= _expect(health.status_code == 200 and health.json().get("ok") is True, "GET /health")

        options = client.get("/api/v2/feedback/options")
        option_body = options.json() if options.status_code == 200 else {}
        stamp_labels = [row["label"] for row in option_body.get("stamps") or []]
        comment_labels = [row["label"] for row in option_body.get("quick_comments") or []]
        passed &= _expect(
            options.status_code == 200
            and "😋最高" in stamp_labels
            and "家族に大好評だった" in comment_labels,
            "GET /api/v2/feedback/options",
            f"stamps={len(stamp_labels)} comments={len(comment_labels)}",
        )

        with connect_v2(db_path) as conn:
            ensure_master_recipe(conn, "nikujaga", "肉じゃが", calories=480)
            ensure_master_recipe(conn, "curry", "カレー", calories=650)
            ensure_master_recipe(conn, "salad", "サラダ", calories=180)
            ensure_master_recipe(conn, "popular_bowl", "人気丼", calories=520)
            ensure_master_recipe(conn, "hidden_soup", "隠れスープ", calories=90)
            conn.commit()

        registered = account("v2_test_user")
        reg_body = registered
        passed &= _expect(
            int(reg_body.get("user_id") or 0) > 0
            and str(reg_body.get("token") or "").startswith("sk2_")
            and int(reg_body.get("group_id") or 0) > 0
            and reg_body.get("role") == "admin",
            "POST /api/v2/auth/register でユーザーと1人グループを作成しトークンを返す",
            f"user_id={reg_body.get('user_id')} group={reg_body.get('group_id')}",
        )

        login = client.post(
            "/api/v2/auth/login",
            json={"username": "v2_test_user", "pin": TEST_PIN},
        )
        login_body = login.json() if login.status_code == 200 else {}
        passed &= _expect(
            login.status_code == 200
            and login_body.get("ok") is True
            and str(login_body.get("token") or "").startswith("sk2_")
            and int(login_body.get("user_id") or 0) == int(reg_body.get("user_id") or 0),
            "POST /api/v2/auth/login でトークンを取得",
            f"HTTP {login.status_code}",
        )

        dup = client.post(
            "/api/v2/auth/register",
            json={"username": "v2_test_user", "pin": TEST_PIN},
        )
        passed &= _expect(dup.status_code == 409, "同じユーザー名の再登録は 409", f"HTTP {dup.status_code}")

        bad_login = client.post(
            "/api/v2/auth/login",
            json={"username": "v2_test_user", "pin": "0000"},
        )
        passed &= _expect(bad_login.status_code == 401, "暗証キー違いのログインは 401", f"HTTP {bad_login.status_code}")

        unauth = client.post("/api/v2/meals/eat", json={"recipe_name": "肉じゃが"})
        passed &= _expect(unauth.status_code == 401, "トークンなしの食べた！は 401", f"HTTP {unauth.status_code}")

        eat = client.post(
            "/api/v2/meals/eat",
            headers=headers_for("v2_test_user"),
            json={
                "recipe_name": "肉じゃが",
                "master_recipe_id": "nikujaga",
                "slot": "dinner",
                "source": "calendar",
                "calories": 480,
                "stamp": "😋最高",
                "quick_comment": "家族に大好評だった",
                "difficulty": "簡単",
            },
        )
        eat_body = eat.json() if eat.status_code == 200 else {}
        stamp_ok = (
            eat.status_code == 200
            and eat_body.get("ok") is True
            and eat_body.get("stamp") == "😋最高"
            and eat_body.get("quick_comment") == "家族に大好評だった"
            and eat_body.get("difficulty") == "簡単"
            and float(eat_body.get("satisfaction_score") or 0) > 0
            and int((eat_body.get("taste_profile") or {}).get("feedback_count") or 0) >= 1
        )
        passed &= _expect(
            stamp_ok,
            "登録→ログインしたトークンで食べた！（スタンプ・定型コメント・難易度）",
            f"HTTP {eat.status_code}",
        )

        header_eat = client.post(
            "/api/v2/meals/eat",
            headers={"X-User-Id": str(reg_body.get("user_id"))},
            json={"recipe_name": "カレー", "slot": "lunch"},
        )
        passed &= _expect(
            header_eat.status_code == 200 and header_eat.json().get("ok") is True,
            "X-User-Id ヘッダーでも食べた！できる",
            f"HTTP {header_eat.status_code}",
        )

        history = client.get("/api/v2/history", headers=headers_for("v2_test_user"))
        hist_body = history.json() if history.status_code == 200 else {}
        hist_names = [row.get("recipe_name") for row in hist_body.get("items") or []]
        passed &= _expect(
            history.status_code == 200 and "肉じゃが" in hist_names,
            "GET /api/v2/history に食べた！が残る",
            f"HTTP {history.status_code} count={hist_body.get('count')}",
        )

        no_stamp = client.post(
            "/api/v2/meals/eat",
            headers=headers_for("v2_test_user"),
            json={"recipe_name": "カレー", "slot": "lunch"},
        )
        passed &= _expect(
            no_stamp.status_code == 200 and no_stamp.json().get("ok") is True,
            "スタンプなしの食べた！も 200 OK",
            f"HTTP {no_stamp.status_code}",
        )

        bad = client.post(
            "/api/v2/meals/eat",
            headers=headers_for("v2_test_user"),
            json={"recipe_name": "肉じゃが", "stamp": "未登録スタンプ"},
        )
        passed &= _expect(bad.status_code == 400, "未登録スタンプは 400", f"HTTP {bad.status_code}")

        auto = client.post(
            "/api/v2/users/me",
            headers=headers_for("v2_cal_user"),
            json={"gender": "男性", "age": 30, "activity_level": "普通"},
        )
        auto_body = auto.json() if auto.status_code == 200 else {}
        auto_target = int(auto_body.get("daily_calorie_target") or 0)
        passed &= _expect(
            auto.status_code == 200 and auto_target == int(auto_body.get("tdee_auto") or 0) and auto_target > 1500,
            "TDEE を daily_calorie_target に自動代入",
            f"HTTP {auto.status_code} target={auto_target}",
        )

        manual = client.post(
            "/api/v2/users/me",
            headers=headers_for("v2_cal_user"),
            json={
                "gender": "男性",
                "age": 30,
                "activity_level": "高い",
                "daily_calorie_target": 1800,
            },
        )
        manual_body = manual.json() if manual.status_code == 200 else {}
        passed &= _expect(
            manual.status_code == 200
            and int(manual_body.get("daily_calorie_target") or 0) == 1800
            and int(manual_body.get("calorie_target_is_manual") or 0) == 1
            and int(manual_body.get("tdee_auto") or 0) != 1800,
            "手動カロリー上限は自動TDEEで上書きしない",
            f"manual={manual_body.get('daily_calorie_target')} auto={manual_body.get('tdee_auto')}",
        )

        keep = client.post(
            "/api/v2/users/me",
            headers=headers_for("v2_cal_user"),
            json={"gender": "男性", "age": 40, "activity_level": "高い"},
        )
        keep_body = keep.json() if keep.status_code == 200 else {}
        passed &= _expect(
            keep.status_code == 200 and int(keep_body.get("daily_calorie_target") or 0) == 1800,
            "再更新でも手動カロリーを保持",
            f"target={keep_body.get('daily_calorie_target')}",
        )

        dash = client.get("/api/v2/nutrition/dashboard", headers=headers_for("v2_test_user"), params={"days": 7})
        dash_body = dash.json() if dash.status_code == 200 else {}
        trend = dash_body.get("calorie_trend") or []
        passed &= _expect(
            dash.status_code == 200
            and isinstance(dash_body.get("comprehensive_score"), int)
            and 0 <= int(dash_body.get("comprehensive_score") or -1) <= 100
            and len(trend) == 7
            and all("date" in row and "calories" in row for row in trend),
            "GET /api/v2/nutrition/dashboard の総合スコアとカロリー推移",
            f"HTTP {dash.status_code} score={dash_body.get('comprehensive_score')} days={len(trend)}",
        )

        household = client.post(
            "/api/v2/household/settings",
            headers=headers_for("v2_test_user"),
            json={"reduce_salt": True, "high_protein": True},
        )
        passed &= _expect(household.status_code == 200, "世帯カスタム保存", f"HTTP {household.status_code}")

        detail = client.get("/api/v2/recipes/nikujaga", headers=headers_for("v2_test_user"))
        detail_body = detail.json() if detail.status_code == 200 else {}
        advice = " ".join(detail_body.get("household_advice") or [])
        passed &= _expect(
            detail.status_code == 200 and "醤油" in advice and "半分" in advice,
            "レシピ詳細に世帯アドバイスを含める",
            f"HTTP {detail.status_code} advice={advice[:60]}",
        )

        client.post("/api/v2/users/me/mbti", headers=headers_for("viewer_entj"), json={"type_code": "ENTJ"})
        for name in ("peer_a", "peer_b"):
            client.post("/api/v2/users/me/mbti", headers=headers_for(name), json={"type_code": "ENTJ"})
            client.post(
                "/api/v2/recipes/curry/mbti-stamp",
                headers=headers_for(name),
                json={"stamp_type": "best"},
            )
            client.post("/api/v2/recipes/curry/favorite", headers=headers_for(name), json={})
        client.post("/api/v2/users/me/mbti", headers=headers_for("peer_infp"), json={"type_code": "INFP"})
        client.post(
            "/api/v2/recipes/salad/mbti-stamp",
            headers=headers_for("peer_infp"),
            json={"stamp_type": "best"},
        )

        ranked = client.get("/api/v2/recipes", headers=headers_for("viewer_entj"))
        ranked_body = ranked.json() if ranked.status_code == 200 else {}
        names = [row.get("id") for row in ranked_body.get("recipes") or []]
        curry = next((row for row in ranked_body.get("recipes") or [] if row.get("id") == "curry"), None)
        salad = next((row for row in ranked_body.get("recipes") or [] if row.get("id") == "salad"), None)
        passed &= _expect(
            ranked.status_code == 200
            and curry is not None
            and salad is not None
            and names.index("curry") < names.index("salad")
            and curry.get("mbti_recommend_badge") == "あなたと同じ【ENTJ】のユーザーから人気！"
            and not salad.get("mbti_recommend_badge"),
            "同じMBTIのスタンプ・お気に入りを上位表示",
            f"HTTP {ranked.status_code} order={names[:4]}",
        )

        for index in range(6):
            client.post(
                "/api/v2/recipes/popular_bowl/favorite",
                headers=headers_for(f"fan_{index}"),
                json={},
            )
        client.post("/api/v2/recipes/hidden_soup/favorite", headers=headers_for("fan_0"), json={})
        client.post("/api/v2/recipes/hidden_soup/favorite", headers=headers_for("fan_1"), json={})

        listed = client.get("/api/v2/recipes", headers=headers_for("viewer_entj"))
        listed_body = listed.json() if listed.status_code == 200 else {}
        popular = next((row for row in listed_body.get("recipes") or [] if row.get("id") == "popular_bowl"), None)
        hidden = next((row for row in listed_body.get("recipes") or [] if row.get("id") == "hidden_soup"), None)
        popular_detail = client.get("/api/v2/recipes/popular_bowl", headers=headers_for("viewer_entj"))
        hidden_detail = client.get("/api/v2/recipes/hidden_soup", headers=headers_for("viewer_entj"))
        popular_d = popular_detail.json() if popular_detail.status_code == 200 else {}
        hidden_d = hidden_detail.json() if hidden_detail.status_code == 200 else {}
        passed &= _expect(
            listed.status_code == 200
            and popular_detail.status_code == 200
            and hidden_detail.status_code == 200
            and popular is not None
            and hidden is not None
            and popular.get("show_favorite_count") is True
            and int(popular.get("favorite_count") or 0) >= 5
            and hidden.get("show_favorite_count") is False
            and int(hidden.get("favorite_count") or 0) < 5
            and popular_d.get("show_favorite_count") is True
            and hidden_d.get("show_favorite_count") is False,
            "お気に入り数5件未満は非表示フラグ、5件以上は表示",
            f"popular={popular.get('favorite_count') if popular else None} hidden={hidden.get('favorite_count') if hidden else None}",
        )

        user_a = account("cook_user_a")
        user_b = account("eater_user_b")
        a_id = int(user_a.get("user_id") or 0)
        b_id = int(user_b.get("user_id") or 0)
        passed &= _expect(
            a_id > 0
            and b_id > 0
            and a_id != b_id
            and user_a.get("role") == "admin"
            and user_b.get("role") == "admin"
            and int(user_a.get("group_id") or 0) > 0
            and int(user_b.get("group_id") or 0) > 0
            and int(user_a.get("group_id") or 0) != int(user_b.get("group_id") or 0),
            "登録時に1人グループを admin として自動作成",
            f"A={a_id}/{user_a.get('group_id')} B={b_id}/{user_b.get('group_id')}",
        )

        split_eat = client.post(
            "/api/v2/meals/eat",
            headers=headers_for("cook_user_a"),
            json={
                "recipe_name": "肉じゃが",
                "master_recipe_id": "nikujaga",
                "slot": "dinner",
                "source": "calendar",
                "calories": 500,
                "protein_g": 28,
                "fat_g": 18,
                "carbohydrate_g": 52,
                "cooked_by_user_id": a_id,
                "eater_user_ids": [a_id, b_id],
                "food_waste_g": 120,
                "saved_yen": 380,
            },
        )
        split_body = split_eat.json() if split_eat.status_code == 200 else {}
        cook_stats = split_body.get("cook_stats") or {}
        eater_stats = {
            int(row.get("user_id") or 0): row
            for row in (split_body.get("eater_stats") or [])
        }
        a_eat = eater_stats.get(a_id) or {}
        b_eat = eater_stats.get(b_id) or {}
        a_daily = a_eat.get("daily_nutrition") or {}
        b_daily = b_eat.get("daily_nutrition") or {}
        a_stats_res = client.get("/api/v2/users/stats", headers=headers_for("cook_user_a"))
        b_stats_res = client.get("/api/v2/users/stats", headers=headers_for("eater_user_b"))
        a_stats_body = a_stats_res.json() if a_stats_res.status_code == 200 else {}
        b_stats_body = b_stats_res.json() if b_stats_res.status_code == 200 else {}
        a_saved = a_stats_body.get("stats") or {}
        b_saved = b_stats_body.get("stats") or {}
        a_day = a_stats_body.get("daily_nutrition") or {}
        b_day = b_stats_body.get("daily_nutrition") or {}
        eater_count = 0
        cooked_by = None
        if split_eat.status_code == 200:
            with connect_v2(db_path) as conn:
                cooked_by = conn.execute(
                    "SELECT cooked_by_user_id FROM v2_cooking_logs WHERE id = ?",
                    (split_body.get("cooking_log_id"),),
                ).fetchone()
                eater_count = conn.execute(
                    "SELECT COUNT(*) FROM v2_meal_eaters WHERE cooking_log_id = ?",
                    (split_body.get("cooking_log_id"),),
                ).fetchone()[0]
        split_ok = (
            split_eat.status_code == 200
            and split_body.get("ok") is True
            and int(split_body.get("cooked_by_user_id") or 0) == a_id
            and set(split_body.get("eater_user_ids") or []) == {a_id, b_id}
            and int(cook_stats.get("cook_badge_count") or 0) == 1
            and float(cook_stats.get("food_waste_g") or 0) == 120
            and int(cook_stats.get("saved_yen") or 0) == 380
            and int(a_eat.get("nutrition_badge_count") or 0) == 1
            and int(b_eat.get("nutrition_badge_count") or 0) == 1
            and float(a_daily.get("calories") or 0) == 500
            and float(b_daily.get("calories") or 0) == 500
            and a_stats_res.status_code == 200
            and b_stats_res.status_code == 200
            and int(a_saved.get("cook_badge_count") or 0) == 1
            and int(b_saved.get("cook_badge_count") or 0) == 0
            and float(b_saved.get("food_waste_g") or 0) == 0
            and int(b_saved.get("saved_yen") or 0) == 0
            and int(a_saved.get("nutrition_badge_count") or 0) == 1
            and int(b_saved.get("nutrition_badge_count") or 0) == 1
            and float(a_day.get("calories") or 0) == 500
            and float(b_day.get("calories") or 0) == 500
            and cooked_by is not None
            and int(cooked_by[0]) == a_id
            and int(eater_count) == 2
        )
        passed &= _expect(
            split_ok,
            "ユーザーAが調理しユーザーAとBが食べた実績分配",
            f"HTTP {split_eat.status_code} cook={cook_stats.get('cook_badge_count')} "
            f"A_nut={a_eat.get('nutrition_badge_count')} B_nut={b_eat.get('nutrition_badge_count')} "
            f"B_cook={b_saved.get('cook_badge_count')} eaters={eater_count}",
        )

        passed &= _expect(
            classify_receipt_item("トイレットペーパー") == "日用品"
            and classify_receipt_item("ポテトチップス") == "嗜好品"
            and classify_receipt_item("醤油") == "食材"
            and classify_receipt_item("玉ねぎ") == "食材"
            and classify_receipt_item("牛乳") == "食材"
            and classify_receipt_item("料理酒") == "食材",
            "レシート品目の自動仕分け（日用品/嗜好品/食材）",
        )

        seed_soy = client.post(
            "/api/v2/inventory/receipt",
            headers=headers_for("receipt_user"),
            json={"items": [{"name": "醤油", "quantity": 1, "unit": "本", "price": 250}]},
        )
        seed_body = seed_soy.json() if seed_soy.status_code == 200 else {}
        passed &= _expect(
            seed_soy.status_code == 200 and seed_body.get("ok") is True,
            "既存の醤油在庫を先に登録",
            f"HTTP {seed_soy.status_code}",
        )

        dummy = client.post(
            "/api/v2/inventory/receipt",
            headers=headers_for("receipt_user"),
            json={
                "store": "テストスーパー",
                "items": [
                    {"name": "トイレットペーパー", "quantity": 1, "unit": "袋", "price": 298},
                    {"name": "ポテトチップス", "quantity": 1, "unit": "袋", "price": 148},
                    {"name": "醤油", "quantity": 2, "unit": "本", "price": 380},
                    {"name": "玉ねぎ", "quantity": 3, "unit": "個", "price": 129},
                ],
            },
        )
        dummy_body = dummy.json() if dummy.status_code == 200 else {}
        dummy_items = dummy_body.get("items") or []
        by_name = {row.get("normalized_name") or row.get("name"): row for row in dummy_items}
        inv_res = client.get("/api/v2/inventory", headers=headers_for("receipt_user"))
        inv_body = inv_res.json() if inv_res.status_code == 200 else {}
        inv_names = [row.get("display_name") for row in inv_body.get("items") or []]
        soy_lot = next((row for row in inv_body.get("items") or [] if row.get("display_name") == "醤油"), None)
        onion_lot = next((row for row in inv_body.get("items") or [] if row.get("display_name") == "玉ねぎ"), None)
        buy_res = client.get("/api/v2/purchases", headers=headers_for("receipt_user"))
        buy_body = buy_res.json() if buy_res.status_code == 200 else {}
        buy_names = [row.get("display_name") for row in buy_body.get("items") or []]
        ach_res = client.get("/api/v2/users/stats", headers=headers_for("receipt_user"))
        ach_body = ach_res.json() if ach_res.status_code == 200 else {}
        achievements = ach_body.get("achievements") or {}
        stats_after = ach_body.get("stats") or {}
        consumed_res = client.get(
            "/api/v2/inventory",
            headers=headers_for("receipt_user"),
            params={"include_consumed": True},
        )
        consumed_body = consumed_res.json() if consumed_res.status_code == 200 else {}
        old_soy = [
            row
            for row in consumed_body.get("items") or []
            if row.get("display_name") == "醤油" and int(row.get("has_stock") or 0) == 0
        ]
        expected_grams = quantity_to_grams(1, "本", "醤油")
        receipt_ok = (
            dummy.status_code == 200
            and dummy_body.get("ok") is True
            and (by_name.get("トイレットペーパー") or {}).get("action") == "skipped"
            and (by_name.get("ポテトチップス") or {}).get("action") == "purchase_only"
            and (by_name.get("醤油") or {}).get("action") == "replaced"
            and (by_name.get("玉ねぎ") or {}).get("action") == "added"
            and "トイレットペーパー" not in inv_names
            and "ポテトチップス" not in inv_names
            and "トイレットペーパー" not in buy_names
            and "ポテトチップス" in buy_names
            and "醤油" in buy_names
            and "玉ねぎ" in buy_names
            and soy_lot is not None
            and float(soy_lot.get("quantity") or 0) == 2
            and onion_lot is not None
            and float(onion_lot.get("quantity") or 0) == 3
            and old_soy
            and float(achievements.get("used_up_g") or 0) == expected_grams
            and int(achievements.get("used_up_yen") or 0) == 250
            and float(achievements.get("food_waste_saved_g") or 0) == expected_grams
            and int(achievements.get("food_waste_saved_yen") or 0) == 250
            and float(stats_after.get("food_waste_g") or 0) == expected_grams
            and int(stats_after.get("saved_yen") or 0) == 250
            and int(stats_after.get("cook_badge_count") or 0) == 0
        )
        passed &= _expect(
            receipt_ok,
            "ダミーレシートの仕分け・醤油の上書きと使い切り実績",
            f"HTTP {dummy.status_code} inv={inv_names} buy={buy_names} "
            f"used_g={achievements.get('used_up_g')} used_yen={achievements.get('used_up_yen')}",
        )

        share_detail = client.get("/api/v2/recipes/curry", headers=headers_for("viewer_entj"))
        share_body = share_detail.json() if share_detail.status_code == 200 else {}
        share_text = str(share_body.get("share_text") or "")
        passed &= _expect(
            share_detail.status_code == 200
            and "share_text" in share_body
            and "share_url" in share_body
            and "【ENTJ】のユーザーに人気！" in share_text
            and str(share_body.get("share_url") or "").endswith("/recipes/curry"),
            "レシピ詳細に SNS 共有文と URL を含める",
            f"HTTP {share_detail.status_code} text={share_text[:40]}",
        )

        gen = client.post(
            "/api/v2/recipes/generate",
            headers=headers_for("v2_test_user"),
            json={
                "ingredients": [
                    {"name": "玉ねぎ", "quantity": 1, "unit": "個", "has_stock": True},
                    {"name": "豚こま", "quantity": 200, "unit": "g", "has_stock": True},
                ],
                "genre": "和食",
                "meal_slots": ["主菜", "副菜"],
            },
        )
        gen_body = gen.json() if gen.status_code == 200 else {}
        passed &= _expect(
            gen.status_code == 200 and bool(str(gen_body.get("recipe_name") or "")),
            "POST /api/v2/recipes/generate で献立生成（スタブ）",
            f"HTTP {gen.status_code} name={gen_body.get('recipe_name')}",
        )

        nut = client.post(
            "/api/v2/nutrition/analyze",
            headers=headers_for("v2_test_user"),
            json={
                "history": [{"recipe_name": "肉じゃが", "ingredients": ["じゃがいも", "牛肉"]}],
                "profile": {"gender": "男性", "age_group": "30代", "activity_level": "普通"},
            },
        )
        nut_body = nut.json() if nut.status_code == 200 else {}
        passed &= _expect(
            nut.status_code == 200
            and isinstance(nut_body.get("score"), int)
            and isinstance((nut_body.get("nutrition_analysis") or {}).get("protein"), int),
            "POST /api/v2/nutrition/analyze で栄養診断（スタブ）",
            f"HTTP {nut.status_code} score={nut_body.get('score')}",
        )

        mbti = client.post(
            "/api/v2/mbti/calculate",
            headers=headers_for("v2_test_user"),
            json={
                "taste_preferences": {
                    "seasoning": "コク旨・甘め",
                    "cooking_style": "爆速・手軽",
                    "health_priority": "ヘルスケア",
                    "adventure_level": "定番",
                },
                "cooking_logs_summary": {
                    "total_cooked": 8,
                    "quick_recipes_count": 5,
                    "healthy_recipes_count": 4,
                    "adventurous_recipes_count": 1,
                },
                "favorites": ["hamburger", "ginger-pork"],
            },
        )
        mbti_body = mbti.json() if mbti.status_code == 200 else {}
        passed &= _expect(
            mbti.status_code == 200 and len(str(mbti_body.get("code") or "")) == 4,
            "POST /api/v2/mbti/calculate で食のMBTIを計算",
            f"HTTP {mbti.status_code} code={mbti_body.get('code')}",
        )

        limits = client.get("/api/v2/calendar/limits")
        limits_body = limits.json() if limits.status_code == 200 else {}
        passed &= _expect(
            limits.status_code == 200
            and int(limits_body.get("max_days") or 0) == 5
            and "和食" in (limits_body.get("genres") or [])
            and "ガッツリ" in (limits_body.get("moods") or []),
            "献立カレンダーの上限日数は5日、ジャンルと気分タグを返す",
            f"max_days={limits_body.get('max_days')} genres={limits_body.get('genres')}",
        )
        too_long = client.post(
            "/api/v2/calendar/generate",
            headers=headers_for("v2_test_user"),
            json={"days": 6, "start_date": "2026-11-12"},
        )
        passed &= _expect(
            too_long.status_code in (400, 422),
            "6日の献立生成は拒否する",
            f"HTTP {too_long.status_code}",
        )
        cal = client.post(
            "/api/v2/calendar/generate",
            headers=headers_for("v2_test_user"),
            json={
                "days": 5,
                "start_date": "2026-11-12",
                "meal_styles": ["糖質オフ（ロカボ）"],
                "genres": ["和食"],
                "moods": ["ガッツリ"],
                "free_request": "",
            },
        )
        cal_body = cal.json() if cal.status_code == 200 else {}
        extra_total = int(cal_body.get("extra_total") or 0)
        lunch_name = ((cal_body.get("days_plan") or [{}])[0].get("lunch") or {}).get("recipe_name")
        dinner_name = ((cal_body.get("days_plan") or [{}])[0].get("dinner") or {}).get("recipe_name")
        passed &= _expect(
            cal.status_code == 200
            and int(cal_body.get("days") or 0) == 5
            and len(cal_body.get("days_plan") or []) == 5
            and lunch_name == dinner_name == "肉じゃが"
            and extra_total > 0
            and extra_total < 800,
            "5日の献立生成。同じ肉じゃがの買い足しは重複しない",
            f"HTTP {cal.status_code} extra_total={extra_total} lunch={lunch_name}",
        )

        hh = client.post(
            "/api/v2/household/settings",
            headers=headers_for("v2_test_user"),
            json={
                "reduce_salt": True,
                "high_protein": True,
                "low_carb": True,
                "kids_mild": True,
            },
        )
        hh_body = hh.json() if hh.status_code == 200 else {}
        hh_advice = " ".join(hh_body.get("household_advice") or [])
        codes = [row.get("code") for row in (hh_body.get("options") or [])]
        passed &= _expect(
            hh.status_code == 200
            and hh_body.get("low_carb") is True
            and hh_body.get("kids_mild") is True
            and "糖質オフ" in hh_advice
            and "子供向け" in hh_advice
            and "low_carb" in codes
            and "kids_mild" in codes,
            "世帯カスタムに糖質オフと子供向けを保存",
            f"HTTP {hh.status_code} advice={hh_advice[:40]}",
        )

        staples = client.get(
            "/api/v2/inventory/quick-staples",
            headers=headers_for("v2_test_user"),
        )
        staple_body = staples.json() if staples.status_code == 200 else {}
        staple_names = [row.get("name") for row in staple_body.get("items") or []]
        passed &= _expect(
            staples.status_code == 200
            and "トマト" not in staple_names
            and "きゅうり" not in staple_names
            and "ひき肉（牛・豚・鶏）" in staple_names
            and "しょうが" in staple_names,
            "クイック追加からトマト・きゅうりを外し、ひき肉・しょうがを入れる",
            f"names={staple_names}",
        )
        minced = client.post(
            "/api/v2/inventory/items",
            headers=headers_for("v2_test_user"),
            json={"staple_id": "minced_meat", "quantity": 300, "unit": "g"},
        )
        minced_body = minced.json() if minced.status_code == 200 else {}
        passed &= _expect(
            minced.status_code == 200
            and (minced_body.get("item") or {}).get("display_name") == "ひき肉（牛・豚・鶏）",
            "ひき肉は1ボタンのまま分割せず在庫登録",
            f"HTTP {minced.status_code} name={(minced_body.get('item') or {}).get('display_name')}",
        )

        os.environ[RETURN_RESET_TOKEN_ENV] = "1"
        mail_user = "reset_mail_user"
        client.post(
            "/api/v2/auth/register",
            json={"username": mail_user, "pin": TEST_PIN, "email": "reset@example.com"},
        )
        forgot = client.post(
            "/api/v2/auth/forgot-password",
            json={"email": "reset@example.com"},
        )
        forgot_body = forgot.json() if forgot.status_code == 200 else {}
        reset_token = str(forgot_body.get("reset_token") or "")
        passed &= _expect(
            forgot.status_code == 200 and reset_token.startswith("skrst_"),
            "暗証キー再設定メールの枠（トークン発行）",
            f"HTTP {forgot.status_code}",
        )
        reset = client.post(
            "/api/v2/auth/reset-password",
            json={"token": reset_token, "pin": "1357"},
        )
        reset_body = reset.json() if reset.status_code == 200 else {}
        new_login = client.post(
            "/api/v2/auth/login",
            json={"username": mail_user, "pin": "1357"},
        )
        passed &= _expect(
            reset.status_code == 200
            and str(reset_body.get("token") or "").startswith("sk2_")
            and new_login.status_code == 200,
            "再設定トークンで新しい暗証キーに更新できる",
            f"HTTP {reset.status_code}/{new_login.status_code}",
        )
        os.environ.pop(RETURN_RESET_TOKEN_ENV, None)

        blocked = client.post(
            "/api/v2/auth/register",
            json={"username": "うんこ太郎", "pin": TEST_PIN},
        )
        blocked_detail = ""
        if blocked.status_code >= 400:
            blocked_detail = str((blocked.json() or {}).get("detail") or "")
        passed &= _expect(
            blocked.status_code == 400 and blocked_detail == NICKNAME_BLOCKED_MESSAGE,
            "不適切なニックネームは400で拒否する",
            f"HTTP {blocked.status_code} detail={blocked_detail}",
        )

        prep_headers, _, _ = _register_login(client, "prep_user")
        client.post(
            "/api/v2/inventory/items",
            headers=prep_headers,
            json={"name": "玉ねぎ", "quantity": 3, "unit": "個"},
        )
        prepared = client.post(
            "/api/v2/prepared-meals",
            headers=prep_headers,
            json={"recipe_name": "肉じゃが", "master_recipe_id": "nikujaga", "servings": 4},
        )
        prepared_body = prepared.json() if prepared.status_code == 200 else {}
        meal_id = prepared_body.get("id")
        inv_after = client.get("/api/v2/inventory", headers=prep_headers)
        inv_after_body = inv_after.json() if inv_after.status_code == 200 else {}
        onion_after = next(
            (
                row
                for row in (inv_after_body.get("items") or [])
                if row.get("display_name") == "玉ねぎ" and int(row.get("has_stock") or 0) == 1
            ),
            None,
        )
        onion_qty = float((onion_after or {}).get("quantity") or 0)
        passed &= _expect(
            prepared.status_code == 200
            and float(prepared_body.get("servings_left") or 0) == 4
            and onion_qty <= 2,
            "作り置き保存で生鮮在庫を消費し料理在庫を4食分作る",
            f"HTTP {prepared.status_code} onion_qty={onion_qty} meal={prepared_body}",
        )
        eat = client.post(
            f"/api/v2/prepared-meals/{meal_id}/eat",
            headers=prep_headers,
            json={"servings": 1},
        )
        eat_body = eat.json() if eat.status_code == 200 else {}
        meals = client.get("/api/v2/prepared-meals", headers=prep_headers)
        meals_body = meals.json() if meals.status_code == 200 else {}
        left = (meals_body.get("items") or [{}])[0].get("servings_left") if meals_body.get("items") else None
        hist = client.get("/api/v2/history", headers=prep_headers)
        hist_body = hist.json() if hist.status_code == 200 else {}
        passed &= _expect(
            eat.status_code == 200
            and float(left or 0) == 3
            and int(hist_body.get("count") or 0) >= 1,
            "料理在庫から1食分食べると残数が減り栄養履歴に残る",
            f"HTTP {eat.status_code} left={left} hist={hist_body.get('count')}",
        )

        leftover = client.post(
            "/api/v2/recipes/leftover-rescue",
            headers=headers_for("v2_test_user"),
            json={
                "ingredients": [
                    {"name": "鶏もも", "quantity": 1, "unit": "枚", "priority": True},
                    {"name": "玉ねぎ", "quantity": 1, "unit": "個"},
                    {"name": "にんじん", "quantity": 1, "unit": "個"},
                    {"name": "豆腐", "quantity": 1, "unit": "丁"},
                ],
                "leftover_rescue": True,
                "meal_styles": ["子供向け（マイルド）"],
            },
        )
        leftover_body = leftover.json() if leftover.status_code == 200 else {}
        leftover_slots = [row.get("slot") for row in (leftover_body.get("dishes") or [])]
        passed &= _expect(
            leftover.status_code == 200
            and "主菜" in leftover_slots
            and "副菜" in leftover_slots
            and len(leftover_body.get("dishes") or []) >= 2,
            "残り物レスキューは主菜と副菜に分けて返す",
            f"HTTP {leftover.status_code} slots={leftover_slots}",
        )

        client.post(
            "/api/v2/household/settings",
            headers=headers_for("v2_test_user"),
            json={"kids_mild": True, "high_protein": True},
        )
        mapo = client.get("/api/v2/recipes/mapo-tofu", headers=headers_for("v2_test_user"))
        mapo_body = mapo.json() if mapo.status_code == 200 else {}
        mapo_advice = " ".join(mapo_body.get("household_advice") or [])
        passed &= _expect(
            mapo.status_code == 200 and "豆板醤" in mapo_advice,
            "世帯カスタムのアドバイスはレシピ材料に即している",
            f"HTTP {mapo.status_code} advice={mapo_advice[:80]}",
        )
    finally:
        if previous_stub is None:
            os.environ.pop(AI_STUB_ENV, None)
        else:
            os.environ[AI_STUB_ENV] = previous_stub

    return passed


if __name__ == "__main__":
    print("Smart Kitchen API v2")
    print("  現行 api/main.py は起動しません。")
    ok = run_self_tests()
    if not ok:
        print("失敗: 疎通テストが通りませんでした。")
        sys.exit(1)
    print(
        "\nOK: 認証トークン・食べた！・履歴・TDEE・栄養・MBTI推薦・お気に入り・"
        "グループ分配・レシート仕分け・在庫上書き・SNS共有・Gemini統合を確認しました。"
    )
    print("  サーバー起動例: uvicorn api_v2:app --app-dir streamlit_app --port 8002")
