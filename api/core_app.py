# -*- coding: utf-8 -*-
"""Flutter 向け FastAPI コア。uvicorn api.core_app:app --port 8002"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from datetime import date
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware

from .db import get_conn, get_session
from .models import SCHEMA_VERSION, strip_timer_fields
from .schemas import (
    coerce_cooking_skill,
    AuthGuestRequest,
    AuthLoginRequest,
    AuthRegisterRequest,
    AuthTokenOut,
    CalendarGenerateIn,
    CalendarSlotUpdateIn,
    CookMemoIn,
    CreateInviteResponse,
    DeviceTokenIn,
    DeviceTokenOut,
    EatMealRequest,
    EatMealResponse,
    FeedbackIn,
    GenerateCoreRecipeRequest,
    HouseholdSettingsIn,
    HouseholdSettingsOut,
    InventoryLotIn,
    InventoryLotOut,
    JoinFamilyRequest,
    JoinFamilyResponse,
    PaginatedCookingHistory,
    PaginatedPurchaseHistory,
    PreparedMealIn,
    PreparedMealOut,
    ProfileUpdateIn,
    Recipe,
    RecipeRecommendationsOut,
    RecipeSet,
    ShoppingItemIn,
    ShoppingItemOut,
    UnitPriceJudgeOut,
    UserMeOut,
)
from .services import auth as auth_svc
from .services import devices as devices_svc
from .services import eat as eat_svc
from .services import family as family_svc
from .services import history as history_svc
from .services import household as household_svc
from .services import inventory as inventory_svc
from .services import pricing as pricing_svc
from .services import calendar as calendar_svc
from .services import recipes as recipe_svc
from .services import recommend as recommend_svc
from .services.ai_adapter import generate_unified_menu, select_calendar_from_catalog
from .services.common import as_dict, now_iso, today_iso
from .services.idempotency import execute_idempotent, fingerprint_payload, resolve_key


@asynccontextmanager
async def lifespan(_app: FastAPI):
    with get_conn() as conn:
        recipe_svc.seed_master_recipes(conn)
    yield


app = FastAPI(
    title="Smart Kitchen Core API",
    version=f"2.{SCHEMA_VERSION}.0",
    description="Flutter 用確定 API。調理タイマーデータは持ちません。",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Idempotent-Replay"],
)


def _token_out(user: dict) -> AuthTokenOut:
    return AuthTokenOut(
        token=user["token"],
        user_id=int(user["id"]),
        username=user["username"],
        display_name=auth_svc.public_name(user),
        is_anonymous=bool(user.get("is_anonymous")),
        family_group_id=user.get("family_group_id"),
    )


def _lot_out(row: dict) -> InventoryLotOut:
    return InventoryLotOut(
        id=int(row["id"]),
        group_id=int(row["group_id"]),
        name=row["name"],
        quantity=row.get("quantity"),
        unit=row.get("unit") or "",
        category=row.get("category") or "",
        expiry_date=row.get("expiry_date") or "",
        origin=row.get("origin") or "",
        unit_price=row.get("unit_price"),
        purchase_price=int(row.get("purchase_price") or 0),
        has_stock=bool(row.get("has_stock")),
        is_active=bool(row.get("is_active", True)),
        created_at=row.get("created_at") or "",
        price_band=row.get("price_band") or "unknown",
        price_reason=row.get("price_reason") or "",
    )


@app.get("/health")
def health():
    return {
        "ok": True,
        "service": "smart-kitchen-core",
        "schema_version": SCHEMA_VERSION,
        "timer_fields": False,
        "db": os.environ.get("SMART_KITCHEN_API_DB_PATH") or str(__import__("api.db", fromlist=["DEFAULT_DB_PATH"]).DEFAULT_DB_PATH),
    }


@app.post("/api/auth/guest", response_model=AuthTokenOut)
@app.post("/api/v2/auth/guest", response_model=AuthTokenOut, include_in_schema=False)
def auth_guest(body: AuthGuestRequest):
    with get_conn() as conn:
        return _token_out(auth_svc.create_guest(conn, body.device_id, body.display_name))


@app.post("/api/auth/register", response_model=AuthTokenOut)
@app.post("/api/v2/auth/register", response_model=AuthTokenOut, include_in_schema=False)
def auth_register(body: AuthRegisterRequest):
    with get_conn() as conn:
        return _token_out(auth_svc.register_user(conn, body.display_name, body.password, body.device_id))


@app.post("/api/auth/login", response_model=AuthTokenOut)
@app.post("/api/v2/auth/login", response_model=AuthTokenOut, include_in_schema=False)
def auth_login(body: AuthLoginRequest):
    with get_conn() as conn:
        return _token_out(auth_svc.login_user(conn, body.display_name, body.password))


def _me_payload(conn, user: dict) -> UserMeOut:
    uid = int(user["id"])
    gid = user.get("family_group_id")
    profile = conn.execute("SELECT * FROM user_profiles WHERE user_id = ?", (uid,)).fetchone()
    stats = conn.execute("SELECT * FROM user_stats WHERE user_id = ?", (uid,)).fetchone()
    mbti = conn.execute("SELECT type_code FROM food_mbti WHERE user_id = ?", (uid,)).fetchone()
    role = auth_svc.member_role(conn, int(gid), uid) if gid else ""
    return UserMeOut(
        id=uid,
        username=user["username"],
        display_name=auth_svc.public_name(user),
        image_url=user.get("image_url") or "",
        is_anonymous=bool(user.get("is_anonymous")),
        family_group_id=gid,
        group_role=role or "admin",
        cook_badge_count=int(stats["cook_badge_count"] if stats else 0),
        nutrition_badge_count=int(stats["nutrition_badge_count"] if stats else 0),
        mbti_code=(mbti["type_code"] if mbti else "") or "",
        monthly_food_budget=int(profile["monthly_food_budget"] if profile else 20000),
        default_servings=int(profile["default_servings"] if profile else 2),
        gender=(profile["gender"] if profile else "") or "",
        age_group=(profile["age_group"] if profile else "") or "",
        activity_level=(profile["activity_level"] if profile else "") or "",
        cooking_skill=(profile["cooking_skill"] if profile else "普通") or "普通",
    )


@app.get("/api/users/me", response_model=UserMeOut)
@app.get("/api/v2/users/me", response_model=UserMeOut, include_in_schema=False)
def users_me(user: dict = Depends(auth_svc.require_user)):
    with get_conn() as conn:
        fresh = auth_svc.get_user_by_id(conn, int(user["id"]))
        return _me_payload(conn, fresh)


@app.patch("/api/users/me", response_model=UserMeOut)
def users_me_update(body: ProfileUpdateIn, user: dict = Depends(auth_svc.require_user)):
    with get_conn() as conn:
        uid = int(user["id"])
        if body.display_name:
            auth_svc.update_display_name(conn, uid, body.display_name)
        conn.execute(
            "UPDATE users SET image_url = CASE WHEN ? != '' THEN ? ELSE image_url END, updated_at = ? WHERE id = ?",
            (body.image_url, body.image_url, now_iso(), uid),
        )
        existing = conn.execute("SELECT * FROM user_profiles WHERE user_id = ?", (uid,)).fetchone()
        skill = (
            coerce_cooking_skill(body.cooking_skill)
            if body.cooking_skill
            else ((existing["cooking_skill"] if existing else "") or "普通")
        )
        monthly = body.monthly_food_budget
        if monthly is None:
            monthly = int(existing["monthly_food_budget"]) if existing else 20000
        servings = body.default_servings
        if servings is None:
            servings = int(existing["default_servings"]) if existing else 2
        daily = body.daily_calorie_limit
        if daily is None and existing:
            daily = existing["daily_calorie_limit"]
        conn.execute(
            "INSERT INTO user_profiles (user_id, gender, age_group, activity_level, cooking_skill, "
            "daily_calorie_limit, monthly_food_budget, default_servings, updated_at) VALUES (?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET "
            "gender=CASE WHEN excluded.gender != '' THEN excluded.gender ELSE user_profiles.gender END, "
            "age_group=CASE WHEN excluded.age_group != '' THEN excluded.age_group ELSE user_profiles.age_group END, "
            "activity_level=CASE WHEN excluded.activity_level != '' THEN excluded.activity_level ELSE user_profiles.activity_level END, "
            "cooking_skill=excluded.cooking_skill, "
            "daily_calorie_limit=COALESCE(excluded.daily_calorie_limit, user_profiles.daily_calorie_limit), "
            "monthly_food_budget=excluded.monthly_food_budget, "
            "default_servings=excluded.default_servings, "
            "updated_at=excluded.updated_at",
            (
                uid,
                body.gender,
                body.age_group,
                body.activity_level,
                skill,
                daily,
                monthly,
                servings,
                now_iso(),
            ),
        )
        fresh = auth_svc.get_user_by_id(conn, uid)
        return _me_payload(conn, fresh)


@app.put("/api/users/me/devices", response_model=DeviceTokenOut)
def register_device(body: DeviceTokenIn, user: dict = Depends(auth_svc.require_user)):
    with get_conn() as conn:
        return devices_svc.upsert_device(conn, int(user["id"]), body)


@app.get("/api/users/me/devices", response_model=list[DeviceTokenOut])
def list_my_devices(user: dict = Depends(auth_svc.require_user)):
    with get_conn() as conn:
        return devices_svc.list_devices(conn, int(user["id"]))


@app.post("/api/groups/invites", response_model=CreateInviteResponse)
def create_invite(user: dict = Depends(auth_svc.require_user)):
    with get_conn() as conn:
        gid = auth_svc.require_group_id(user)
        return family_svc.create_invite(conn, gid, int(user["id"]))


@app.post("/api/users/join_family", response_model=JoinFamilyResponse)
@app.post("/api/v2/users/join_family", response_model=JoinFamilyResponse, include_in_schema=False)
def join_family(
    body: JoinFamilyRequest,
    response: Response,
    user: dict = Depends(auth_svc.require_user),
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
):
    key = resolve_key(idempotency_key, "")
    with get_conn() as conn:
        fresh = auth_svc.get_user_by_id(conn, int(user["id"]))

        def _run():
            return JoinFamilyResponse(**family_svc.join_family(conn, fresh, body.invite_token))

        payload, replayed = execute_idempotent(
            conn,
            int(user["id"]),
            "POST /api/users/join_family",
            key,
            fingerprint_payload(body),
            _run,
        )
        if replayed:
            response.headers["Idempotent-Replay"] = "true"
            return payload if isinstance(payload, JoinFamilyResponse) else JoinFamilyResponse(**payload)
        return payload


@app.get("/api/household", response_model=HouseholdSettingsOut)
def household_get(user: dict = Depends(auth_svc.require_user)):
    with get_conn() as conn:
        return household_svc.get_settings(conn, auth_svc.require_group_id(user))


@app.put("/api/household", response_model=HouseholdSettingsOut)
def household_put(body: HouseholdSettingsIn, user: dict = Depends(auth_svc.require_user)):
    with get_conn() as conn:
        return household_svc.save_settings(conn, auth_svc.require_group_id(user), body)


@app.get("/api/inventory", response_model=list[InventoryLotOut])
def inventory_list(user: dict = Depends(auth_svc.require_user)):
    with get_conn() as conn:
        return [_lot_out(row) for row in inventory_svc.list_lots(conn, auth_svc.require_group_id(user))]


@app.post("/api/inventory", response_model=InventoryLotOut)
def inventory_add(
    body: InventoryLotIn,
    response: Response,
    user: dict = Depends(auth_svc.require_user),
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
):
    key = resolve_key(idempotency_key, "")
    with get_conn() as conn:
        gid = auth_svc.require_group_id(user)

        def _run():
            row = inventory_svc.add_lot(conn, gid, body, int(user["id"]))
            judged = pricing_svc.judge_unit_price(conn, gid, body.name, body.unit, body.origin, body.unit_price)
            row["price_band"] = judged["band"]
            row["price_reason"] = judged["reason"]
            return _lot_out(row)

        payload, replayed = execute_idempotent(
            conn,
            int(user["id"]),
            "POST /api/inventory",
            key,
            fingerprint_payload(body),
            _run,
        )
        if replayed:
            response.headers["Idempotent-Replay"] = "true"
            return payload if isinstance(payload, InventoryLotOut) else InventoryLotOut(**payload)
        return payload


@app.post("/api/inventory/judge-price", response_model=UnitPriceJudgeOut)
def judge_price(
    name: str,
    unit: str = "",
    origin: str = "",
    unit_price: Optional[float] = None,
    user: dict = Depends(auth_svc.require_user),
):
    with get_conn() as conn:
        judged = pricing_svc.judge_unit_price(
            conn, auth_svc.require_group_id(user), name, unit, origin, unit_price
        )
        return UnitPriceJudgeOut(**judged)


@app.get("/api/shopping", response_model=list[ShoppingItemOut])
@app.get("/api/v2/shopping", response_model=list[ShoppingItemOut], include_in_schema=False)
def shopping_list(user: dict = Depends(auth_svc.require_user)):
    with get_conn() as conn:
        gid = auth_svc.require_group_id(user)
        rows = conn.execute(
            "SELECT * FROM shopping_items WHERE group_id = ? AND is_active = 1 ORDER BY is_bought, name",
            (gid,),
        ).fetchall()
        return [
            ShoppingItemOut(
                id=int(r["id"]),
                group_id=int(r["group_id"]),
                name=r["name"],
                quantity=r["quantity"],
                unit=r["unit"] or "",
                aisle=r["aisle"] or "",
                added_reason=r["added_reason"] or "",
                is_bought=bool(r["is_bought"]),
            )
            for r in rows
        ]


@app.post("/api/shopping", response_model=ShoppingItemOut)
def shopping_add(body: ShoppingItemIn, user: dict = Depends(auth_svc.require_user)):
    with get_conn() as conn:
        gid = auth_svc.require_group_id(user)
        cur = conn.execute(
            "INSERT INTO shopping_items (group_id, name, quantity, unit, aisle, added_reason, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (gid, body.name, body.quantity, body.unit, body.aisle, body.added_reason, now_iso()),
        )
        row = conn.execute("SELECT * FROM shopping_items WHERE id = ?", (cur.lastrowid,)).fetchone()
        return ShoppingItemOut(
            id=int(row["id"]),
            group_id=gid,
            name=row["name"],
            quantity=row["quantity"],
            unit=row["unit"] or "",
            aisle=row["aisle"] or "",
            added_reason=row["added_reason"] or "",
            is_bought=False,
        )


@app.get("/api/recipes", response_model=list[Recipe])
def recipes_list(
    source: Optional[str] = None,
    q: Optional[str] = Query(None, description="レシピ名・読み仮名・別名・メイン食材の部分一致"),
    user: dict = Depends(auth_svc.require_user),
):
    with get_conn() as conn:
        recipe_svc.seed_master_recipes(conn)
        return recipe_svc.list_recipes(conn, source, q=q)


@app.get("/api/recipes/{recipe_id}", response_model=Recipe)
def recipes_get(recipe_id: str, user: dict = Depends(auth_svc.require_user)):
    with get_conn() as conn:
        recipe_svc.seed_master_recipes(conn)
        recipe = recipe_svc.load_recipe(conn, recipe_id)
        if not recipe:
            raise HTTPException(status_code=404, detail="レシピが見つかりません")
        return recipe_svc.enrich_recipe_detail(conn, recipe, user)


@app.get("/api/recipes/{recipe_id}/recommendations", response_model=RecipeRecommendationsOut)
def recipes_recommendations(recipe_id: str, user: dict = Depends(auth_svc.require_user)):
    with get_conn() as conn:
        recipe_svc.seed_master_recipes(conn)
        recipe = recipe_svc.load_recipe(conn, recipe_id)
        if not recipe:
            raise HTTPException(status_code=404, detail="レシピが見つかりません")
        catalog = recipe_svc.list_recipes(conn)
        return recommend_svc.recommend_for_recipe(recipe, catalog)


@app.post("/api/recipes/generate", response_model=RecipeSet)
def recipes_generate(body: GenerateCoreRecipeRequest, user: dict = Depends(auth_svc.require_user)):
    with get_conn() as conn:
        menu = generate_unified_menu(conn, auth_svc.require_group_id(user), body.model_dump())
        return menu


@app.post("/api/recipes/normalize", response_model=Recipe)
def recipes_normalize(body: dict):
    return recipe_svc.recipe_from_payload(strip_timer_fields(body), source=str(body.get("source") or "ai"))


@app.post("/api/meals/eat", response_model=EatMealResponse)
@app.post("/api/v2/meals/eat", response_model=EatMealResponse, include_in_schema=False)
def meals_eat(
    body: EatMealRequest,
    response: Response,
    user: dict = Depends(auth_svc.require_user),
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
):
    """食べた！連打対策。同じ Idempotency-Key は 24 時間以内なら在庫減算せず前回結果を返す。"""
    key = resolve_key(idempotency_key, body.idempotency_key)
    with get_conn() as conn:
        fresh = auth_svc.get_user_by_id(conn, int(user["id"]))

        def _run():
            return EatMealResponse(**eat_svc.eat_meal(conn, fresh, body))

        payload, replayed = execute_idempotent(
            conn,
            int(user["id"]),
            "POST /api/meals/eat",
            key,
            fingerprint_payload(body),
            _run,
        )
        if replayed:
            response.headers["Idempotent-Replay"] = "true"
            return payload if isinstance(payload, EatMealResponse) else EatMealResponse(**payload)
        return payload


@app.patch("/api/cooking-logs/{log_id}/memo")
def cooking_memo(log_id: int, body: CookMemoIn, user: dict = Depends(auth_svc.require_user)):
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM cooking_logs WHERE id = ?", (log_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="調理記録がありません")
        if int(row["user_id"] or 0) != int(user["id"]) and int(row["group_id"] or 0) != int(user.get("family_group_id") or 0):
            raise HTTPException(status_code=403, detail="このメモは編集できません")
        conn.execute("UPDATE cooking_logs SET memo = ? WHERE id = ?", (body.memo, log_id))
        return {"id": log_id, "memo": body.memo}


def _assert_can_read_user_history(conn, viewer: dict, target_user_id: int) -> None:
    if int(viewer["id"]) == int(target_user_id):
        return
    other = auth_svc.get_user_by_id(conn, int(target_user_id))
    if not viewer.get("family_group_id") or other.get("family_group_id") != viewer.get("family_group_id"):
        raise HTTPException(status_code=403, detail="この調理履歴は閲覧できません")


@app.get("/api/users/{user_id}/cooking_history", response_model=PaginatedCookingHistory)
def cooking_history(
    user_id: int,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: dict = Depends(auth_svc.require_user),
):
    with get_conn() as conn:
        _assert_can_read_user_history(conn, user, user_id)
    with get_session() as session:
        return history_svc.list_cooking_history(session, user_id, limit, offset)


@app.get("/api/family/{family_id}/shopping_history", response_model=PaginatedPurchaseHistory)
def shopping_history(
    family_id: int,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: dict = Depends(auth_svc.require_user),
):
    gid = auth_svc.require_group_id(user)
    if int(family_id) != gid:
        raise HTTPException(status_code=403, detail="この購入履歴は閲覧できません")
    with get_session() as session:
        return history_svc.list_shopping_history(session, gid, limit, offset)


@app.get("/api/history", response_model=PaginatedCookingHistory)
def history(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: dict = Depends(auth_svc.require_user),
):
    return cooking_history(int(user["id"]), limit, offset, user)


@app.post("/api/feedback")
def feedback(body: FeedbackIn, user: dict = Depends(auth_svc.require_user)):
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO recipe_feedback (user_id, recipe_id, recipe_name, portion, taste_intensity, "
            "rating, difficulty, comment, cooking_log_id, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                int(user["id"]),
                body.recipe_id,
                body.recipe_name,
                body.portion,
                body.taste_intensity,
                body.rating,
                body.difficulty,
                body.comment,
                body.cooking_log_id,
                now_iso(),
            ),
        )
        if body.cooking_log_id:
            if body.difficulty:
                conn.execute(
                    "UPDATE cooking_logs SET difficulty = ? WHERE id = ?",
                    (body.difficulty, body.cooking_log_id),
                )
            if body.comment:
                conn.execute(
                    "UPDATE cooking_logs SET memo = ? WHERE id = ?",
                    (body.comment, body.cooking_log_id),
                )
        return {"ok": True}


@app.get("/api/nutrition/daily")
def nutrition_daily(day: Optional[str] = None, user: dict = Depends(auth_svc.require_user)):
    target = day or today_iso()
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM nutrition_logs WHERE user_id = ? AND log_date = ? ORDER BY id",
            (int(user["id"]), target),
        ).fetchall()
        totals = {
            "calories": 0.0,
            "protein_g": 0.0,
            "fat_g": 0.0,
            "carbohydrate_g": 0.0,
            "fiber_g": 0.0,
            "salt_g": 0.0,
        }
        items = []
        for row in rows:
            item = as_dict(row)
            items.append(item)
            for key in totals:
                totals[key] += float(item.get(key) or 0)
        return {"date": target, "totals": totals, "items": items}


@app.get("/api/mypage")
def mypage(user: dict = Depends(auth_svc.require_user)):
    with get_conn() as conn:
        fresh = auth_svc.get_user_by_id(conn, int(user["id"]))
        me = _me_payload(conn, fresh)
        logs = conn.execute(
            "SELECT id, recipe_name, cooked_at, memo, difficulty FROM cooking_logs "
            "WHERE user_id = ? ORDER BY cooked_at DESC LIMIT 20",
            (int(user["id"]),),
        ).fetchall()
        return {
            "profile": me.model_dump(),
            "recent_cooks": [as_dict(r) for r in logs],
            "household": household_svc.get_settings(conn, auth_svc.require_group_id(fresh)).model_dump(),
        }


@app.post("/api/prepared-meals", response_model=PreparedMealOut)
def prepared_add(body: PreparedMealIn, user: dict = Depends(auth_svc.require_user)):
    with get_conn() as conn:
        gid = auth_svc.require_group_id(user)
        recipe = recipe_svc.load_recipe(conn, body.recipe_id) if body.recipe_id else None
        if body.deduct_inventory and recipe:
            owned = household_svc.owned_seasoning_names(conn, gid)
            from .services.common import names_match

            for item in recipe_svc.required_items(recipe):
                if item.is_seasoning and any(names_match(item.name, owned_name) for owned_name in owned):
                    continue
                inventory_svc.deduct_ingredient(conn, gid, item.name, item.quantity, item.unit)
        now = now_iso()
        cur = conn.execute(
            "INSERT INTO prepared_meals (group_id, recipe_id, recipe_name, servings_total, servings_left, "
            "calories_per_serving, protein_g, fat_g, carbohydrate_g, has_stock, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,1,?,?)",
            (
                gid,
                body.recipe_id,
                body.recipe_name,
                body.servings_total,
                body.servings_total,
                body.calories_per_serving,
                body.protein_g,
                body.fat_g,
                body.carbohydrate_g,
                now,
                now,
            ),
        )
        row = conn.execute("SELECT * FROM prepared_meals WHERE id = ?", (cur.lastrowid,)).fetchone()
        return PreparedMealOut(
            id=int(row["id"]),
            group_id=gid,
            recipe_id=row["recipe_id"] or "",
            recipe_name=row["recipe_name"],
            servings_total=row["servings_total"],
            servings_left=row["servings_left"],
            calories_per_serving=row["calories_per_serving"] or 0,
            has_stock=True,
        )


@app.get("/api/prepared-meals", response_model=list[PreparedMealOut])
def prepared_list(user: dict = Depends(auth_svc.require_user)):
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM prepared_meals WHERE group_id = ? AND has_stock = 1 ORDER BY id DESC",
            (auth_svc.require_group_id(user),),
        ).fetchall()
        return [
            PreparedMealOut(
                id=int(r["id"]),
                group_id=int(r["group_id"]),
                recipe_id=r["recipe_id"] or "",
                recipe_name=r["recipe_name"],
                servings_total=r["servings_total"],
                servings_left=r["servings_left"],
                calories_per_serving=r["calories_per_serving"] or 0,
                has_stock=bool(r["has_stock"]),
            )
            for r in rows
        ]


def _calendar_payload(plan_id: int, days: int, rows: list[dict], reason: str = "") -> dict:
    serial = []
    for row in rows:
        recipe = row["recipe"]
        dumped = recipe.model_dump() if hasattr(recipe, "model_dump") else dict(recipe)
        dumped["recipe_name"] = dumped.get("name") or row.get("recipe_name") or ""
        serial.append(
            {
                "id": row.get("id"),
                "date": row["date"],
                "slot": row["slot"],
                "genre": row.get("genre") or "",
                "mood": row.get("mood") or "",
                "free_request": row.get("free_request") or "",
                "recipe": dumped,
                "recipe_name": dumped["recipe_name"],
            }
        )
    return {
        "plan_id": plan_id,
        "days": days,
        "slots": serial,
        "days_plan": calendar_svc.as_days_plan(rows),
        "combination_reason": reason or (rows[0].get("combination_reason") if rows else ""),
        "reason": reason or (rows[0].get("combination_reason") if rows else ""),
    }


@app.post("/api/calendar/generate")
def calendar_generate(body: CalendarGenerateIn, user: dict = Depends(auth_svc.require_user)):
    with get_conn() as conn:
        gid = auth_svc.require_group_id(user)
        recipe_svc.seed_master_recipes(conn)
        recipes = recipe_svc.list_recipes(conn, "master") or recipe_svc.list_recipes(conn)
        if not recipes:
            raise HTTPException(status_code=400, detail="定番レシピがありません")
        start = body.start_date or today_iso()
        start_date = date.fromisoformat(start)
        days = max(1, min(int(body.days or 5), 14))
        planned, reason = select_calendar_from_catalog(
            conn,
            gid,
            start_date,
            days,
            recipes,
            body.slots,
            extra={"servings": body.servings, "free_request": ""},
        )
        for row in planned:
            row["combination_reason"] = reason
        cur = conn.execute(
            "INSERT INTO meal_plans (group_id, start_date, days, created_at) VALUES (?,?,?,?)",
            (gid, start_date.isoformat(), days, now_iso()),
        )
        plan_id = int(cur.lastrowid)
        stored = []
        for row in planned:
            recipe = row["recipe"]
            inserted = conn.execute(
                "INSERT INTO meal_plan_slots (plan_id, day_date, slot, recipe_id, recipe_name, genre, mood, free_request) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (
                    plan_id,
                    row["date"],
                    row["slot"],
                    recipe.id,
                    recipe.name,
                    row.get("genre") or "",
                    row.get("mood") or "",
                    row.get("free_request") or "",
                ),
            )
            stored.append({**row, "id": int(inserted.lastrowid), "recipe_name": recipe.name})
        return _calendar_payload(plan_id, days, stored, reason)


@app.patch("/api/calendar/slots/{slot_id}")
def calendar_slot_update(
    slot_id: int,
    body: CalendarSlotUpdateIn,
    user: dict = Depends(auth_svc.require_user),
):
    with get_conn() as conn:
        gid = auth_svc.require_group_id(user)
        row = conn.execute(
            "SELECT s.*, p.group_id FROM meal_plan_slots s "
            "JOIN meal_plans p ON p.id = s.plan_id WHERE s.id = ?",
            (slot_id,),
        ).fetchone()
        if not row or int(row["group_id"]) != gid:
            raise HTTPException(status_code=404, detail="献立枠が見つかりません")
        recipe_svc.seed_master_recipes(conn)
        catalog = recipe_svc.list_recipes(conn, "master") or recipe_svc.list_recipes(conn)
        recipe = calendar_svc.pick_recipe(catalog, body.genre, body.mood, body.free_request, {row["recipe_id"] or ""})
        conn.execute(
            "UPDATE meal_plan_slots SET recipe_id = ?, recipe_name = ?, genre = ?, mood = ?, free_request = ? WHERE id = ?",
            (recipe.id, recipe.name, body.genre, body.mood, body.free_request, slot_id),
        )
        dumped = recipe.model_dump()
        dumped["recipe_name"] = recipe.name
        return {
            "id": slot_id,
            "date": row["day_date"],
            "slot": row["slot"],
            "genre": body.genre,
            "mood": body.mood,
            "free_request": body.free_request,
            "recipe": dumped,
            "recipe_name": recipe.name,
        }


@app.get("/api/expenses/monthly")
def expenses_monthly(month: Optional[str] = None, user: dict = Depends(auth_svc.require_user)):
    target = (month or today_iso())[:7]
    with get_conn() as conn:
        gid = auth_svc.require_group_id(user)
        rows = conn.execute(
            "SELECT origin, SUM(price) AS total, COUNT(*) AS n FROM purchases "
            "WHERE group_id = ? AND substr(purchased_at, 1, 7) = ? GROUP BY origin",
            (gid, target),
        ).fetchall()
        comparable = conn.execute(
            "SELECT SUM(price) AS total FROM purchases WHERE group_id = ? AND substr(purchased_at, 1, 7) = ? "
            "AND origin IN ('国産', '外国産')",
            (gid, target),
        ).fetchone()
        return {
            "month": target,
            "by_origin": [as_dict(r) for r in rows],
            "comparable_total": int(comparable["total"] or 0) if comparable else 0,
            "note": "産地未設定の購入は相場平均の分母に含めません",
        }


@app.get("/api/v2/inventory", include_in_schema=False)
def inventory_v2(user: dict = Depends(auth_svc.require_user)):
    return {"items": [row.model_dump() for row in inventory_list(user)]}


@app.post("/api/v2/inventory", include_in_schema=False)
def inventory_add_v2(
    body: InventoryLotIn,
    response: Response,
    user: dict = Depends(auth_svc.require_user),
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
):
    result = inventory_add(body, response, user, idempotency_key)
    return result.model_dump() if hasattr(result, "model_dump") else result


@app.get("/api/v2/recipes", include_in_schema=False)
def recipes_v2(
    source: Optional[str] = None,
    q: Optional[str] = None,
    user: dict = Depends(auth_svc.require_user),
):
    return {"recipes": [row.model_dump() for row in recipes_list(source=source, q=q, user=user)]}


@app.get("/api/v2/recipes/{recipe_id}", include_in_schema=False)
def recipe_detail_v2(recipe_id: str, user: dict = Depends(auth_svc.require_user)):
    recipe = recipes_get(recipe_id, user)
    recs = recipes_recommendations(recipe_id, user)
    data = recipe.model_dump()
    data["recommendations"] = [item.model_dump() for item in recs.items]
    data["missing_nutrients"] = recs.missing_nutrients
    return data


@app.get("/api/v2/recipes/{recipe_id}/recommendations", include_in_schema=False)
def recipe_recs_v2(recipe_id: str, user: dict = Depends(auth_svc.require_user)):
    return recipes_recommendations(recipe_id, user).model_dump()


@app.get("/api/v2/prepared-meals", include_in_schema=False)
def prepared_v2(user: dict = Depends(auth_svc.require_user)):
    return {"items": [row.model_dump() for row in prepared_list(user)]}


@app.post("/api/v2/prepared-meals", include_in_schema=False)
def prepared_add_v2(body: dict, user: dict = Depends(auth_svc.require_user)):
    payload = PreparedMealIn(
        recipe_id=str(body.get("recipe_id") or body.get("master_recipe_id") or ""),
        recipe_name=str(body.get("recipe_name") or "作り置き"),
        servings_total=float(body.get("servings_total") or body.get("servings") or 4),
        deduct_inventory=bool(body.get("deduct_inventory", True)),
    )
    return prepared_add(payload, user).model_dump()


@app.post("/api/v2/prepared-meals/{meal_id}/eat", include_in_schema=False)
def prepared_eat_v2(
    meal_id: int,
    response: Response,
    user: dict = Depends(auth_svc.require_user),
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
    body: Optional[EatMealRequest] = None,
):
    payload = body or EatMealRequest()
    payload.prepared_meal_id = meal_id
    if payload.servings is None:
        payload.servings = 1
    result = meals_eat(payload, response, user, idempotency_key)
    return result.model_dump() if hasattr(result, "model_dump") else result


@app.get("/api/v2/household", include_in_schema=False)
@app.get("/api/v2/household/settings", include_in_schema=False)
def household_v2(user: dict = Depends(auth_svc.require_user)):
    return household_get(user).model_dump()


@app.post("/api/v2/household/settings", include_in_schema=False)
@app.put("/api/v2/household", include_in_schema=False)
def household_save_v2(body: dict, user: dict = Depends(auth_svc.require_user)):
    payload = HouseholdSettingsIn(
        reduce_salt=bool(body.get("reduce_salt")),
        high_protein=bool(body.get("high_protein")),
        low_carb=bool(body.get("low_carb")),
        kids_mild=bool(body.get("kids_mild")),
        notes=str(body.get("notes") or ""),
        ng_codes=list(body.get("ng_codes") or []),
        owned_seasonings=list(body.get("owned_seasonings") or []),
    )
    return household_put(payload, user).model_dump()


@app.get("/api/v2/calendar/limits", include_in_schema=False)
def calendar_limits():
    return {"max_days": 14}


@app.post("/api/v2/calendar/generate", include_in_schema=False)
def calendar_v2(body: CalendarGenerateIn, user: dict = Depends(auth_svc.require_user)):
    return calendar_generate(body, user)


@app.patch("/api/v2/calendar/slots/{slot_id}", include_in_schema=False)
def calendar_slot_v2(slot_id: int, body: CalendarSlotUpdateIn, user: dict = Depends(auth_svc.require_user)):
    return calendar_slot_update(slot_id, body, user)


@app.post("/api/v2/users/me", include_in_schema=False)
def users_me_post_v2(body: ProfileUpdateIn, user: dict = Depends(auth_svc.require_user)):
    return users_me_update(body, user).model_dump()


@app.get("/api/v2/mypage", include_in_schema=False)
def mypage_v2(user: dict = Depends(auth_svc.require_user)):
    return mypage(user)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("api.core_app:app", host="0.0.0.0", port=int(os.environ.get("PORT") or 8002), reload=False)
