# -*- coding: utf-8 -*-
"""Smart Kitchen AI — Streamlit UI とセッション状態。"""
import base64
import functools
import hashlib
import html
import importlib
import inspect
import json
import math
import os
import re
import sys
import time
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

_APP_DIR = str(Path(__file__).resolve().parent)
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

import pandas as pd
import plotly.express as px
import streamlit as st
import streamlit.components.v1 as components
from PIL import Image

try:
    st.set_page_config(page_title="Smart Kitchen AI", page_icon="🥦", layout="wide")
except Exception:
    pass

from access_control import (
    DEMO_EXPIRATION_DATE,
    enforce_access_gate,
    get_admin_credentials,
    get_demo_expiration_datetime,
    is_admin_credentials,
    is_admin_username,
    is_maintenance_mode,
    set_demo_expiration_date,
    set_maintenance_mode,
)

enforce_access_gate()

from ai_services import (
    ACTIVITY_LEVEL_OPTIONS,
    AGE_GROUP_OPTIONS,
    ai_spinner,
    COOKING_SKILL_OPTIONS,
    COOKING_TIME_OPTIONS,
    DEFAULT_MEAL_SLOTS,
    LEFTOVER_MENU_SLOTS,
    DEFAULT_PROFILE_ACTIVITY,
    DEFAULT_PROFILE_AGE_GROUP,
    DEFAULT_PROFILE_GENDER,
    GEMINI_KEY_MISSING_MSG,
    GeminiCallError,
    GENDER_OPTIONS,
    MEAL_CALENDAR_SLOTS,
    MEAL_SLOT_EMOJI,
    MEAL_SLOT_OPTIONS,
    NUTRIENT_BOOST_SLOT_OPTIONS,
    RecipePrefs,
    SERVINGS_OPTIONS,
    STAPLE_TYPE_OPTIONS,
    WEEKDAY_JA,
    analyze_nutrition_balance,
    ask_cooking_question_with_ai,
    categorize_item_with_ai,
    generate_leftover_rescue_recipe,
    generate_nutrient_boost_recipe,
    generate_recipe_illustration,
    generate_recipe_from_inventory,
    get_configured_gemini_key,
    get_gemini_api_key,
    get_nutrition_reference,
    normalize_meal_calendar,
    normalize_meal_recipe,
    normalize_slot_list,
    parse_bulk_input_with_ai,
    parse_receipt_with_ai,
    prepare_image_for_ai,
    revise_meal_calendar_with_ai,
    revise_meal_recipe_with_ai,
    selected_meal_slots,
    selected_servings,
)
import ai_services as _ai_services_mod

_AI_EXPORT_NAMES = (
    "ACTIVITY_LEVEL_OPTIONS",
    "AGE_GROUP_OPTIONS",
    "ai_spinner",
    "COOKING_SKILL_OPTIONS",
    "COOKING_TIME_OPTIONS",
    "DEFAULT_MEAL_SLOTS",
    "LEFTOVER_MENU_SLOTS",
    "DEFAULT_PROFILE_ACTIVITY",
    "DEFAULT_PROFILE_AGE_GROUP",
    "DEFAULT_PROFILE_GENDER",
    "DIET_NG_ALIASES",
    "DIET_RESTRICTION_OPTIONS",
    "expand_ng_food_labels",
    "CALENDAR_REVISION_FAIL_MSG",
    "GEMINI_KEY_MISSING_MSG",
    "GeminiCallError",
    "GENDER_OPTIONS",
    "HEALTH_STYLE_OPTIONS",
    "HEALTH_STYLE_TO_MEAL_STYLE",
    "LIFE_STAGE_HINTS",
    "LIFE_STAGE_OPTIONS",
    "MEAL_CALENDAR_SLOTS",
    "MEAL_SLOT_EMOJI",
    "MEAL_SLOT_OPTIONS",
    "MEAL_STYLE_TO_HEALTH_STYLE",
    "NUTRIENT_BOOST_SLOT_OPTIONS",
    "PET_SHARE_OPTIONS",
    "PET_TOXIC_ALIASES",
    "RecipePrefs",
    "SERVINGS_OPTIONS",
    "STAPLE_TYPE_OPTIONS",
    "WEEKDAY_JA",
    "analyze_nutrition_balance",
    "ask_cooking_question_with_ai",
    "categorize_item_with_ai",
    "generate_leftover_rescue_recipe",
    "generate_nutrient_boost_recipe",
    "generate_recipe_illustration",
    "generate_recipe_from_inventory",
    "get_configured_gemini_key",
    "get_gemini_api_key",
    "get_nutrition_reference",
    "normalize_meal_calendar",
    "normalize_meal_recipe",
    "normalize_slot_list",
    "parse_bulk_input_with_ai",
    "parse_receipt_with_ai",
    "prepare_image_for_ai",
    "revise_meal_calendar_with_ai",
    "revise_meal_recipe_with_ai",
    "selected_meal_slots",
    "selected_servings",
)


def _bind_latest_ai_services():
    """Streamlit が古い ai_services を掴んでいるとき、新定数・新関数へ差し替える。"""
    global _ai_services_mod
    needs_reload = not hasattr(_ai_services_mod, "MEAL_STYLE_TO_HEALTH_STYLE")
    if not hasattr(_ai_services_mod, "expand_ng_food_labels"):
        needs_reload = True
    if not hasattr(_ai_services_mod, "leftover_arrange_system_instruction"):
        needs_reload = True
    if getattr(_ai_services_mod, "LEFTOVER_ARRANGE_PROMPT_VERSION", 0) < 4:
        needs_reload = True
    if getattr(_ai_services_mod, "MEAL_HARMONY_PROMPT_VERSION", 0) < 1:
        needs_reload = True
    if getattr(_ai_services_mod, "CALENDAR_MEAL_FIELDS_VERSION", 0) < 4:
        needs_reload = True
    if getattr(_ai_services_mod, "CALENDAR_REVISE_PROMPT_VERSION", 0) < 1:
        needs_reload = True
    if getattr(_ai_services_mod, "HOUSEHOLD_PREFS_VERSION", 0) < 5:
        needs_reload = True
    if needs_reload:
        _ai_services_mod = importlib.reload(_ai_services_mod)
    g = globals()
    for name in _AI_EXPORT_NAMES:
        if hasattr(_ai_services_mod, name):
            g[name] = getattr(_ai_services_mod, name)


_bind_latest_ai_services()
if "CALENDAR_REVISION_FAIL_MSG" not in globals():
    CALENDAR_REVISION_FAIL_MSG = (
        "リクエストの処理に失敗しました。もう一度お試しください。"
    )
from database import (
    BASIC_SEASONING_OPTIONS,
    CATEGORY_LIST,
    DEFAULT_OWNED_SEASONINGS,
    INVENTORY_UNIT_OPTIONS,
    SHOPPING_AISLE_ORDER,
    add_item,
    add_missing_ingredients_to_shopping,
    add_shopping_item,
    apply_cook_complete,
    clean_ingredient_name,
    count_unbought_shopping_items,
    delete_item,
    delete_purchase_history,
    delete_recipe,
    delete_shopping_item,
    delete_user_and_data,
    export_sqlite_bytes,
    format_missing_label,
    format_qty,
    get_current_month_spent,
    get_current_user_id,
    get_db_path,
    get_expiry_alert_items,
    get_frequent_purchase_names,
    get_inventory,
    get_or_create_user_id,
    get_purchase_history,
    guess_inventory_category,
    get_recent_cooking_history,
    get_recipes,
    get_shopping_list,
    init_db,
    is_owned_seasoning,
    list_all_users,
    load_user_profile,
    login_or_register_user,
    save_prepared_meal,
    list_prepared_meals,
    eat_prepared_meal,
    move_bought_shopping_items_to_inventory,
    names_match_ingredient,
    parse_expiry_date,
    parse_price,
    normalize_inventory_expiry,
    clear_unspecified_qty_placeholder_expiry,
    recalc_missing_against_inventory,
    save_recipe,
    save_user_profile,
    sanitize_ingredient_amount,
    sanitize_recipe_amounts,
    estimate_ingredient_price,
    shopping_row_estimated_price,
    normalize_unit,
    ORIGIN_FORM_CHOICES,
    apply_origin_to_parsed_item,
    format_name_with_origin,
    origin_form_choice,
    origin_from_form_choice,
    produce_origins_comparable,
    split_ingredient_origin,
    to_shopping_aisle,
    toggle_favorite,
    update_inventory_item,
    update_purchase_price,
    update_shopping_item,
    set_shopping_item_bought,
)

try:
    from database import ApiQuotaExceeded
except ImportError:
    class ApiQuotaExceeded(RuntimeError):
        """database 未再読込時のフォールバック。"""

try:
    from database import (
        add_daily_nutrition_log,
        estimate_recipe_nutrition_facts,
        get_cooking_logs_summary,
        get_daily_nutrition_entries,
        get_daily_nutrition_totals,
        get_nutrition_calorie_trend,
        get_nutrition_range_totals,
        mbti_stamp_counts_by_recipe,
        record_recipe_mbti_stamp,
        recipe_public_stamp_counts,
        user_recipe_stamps,
        toggle_recipe_public_stamp,
        difficulty_counts_by_recipe,
        update_latest_cook_feedback,
        update_cooking_log_memo,
        list_recipe_cook_logs,
        get_latest_cook_log_for_recipe,
        get_current_group_info,
        invite_user_to_current_group,
        create_group_invite,
        peek_group_invite,
        accept_group_invite,
        list_pending_cook_evaluations,
        complete_cook_evaluation,
        skip_cook_evaluation,
        find_pending_cook_evaluation,
        get_user_stats,
        load_household_prefs,
        save_household_prefs,
        load_meal_calendar_state,
        save_meal_calendar,
        group_calendar_share_status,
        get_user_subscription_plan,
        DEFAULT_MONTHLY_FOOD_BUDGET,
    )
except ImportError:
    def add_daily_nutrition_log(*_args, **_kwargs):
        return False

    def estimate_recipe_nutrition_facts(recipe, people=None):
        return {
            "calories": 0,
            "protein_g": 0,
            "fat_g": 0,
            "carbohydrate_g": 0,
            "fiber_g": 0,
            "salt_g": 0,
        }

    def get_cooking_logs_summary(days=365, limit=500):
        return {
            "total_cooked": 0,
            "quick_recipes_count": 0,
            "healthy_recipes_count": 0,
            "adventurous_recipes_count": 0,
        }

    def get_daily_nutrition_entries(log_date=None, limit=40):
        return []

    def get_daily_nutrition_totals(log_date=None):
        return {
            "calories": 0,
            "protein_g": 0,
            "fat_g": 0,
            "carbohydrate_g": 0,
            "fiber_g": 0,
            "salt_g": 0,
            "count": 0,
        }

    def get_nutrition_calorie_trend(days=7):
        return []

    def get_nutrition_range_totals(days=7):
        return {
            "calories": 0,
            "protein_g": 0,
            "fat_g": 0,
            "carbohydrate_g": 0,
            "days": 7,
            "days_with_intake": 0,
        }

    def record_recipe_mbti_stamp(*_args, **_kwargs):
        return False

    def mbti_stamp_counts_by_recipe(_mbti_type=""):
        return {}

    def recipe_public_stamp_counts(_recipe_id=None):
        return {}

    def user_recipe_stamps(_recipe_id=""):
        return []

    def toggle_recipe_public_stamp(*_args, **_kwargs):
        return {"ok": False, "on": False}

    def difficulty_counts_by_recipe():
        return {}

    def update_latest_cook_feedback(*_args, **_kwargs):
        return False

    def update_cooking_log_memo(*_args, **_kwargs):
        return False

    def list_recipe_cook_logs(*_args, **_kwargs):
        return []

    def get_latest_cook_log_for_recipe(*_args, **_kwargs):
        return None

    def get_current_group_info():
        return {
            "group_id": None,
            "group_name": "",
            "role": "",
            "members": [],
            "is_admin": False,
        }

    def invite_user_to_current_group(_name=""):
        return False, ""

    def create_group_invite():
        return {"ok": False, "message": ""}

    def peek_group_invite(_token=""):
        return {"ok": False}

    def accept_group_invite(_token=""):
        return False, ""

    def list_pending_cook_evaluations(_user_id=None):
        return []

    def complete_cook_evaluation(*_args, **_kwargs):
        return False

    def skip_cook_evaluation(_eval_id=None):
        return False

    def find_pending_cook_evaluation(*_args, **_kwargs):
        return None

    def get_user_stats(_user_id=None):
        return {
            "cook_badge_count": 0,
            "nutrition_badge_count": 0,
            "food_waste_g": 0,
            "saved_yen": 0,
        }

    def load_household_prefs():
        return {
            "owned_seasonings": list(DEFAULT_OWNED_SEASONINGS),
            "monthly_food_budget": 20000,
            "household_ng": [],
            "household_custom": [],
            "allergies": "",
        }

    def save_household_prefs(_prefs=None):
        return False

    def load_meal_calendar_state():
        return {
            "plan": None,
            "shared": False,
            "sync_token": "",
            "source": "none",
            "allowed": False,
            "reason": "",
        }

    def save_meal_calendar(_plan=None, shared=None):
        return load_meal_calendar_state()

    def group_calendar_share_status():
        return {
            "allowed": False,
            "member_count": 0,
            "unpaid_count": 0,
            "reason": "",
            "group_id": None,
        }

    def get_user_subscription_plan(_user_id=None):
        return "paid"

    DEFAULT_MONTHLY_FOOD_BUDGET = 20000

import database as _database_mod
import food_mbti as _food_mbti  # 食のMBTI判定・カード表示
import kitchen_assist as _kitchen_assist
import ux_friction as _ux_friction


def _bind_latest_food_mbti():
    """Streamlit が古い food_mbti を掴んでいるとき、新バージョンへ差し替える。"""
    global _food_mbti
    if getattr(_food_mbti, "FOOD_MBTI_VERSION", 0) < 2:
        _food_mbti = importlib.reload(_food_mbti)


_bind_latest_food_mbti()


def _bind_latest_kitchen_assist():
    global _kitchen_assist
    if getattr(_kitchen_assist, "KITCHEN_ASSIST_VERSION", 0) < 2:
        _kitchen_assist = importlib.reload(_kitchen_assist)


_bind_latest_kitchen_assist()


def _inventory_quantity_is_unspecified_fallback(val):
    if val in (None, ""):
        return True
    text = str(val).strip()
    if text in {"あり", "あり（数量未定）", "あり(数量未定)", "数量未定"}:
        return True
    try:
        if isinstance(val, float) and pd.isna(val):
            return True
        return float(val) == 0
    except (TypeError, ValueError):
        return not text


def _bind_latest_database():
    """Streamlit が古い database モジュールを掴んでいるとき、新シグネチャへ差し替える。"""
    global save_user_profile, load_user_profile, init_db, ApiQuotaExceeded
    global names_match_ingredient, apply_cook_complete, recalc_missing_against_inventory
    global inventory_quantity_is_unspecified
    global add_item, add_or_merge_inventory, move_bought_shopping_items_to_inventory
    global update_inventory_item, get_inventory, get_current_user_id
    global get_purchase_history, update_purchase_price, delete_purchase_history
    global estimate_ingredient_price, shopping_row_estimated_price, normalize_unit
    global add_shopping_item, update_shopping_item
    global create_anonymous_user, ensure_anonymous_identity, get_user_identity
    global upgrade_anonymous_user, login_or_register_user
    global save_prepared_meal, list_prepared_meals, eat_prepared_meal
    global implied_staple_for_eaten_recipe
    global get_frequent_purchase_names, guess_inventory_category
    global get_recent_cooking_history, log_cooked_recipe
    global add_daily_nutrition_log, estimate_recipe_nutrition_facts
    global get_cooking_logs_summary, get_daily_nutrition_entries, get_daily_nutrition_totals
    global get_nutrition_calorie_trend, get_nutrition_range_totals
    global record_recipe_mbti_stamp, mbti_stamp_counts_by_recipe
    global recipe_public_stamp_counts, user_recipe_stamps, toggle_recipe_public_stamp
    global difficulty_counts_by_recipe, update_latest_cook_feedback
    global update_cooking_log_memo, list_recipe_cook_logs, get_latest_cook_log_for_recipe
    global normalize_inventory_expiry, clear_unspecified_qty_placeholder_expiry
    global get_current_group_info, invite_user_to_current_group, get_user_stats
    global create_group_invite, peek_group_invite, accept_group_invite
    global list_pending_cook_evaluations, complete_cook_evaluation
    global skip_cook_evaluation, find_pending_cook_evaluation
    global load_household_prefs, save_household_prefs
    global load_meal_calendar_state, save_meal_calendar
    global group_calendar_share_status, get_user_subscription_plan
    global DEFAULT_MONTHLY_FOOD_BUDGET
    needs_reload = not hasattr(_database_mod, "inventory_quantity_is_unspecified")
    try:
        params = inspect.signature(_database_mod.save_user_profile).parameters
    except (TypeError, ValueError):
        params = {}
    if "cooking_skill" not in params:
        needs_reload = True
    if "diet_prefs" not in params:
        needs_reload = True
    try:
        hist_params = inspect.signature(_database_mod.add_purchase_history).parameters
    except (TypeError, ValueError, AttributeError):
        hist_params = {}
    if "quantity" not in hist_params or not hasattr(_database_mod, "_stored_unit_price"):
        needs_reload = True
    if not hasattr(_database_mod, "get_monthly_featured_recipe"):
        needs_reload = True
    if not hasattr(_database_mod, "get_user_identity"):
        needs_reload = True
    if not hasattr(_database_mod, "create_anonymous_user"):
        needs_reload = True
    if not hasattr(_database_mod, "ensure_anonymous_identity"):
        needs_reload = True
    if not hasattr(_database_mod, "upgrade_anonymous_user"):
        needs_reload = True
    if getattr(_database_mod, "HOUSEHOLD_PREFS_VERSION", 0) < 4:
        needs_reload = True
    if not hasattr(_database_mod, "sanitize_diet_prefs"):
        needs_reload = True
    if not hasattr(_database_mod, "get_frequent_purchase_names"):
        needs_reload = True
    if not hasattr(_database_mod, "guess_inventory_category"):
        needs_reload = True
    if getattr(_database_mod, "SHOPPING_LIST_NO_PRICE_VERSION", 0) < 1:
        needs_reload = True
    if getattr(_database_mod, "PRICE_ESTIMATE_VERSION", 0) < 2:
        needs_reload = True
    if getattr(_database_mod, "MEAL_EATEN_SYNC_VERSION", 0) < 5:
        needs_reload = True
    if getattr(_database_mod, "IMPLIED_STAPLE_VERSION", 0) < 2:
        needs_reload = True
    if not hasattr(_database_mod, "implied_staple_for_eaten_recipe"):
        needs_reload = True
    if getattr(_database_mod, "GROUP_FEATURE_VERSION", 0) < 4:
        needs_reload = True
    if getattr(_database_mod, "PREPARED_MEALS_VERSION", 0) < 1:
        needs_reload = True
    if getattr(_database_mod, "NICKNAME_FILTER_VERSION", 0) < 1:
        needs_reload = True
    if getattr(_database_mod, "COOK_MEMO_VERSION", 0) < 1:
        needs_reload = True
    if getattr(_database_mod, "UX_FRICTION_VERSION", 0) < 1:
        needs_reload = True
    if not hasattr(_database_mod, "get_latest_cook_log_for_recipe"):
        needs_reload = True
    if getattr(_database_mod, "QUICK_NO_EXPIRY_VERSION", 0) < 1:
        needs_reload = True
    try:
        login_params = inspect.signature(_database_mod.login_or_register_user).parameters
    except (TypeError, ValueError, AttributeError):
        login_params = {}
    if "nickname" not in login_params:
        needs_reload = True
    if not hasattr(_database_mod, "list_prepared_meals"):
        needs_reload = True
    if not hasattr(_database_mod, "get_cooking_logs_summary"):
        needs_reload = True
    if needs_reload:
        importlib.reload(_database_mod)
        save_user_profile = _database_mod.save_user_profile
        load_user_profile = _database_mod.load_user_profile
        init_db = _database_mod.init_db
        if hasattr(_database_mod, "ApiQuotaExceeded"):
            ApiQuotaExceeded = _database_mod.ApiQuotaExceeded
        if hasattr(_database_mod, "names_match_ingredient"):
            names_match_ingredient = _database_mod.names_match_ingredient
        if hasattr(_database_mod, "apply_cook_complete"):
            apply_cook_complete = _database_mod.apply_cook_complete
        if hasattr(_database_mod, "recalc_missing_against_inventory"):
            recalc_missing_against_inventory = _database_mod.recalc_missing_against_inventory
        add_item = _database_mod.add_item
        add_or_merge_inventory = _database_mod.add_or_merge_inventory
        move_bought_shopping_items_to_inventory = _database_mod.move_bought_shopping_items_to_inventory
        get_purchase_history = _database_mod.get_purchase_history
        update_purchase_price = _database_mod.update_purchase_price
        delete_purchase_history = _database_mod.delete_purchase_history
        estimate_ingredient_price = _database_mod.estimate_ingredient_price
        shopping_row_estimated_price = _database_mod.shopping_row_estimated_price
        normalize_unit = _database_mod.normalize_unit
        add_shopping_item = _database_mod.add_shopping_item
        update_shopping_item = _database_mod.update_shopping_item
    helper = getattr(_database_mod, "inventory_quantity_is_unspecified", None)
    inventory_quantity_is_unspecified = helper or _inventory_quantity_is_unspecified_fallback
    get_user_identity = _database_mod.get_user_identity
    create_anonymous_user = _database_mod.create_anonymous_user
    ensure_anonymous_identity = _database_mod.ensure_anonymous_identity
    upgrade_anonymous_user = _database_mod.upgrade_anonymous_user
    if hasattr(_database_mod, "get_frequent_purchase_names"):
        get_frequent_purchase_names = _database_mod.get_frequent_purchase_names
    if hasattr(_database_mod, "guess_inventory_category"):
        guess_inventory_category = _database_mod.guess_inventory_category
    if hasattr(_database_mod, "add_shopping_item"):
        add_shopping_item = _database_mod.add_shopping_item
    if hasattr(_database_mod, "update_shopping_item"):
        update_shopping_item = _database_mod.update_shopping_item
    if hasattr(_database_mod, "apply_cook_complete"):
        apply_cook_complete = _database_mod.apply_cook_complete
    if hasattr(_database_mod, "init_db"):
        init_db = _database_mod.init_db
    if hasattr(_database_mod, "get_recent_cooking_history"):
        get_recent_cooking_history = _database_mod.get_recent_cooking_history
    if hasattr(_database_mod, "log_cooked_recipe"):
        log_cooked_recipe = _database_mod.log_cooked_recipe
    if hasattr(_database_mod, "add_daily_nutrition_log"):
        add_daily_nutrition_log = _database_mod.add_daily_nutrition_log
    if hasattr(_database_mod, "estimate_recipe_nutrition_facts"):
        estimate_recipe_nutrition_facts = _database_mod.estimate_recipe_nutrition_facts
    if hasattr(_database_mod, "get_cooking_logs_summary"):
        get_cooking_logs_summary = _database_mod.get_cooking_logs_summary
    if hasattr(_database_mod, "get_daily_nutrition_entries"):
        get_daily_nutrition_entries = _database_mod.get_daily_nutrition_entries
    if hasattr(_database_mod, "get_daily_nutrition_totals"):
        get_daily_nutrition_totals = _database_mod.get_daily_nutrition_totals
    if hasattr(_database_mod, "get_nutrition_calorie_trend"):
        get_nutrition_calorie_trend = _database_mod.get_nutrition_calorie_trend
    if hasattr(_database_mod, "get_nutrition_range_totals"):
        get_nutrition_range_totals = _database_mod.get_nutrition_range_totals
    if hasattr(_database_mod, "record_recipe_mbti_stamp"):
        record_recipe_mbti_stamp = _database_mod.record_recipe_mbti_stamp
    if hasattr(_database_mod, "mbti_stamp_counts_by_recipe"):
        mbti_stamp_counts_by_recipe = _database_mod.mbti_stamp_counts_by_recipe
    if hasattr(_database_mod, "recipe_public_stamp_counts"):
        recipe_public_stamp_counts = _database_mod.recipe_public_stamp_counts
    if hasattr(_database_mod, "user_recipe_stamps"):
        user_recipe_stamps = _database_mod.user_recipe_stamps
    if hasattr(_database_mod, "toggle_recipe_public_stamp"):
        toggle_recipe_public_stamp = _database_mod.toggle_recipe_public_stamp
    if hasattr(_database_mod, "difficulty_counts_by_recipe"):
        difficulty_counts_by_recipe = _database_mod.difficulty_counts_by_recipe
    if hasattr(_database_mod, "update_latest_cook_feedback"):
        update_latest_cook_feedback = _database_mod.update_latest_cook_feedback
    if hasattr(_database_mod, "get_current_group_info"):
        get_current_group_info = _database_mod.get_current_group_info
    if hasattr(_database_mod, "invite_user_to_current_group"):
        invite_user_to_current_group = _database_mod.invite_user_to_current_group
    if hasattr(_database_mod, "create_group_invite"):
        create_group_invite = _database_mod.create_group_invite
    if hasattr(_database_mod, "peek_group_invite"):
        peek_group_invite = _database_mod.peek_group_invite
    if hasattr(_database_mod, "accept_group_invite"):
        accept_group_invite = _database_mod.accept_group_invite
    if hasattr(_database_mod, "list_pending_cook_evaluations"):
        list_pending_cook_evaluations = _database_mod.list_pending_cook_evaluations
    if hasattr(_database_mod, "complete_cook_evaluation"):
        complete_cook_evaluation = _database_mod.complete_cook_evaluation
    if hasattr(_database_mod, "skip_cook_evaluation"):
        skip_cook_evaluation = _database_mod.skip_cook_evaluation
    if hasattr(_database_mod, "find_pending_cook_evaluation"):
        find_pending_cook_evaluation = _database_mod.find_pending_cook_evaluation
    if hasattr(_database_mod, "get_user_stats"):
        get_user_stats = _database_mod.get_user_stats
    if hasattr(_database_mod, "load_household_prefs"):
        load_household_prefs = _database_mod.load_household_prefs
    if hasattr(_database_mod, "save_household_prefs"):
        save_household_prefs = _database_mod.save_household_prefs
    if hasattr(_database_mod, "load_meal_calendar_state"):
        load_meal_calendar_state = _database_mod.load_meal_calendar_state
    if hasattr(_database_mod, "save_meal_calendar"):
        save_meal_calendar = _database_mod.save_meal_calendar
    if hasattr(_database_mod, "group_calendar_share_status"):
        group_calendar_share_status = _database_mod.group_calendar_share_status
    if hasattr(_database_mod, "get_user_subscription_plan"):
        get_user_subscription_plan = _database_mod.get_user_subscription_plan
    if hasattr(_database_mod, "DEFAULT_MONTHLY_FOOD_BUDGET"):
        DEFAULT_MONTHLY_FOOD_BUDGET = _database_mod.DEFAULT_MONTHLY_FOOD_BUDGET
    if hasattr(_database_mod, "login_or_register_user"):
        login_or_register_user = _database_mod.login_or_register_user
    if hasattr(_database_mod, "upgrade_anonymous_user"):
        upgrade_anonymous_user = _database_mod.upgrade_anonymous_user
    if hasattr(_database_mod, "save_prepared_meal"):
        save_prepared_meal = _database_mod.save_prepared_meal
    if hasattr(_database_mod, "list_prepared_meals"):
        list_prepared_meals = _database_mod.list_prepared_meals
    if hasattr(_database_mod, "eat_prepared_meal"):
        eat_prepared_meal = _database_mod.eat_prepared_meal
    if hasattr(_database_mod, "implied_staple_for_eaten_recipe"):
        implied_staple_for_eaten_recipe = _database_mod.implied_staple_for_eaten_recipe
    if hasattr(_database_mod, "update_cooking_log_memo"):
        update_cooking_log_memo = _database_mod.update_cooking_log_memo
    if hasattr(_database_mod, "list_recipe_cook_logs"):
        list_recipe_cook_logs = _database_mod.list_recipe_cook_logs
    if hasattr(_database_mod, "get_latest_cook_log_for_recipe"):
        get_latest_cook_log_for_recipe = _database_mod.get_latest_cook_log_for_recipe
    if hasattr(_database_mod, "normalize_inventory_expiry"):
        normalize_inventory_expiry = _database_mod.normalize_inventory_expiry
    if hasattr(_database_mod, "clear_unspecified_qty_placeholder_expiry"):
        clear_unspecified_qty_placeholder_expiry = _database_mod.clear_unspecified_qty_placeholder_expiry
    if hasattr(_database_mod, "add_item"):
        add_item = _database_mod.add_item
    if hasattr(_database_mod, "update_inventory_item"):
        update_inventory_item = _database_mod.update_inventory_item
    if hasattr(_database_mod, "get_inventory"):
        get_inventory = _database_mod.get_inventory
    if hasattr(_database_mod, "get_current_user_id"):
        get_current_user_id = _database_mod.get_current_user_id


_bind_latest_database()
init_db()

ANON_STORAGE_KEY = "smart_kitchen_anon_id"
ANON_COOKIE_NAME = "sk_anon_id"


def _read_cookie_internal_id():
    try:
        cookies = getattr(st.context, "cookies", None)
        if cookies is None:
            return ""
        getter = getattr(cookies, "get", None)
        if callable(getter):
            return str(getter(ANON_COOKIE_NAME) or "").strip()
        return str(cookies[ANON_COOKIE_NAME]).strip()
    except Exception:
        return ""


def _read_query_internal_id():
    try:
        val = st.query_params.get("anon")
        if isinstance(val, list):
            val = val[0] if val else ""
        return str(val or "").strip()
    except Exception:
        return ""


def _clear_anon_query_param():
    try:
        if "anon" in st.query_params:
            del st.query_params["anon"]
    except Exception:
        pass


def _identity_state_dict(identity):
    identity = identity or {}
    return {
        "internal_id": str(identity.get("internal_id") or ""),
        "user_id": int(identity["user_id"]) if identity.get("user_id") is not None else None,
        "is_anonymous": bool(identity.get("is_anonymous")),
        "email": str(identity.get("email") or ""),
        "storage_key": ANON_STORAGE_KEY,
        "cookie_name": ANON_COOKIE_NAME,
    }


def _apply_user_identity(identity, reset_scoped=False):
    if not identity:
        return
    if reset_scoped:
        reset = globals().get("_reset_user_scoped_session")
        if callable(reset):
            reset()
    st.session_state["auth_user_id"] = int(identity["user_id"])
    st.session_state["auth_username"] = str(identity.get("internal_id") or "")
    st.session_state["auth_is_anonymous"] = bool(identity.get("is_anonymous"))
    st.session_state["user_identity"] = _identity_state_dict(identity)


def _persist_identity_browser(internal_id):
    ident = str(internal_id or "").strip()
    if not ident:
        return
    payload = json.dumps(ident)
    storage_key = json.dumps(ANON_STORAGE_KEY)
    cookie_name = json.dumps(ANON_COOKIE_NAME)
    components.html(
        f"""
<script>
(function() {{
  const id = {payload};
  const storageKey = {storage_key};
  const cookieName = {cookie_name};
  try {{
    const parent = window.parent || window;
    parent.localStorage.setItem(storageKey, id);
    parent.document.cookie = cookieName + "=" + encodeURIComponent(id)
      + "; path=/; max-age=31536000; SameSite=Lax";
  }} catch (e) {{}}
}})();
</script>
        """,
        height=0,
    )


def _sync_identity_from_local_storage():
    """localStorage にあって Cookie が無いとき、一度だけ親ウィンドウを同期する。"""
    storage_key = json.dumps(ANON_STORAGE_KEY)
    cookie_name = json.dumps(ANON_COOKIE_NAME)
    components.html(
        f"""
<script>
(function() {{
  try {{
    const parent = window.parent || window;
    const storageKey = {storage_key};
    const cookieName = {cookie_name};
    const stored = parent.localStorage.getItem(storageKey) || "";
    const cookieMatch = parent.document.cookie.match(
      new RegExp("(?:^|; )" + cookieName + "=([^;]*)")
    );
    const cookieVal = cookieMatch ? decodeURIComponent(cookieMatch[1]) : "";
    if (stored && !cookieVal) {{
      parent.document.cookie = cookieName + "=" + encodeURIComponent(stored)
        + "; path=/; max-age=31536000; SameSite=Lax";
    }}
  }} catch (e) {{}}
}})();
</script>
        """,
        height=0,
    )


def bootstrap_user_identity():
    """未ログインなら匿名内部IDを復元または発行し、以降のデータをこのIDに紐付ける。"""
    if st.session_state.get("auth_user_id"):
        identity = get_user_identity(user_id=st.session_state.get("auth_user_id"))
        if identity:
            if st.session_state.get("is_admin"):
                identity = dict(identity)
                identity["is_anonymous"] = False
            st.session_state["auth_is_anonymous"] = bool(identity.get("is_anonymous"))
            st.session_state["auth_username"] = (
                identity.get("internal_id") or st.session_state.get("auth_username") or ""
            )
            st.session_state["user_identity"] = _identity_state_dict(identity)
            _persist_identity_browser(identity.get("internal_id"))
            _clear_anon_query_param()
            return
    persisted = ""
    raw = st.session_state.get("user_identity")
    if isinstance(raw, dict):
        persisted = str(raw.get("internal_id") or "").strip()
    persisted = persisted or _read_cookie_internal_id() or _read_query_internal_id()
    if not persisted:
        _sync_identity_from_local_storage()
    identity = ensure_anonymous_identity(persisted or None)
    _apply_user_identity(identity)
    _persist_identity_browser(identity.get("internal_id"))
    _clear_anon_query_param()


AI_GENERIC_ERROR = (
    "AIの応答処理で一時的なエラーが発生しました。時間をおいて再度お試しください。"
)

HOUSEHOLD_NG_OPTIONS = [
    "卵",
    "乳（牛乳・乳製品）",
    "小麦",
    "そば",
    "落花生（ピーナッツ）",
    "えび",
    "かに",
    "くるみ",
    "カシューナッツ",
]
HOUSEHOLD_CUSTOM_OPTIONS = [
    "減塩意識（塩分控えめ）",
    "筋トレ・高タンパク",
    "糖質オフ（ロカボ）",
    "子供向け（マイルド）",
]
FEEDBACK_STAMP_LABELS = list(
    getattr(_database_mod, "FEEDBACK_STAMP_LABELS", None)
    or ("😋最高", "⏱時短", "👍リピ決定", "🥦ヘルシー", "👶子供に人気")
)
FEEDBACK_QUICK_COMMENTS = list(
    getattr(_database_mod, "FEEDBACK_QUICK_COMMENTS", None)
    or (
        "家族に大好評だった",
        "少し味が濃かった",
        "工程が簡単で楽だった",
        "また近いうちに作りたい",
        "食材の代用がうまくいった",
    )
)
DIFFICULTY_CHOICES = list(
    getattr(_database_mod, "DIFFICULTY_CHOICES", None) or ("簡単", "普通", "難しい")
)
FAVORITE_COUNT_VISIBLE_MIN = int(
    getattr(_database_mod, "FAVORITE_COUNT_VISIBLE_MIN", 5) or 5
)
HOUSEHOLD_NG_TO_DIET = {
    "卵": "卵",
    "乳（牛乳・乳製品）": "乳",
    "小麦": "小麦",
    "そば": "そば",
    "落花生（ピーナッツ）": "落花生",
    "えび": "えび",
    "かに": "かに",
    "くるみ": "くるみ",
    "カシューナッツ": "カシューナッツ",
}
_LEGACY_HOUSEHOLD_NG_MAP = {
    "乳": "乳（牛乳・乳製品）",
    "落花生": "落花生（ピーナッツ）",
}
_DROPPED_HOUSEHOLD_NG = (
    "豚肉",
    "牛肉",
    "魚介",
)
_DROPPED_NG_DIET_LABELS = {"豚肉", "牛肉", "魚介", "豚肉除去", "牛肉除去"}
_LEGACY_HOUSEHOLD_CUSTOM_MAP = {
    "減塩意識": "減塩意識（塩分控えめ）",
    "筋トレ/高タンパク": "筋トレ・高タンパク",
    "糖質オフ": "糖質オフ（ロカボ）",
    "ロカボ": "糖質オフ（ロカボ）",
    "子供向け": "子供向け（マイルド）",
}
_DROPPED_HOUSEHOLD_CUSTOM = (
    "幼児食（取り分け）",
    "離乳食あり（初期/中期/後期）",
    "離乳食あり（初期）",
    "離乳食あり（中期）",
    "離乳食あり（後期）",
    "離乳食あり",
    "介護食あり",
    "ペット共有（犬/猫）",
    "ペット共有（犬）",
    "ペット共有（猫）",
    "ペット共有",
    "犬用取り分け",
    "猫用取り分け",
)

_configured_key, _configured_source = get_configured_gemini_key()
if _configured_key:
    st.session_state["gemini_key"] = _configured_key
    st.session_state["gemini_key_source"] = _configured_source
elif "gemini_key" not in st.session_state:
    st.session_state["gemini_key"] = ""
    st.session_state["gemini_key_source"] = "none"
elif "gemini_key_source" not in st.session_state:
    st.session_state["gemini_key_source"] = "manual" if st.session_state.get("gemini_key") else "none"
if "allergies" not in st.session_state:
    st.session_state["allergies"] = ""
if "meal_styles" not in st.session_state:
    old_style = st.session_state.get("cooking_style")
    if old_style == "高タンパク・ヘルシー":
        st.session_state["meal_styles"] = ["高タンパク"]
    else:
        st.session_state["meal_styles"] = []
if "diet_restrictions" not in st.session_state:
    st.session_state["diet_restrictions"] = []
if "life_stage_needs" not in st.session_state:
    st.session_state["life_stage_needs"] = []
if "pet_share" not in st.session_state:
    st.session_state["pet_share"] = []
if "health_styles" not in st.session_state:
    mapped_health = []
    for item in st.session_state.get("meal_styles") or []:
        mapped = MEAL_STYLE_TO_HEALTH_STYLE.get(item)
        if mapped and mapped not in mapped_health:
            mapped_health.append(mapped)
    st.session_state["health_styles"] = mapped_health
if "household_ng" not in st.session_state:
    st.session_state["household_ng"] = []
if "household_custom" not in st.session_state:
    st.session_state["household_custom"] = []
if "bulk_ai_price_on" not in st.session_state:
    st.session_state["bulk_ai_price_on"] = True
if "cal_date_range" not in st.session_state:
    st.session_state["cal_date_range"] = (date.today(), date.today() + timedelta(days=2))
if "servings" not in st.session_state or st.session_state["servings"] not in SERVINGS_OPTIONS:
    st.session_state["servings"] = "2人分"
if "recipe_servings" not in st.session_state or st.session_state["recipe_servings"] not in SERVINGS_OPTIONS:
    st.session_state["recipe_servings"] = "2人分"
if "recipe_meal_slots" not in st.session_state:
    st.session_state["recipe_meal_slots"] = list(DEFAULT_MEAL_SLOTS)
if "nutrient_boost_slots" not in st.session_state:
    st.session_state["nutrient_boost_slots"] = ["副菜"]
if "recipe_staple_type" not in st.session_state or st.session_state["recipe_staple_type"] not in STAPLE_TYPE_OPTIONS:
    st.session_state["recipe_staple_type"] = "指定なし"
if "rescue_meal_slots" not in st.session_state:
    st.session_state["rescue_meal_slots"] = list(DEFAULT_MEAL_SLOTS)
if "monthly_food_budget" not in st.session_state:
    st.session_state["monthly_food_budget"] = DEFAULT_MONTHLY_FOOD_BUDGET
if "has_basic_seasonings" not in st.session_state:
    st.session_state["has_basic_seasonings"] = True
if "bulk_voice_text" not in st.session_state:
    st.session_state["bulk_voice_text"] = ""
if "cook_step" not in st.session_state:
    st.session_state["cook_step"] = 0
if "cook_scale" not in st.session_state:
    st.session_state["cook_scale"] = 1.0
if "timer_end_ts" not in st.session_state:
    st.session_state["timer_end_ts"] = None
if "timer_total_sec" not in st.session_state:
    st.session_state["timer_total_sec"] = 0
if "timer_label" not in st.session_state:
    st.session_state["timer_label"] = ""
if "timer_done_notified" not in st.session_state:
    st.session_state["timer_done_notified"] = False
if "pending_recipe_free_request" in st.session_state:
    st.session_state["recipe_free_request"] = st.session_state.pop("pending_recipe_free_request")
if "owned_seasonings" not in st.session_state:
    st.session_state["owned_seasonings"] = list(DEFAULT_OWNED_SEASONINGS)
if "cooking_skill" not in st.session_state or st.session_state["cooking_skill"] not in COOKING_SKILL_OPTIONS:
    st.session_state["cooking_skill"] = "普通"
if "daily_calorie_limit" not in st.session_state:
    st.session_state["daily_calorie_limit"] = 0
if "recipe_feedback" not in st.session_state:
    st.session_state["recipe_feedback"] = []
if "taste_profile" not in st.session_state:
    st.session_state["taste_profile"] = _kitchen_assist.empty_taste_profile()
if "priority_consume_names" not in st.session_state:
    st.session_state["priority_consume_names"] = []
if "recipe_cooking_time" not in st.session_state or st.session_state["recipe_cooking_time"] not in COOKING_TIME_OPTIONS:
    st.session_state["recipe_cooking_time"] = "20〜30分"

if "auth_user_id" not in st.session_state:
    st.session_state["auth_user_id"] = None
if "auth_username" not in st.session_state:
    st.session_state["auth_username"] = ""
if "auth_is_anonymous" not in st.session_state:
    st.session_state["auth_is_anonymous"] = True
if "user_identity" not in st.session_state:
    st.session_state["user_identity"] = {}
if "is_admin" not in st.session_state:
    st.session_state["is_admin"] = False
if "admin_username" not in st.session_state:
    st.session_state["admin_username"] = ""
if st.session_state.get("is_admin") and not st.session_state.get("auth_user_id"):
    _admin_name = (
        st.session_state.get("admin_username") or get_admin_credentials()[0] or ""
    ).strip()
    if _admin_name:
        st.session_state["auth_user_id"] = get_or_create_user_id(_admin_name)
        st.session_state["auth_username"] = _admin_name
        st.session_state["auth_is_anonymous"] = False
bootstrap_user_identity()
if "user_gender" not in st.session_state:
    st.session_state["user_gender"] = DEFAULT_PROFILE_GENDER
if "user_age_group" not in st.session_state:
    st.session_state["user_age_group"] = DEFAULT_PROFILE_AGE_GROUP
if "user_activity_level" not in st.session_state:
    st.session_state["user_activity_level"] = DEFAULT_PROFILE_ACTIVITY

FEEDBACK_FORM_URL = (
    "https://docs.google.com/forms/d/e/1FAIpQLSdFo87fzJSHRyzJR624tzMCir03QZL12YrN5f1II59XFewU2g/"
    "viewform?usp=publish-editor"
)
DISCLAIMER_TEXT = (
    "※定番レシピを在庫と照合して表示します。"
    "不足しやすい栄養は、登録済みレシピからおすすめします。"
    "アレルギー食材や賞味期限等はご自身で最終確認してください。"
)
STAPLE_SEASONING_KEYS = [
    "塩",
    "砂糖",
    "しょうゆ",
    "みりん",
    "料理酒",
    "酢",
    "油",
    "サラダ油",
    "オリーブオイル",
    "こしょう",
]
OPTIONAL_SEASONING_KEYS = []
NAV_INVENTORY = "📦 在庫管理"
NAV_RECIPE = "🍳 レシピ"
NAV_COLUMN = "✍️ プロのまかないコラム"
NAV_SHOP = "🛒 買い物リスト"
RECIPE_SUB_MASTER = "📖 在庫で探す"
RECIPE_SUB_AI = "🪄 残り物アレンジ"
RECIPE_SUB_HISTORY = "📚 履歴・お気に入り"
NEAR_MISS_MISSING_MAX = 2
CALENDAR_COVERAGE_MIN = 0.7
EXPIRING_SOON_DAYS = 3
MASTER_SORT_POPULAR = "🔥 人気順"
MASTER_SORT_READY = "🍳 材料が揃っている順"
MASTER_SORT_TIME = "⏱️ 調理時間が短い順"
MASTER_SORT_WASH = "🧼 洗い物が少ない順"
MASTER_SORT_PREF = "💛 あなたの好み"
MASTER_SORT_OPTIONS = [
    MASTER_SORT_POPULAR,
    MASTER_SORT_READY,
    MASTER_SORT_TIME,
    MASTER_SORT_WASH,
    MASTER_SORT_PREF,
]
MEAL_SLOT_FILTERS = list(_kitchen_assist.MEAL_SLOT_FILTERS)
MASTER_GENRE_OPTIONS = ["和食", "洋食", "中華", "エスニック", "その他"]
CALENDAR_GENRE_TAGS = ["和食", "洋食", "中華", "エスニック"]
CALENDAR_MOOD_TAGS = ["ガッツリ", "さっぱり", "時短", "ヘルシー", "こってり"]
WASH_UP_LABELS = {1: "少", 2: "普通", 3: "多"}
FEATURED_PAGE_KEY = "open_monthly_featured"
NAV_CALENDAR = "📅 自動献立カレンダー"
NAV_NUTRITION = "📊 栄養診断"
NAV_MYPAGE = "👤 マイページ"
NAV_EXPENSE = "💰 家計・支出"
NAV_ADMIN = "👑 管理者"
SEASONING_NAME_ALIASES = {"醤油": "しょうゆ", "醬油": "しょうゆ", "酒": "料理酒"}
PORTION_FEEDBACK_OPTIONS = ["少なめ", "ちょうどよい", "多め"]
TASTE_FEEDBACK_OPTIONS = ["薄め", "普通", "濃いめ"]
COOK_PORTION_OPTIONS = ["少なめ", "ちょうどいい", "多め"]
COOK_TASTE_OPTIONS = ["薄め", "ちょうどいい", "濃いめ"]
MASTER_SERVING_CHOICES = [1, 2, 3, 4]
MASTER_DEFAULT_SERVINGS = 2
if "last_servings" not in st.session_state:
    st.session_state["last_servings"] = MASTER_DEFAULT_SERVINGS
else:
    try:
        _saved_people = int(st.session_state.get("last_servings") or MASTER_DEFAULT_SERVINGS)
    except (TypeError, ValueError):
        _saved_people = MASTER_DEFAULT_SERVINGS
    if _saved_people not in MASTER_SERVING_CHOICES:
        st.session_state["last_servings"] = MASTER_DEFAULT_SERVINGS
MASTER_NUTRIENT_PROFILES = {
    "ginger-pork": (["たんぱく質", "脂質"], ["食物繊維", "ビタミンC"]),
    "nikujaga": (["たんぱく質", "炭水化物", "ビタミンA"], ["ビタミンC", "カルシウム"]),
    "tomato-pasta": (["炭水化物", "ビタミンC", "食物繊維"], ["たんぱく質", "カルシウム"]),
    "curry-rice": (["炭水化物", "たんぱく質", "ビタミンA"], ["食物繊維", "ビタミンC"]),
    "fried-rice": (["炭水化物", "たんぱく質"], ["ビタミンC", "食物繊維"]),
    "oyakodon": (["たんぱく質", "炭水化物"], ["ビタミンC", "食物繊維"]),
    "hamburger": (["たんぱく質", "脂質"], ["食物繊維", "ビタミンC"]),
    "mapo-tofu": (["たんぱく質", "カルシウム"], ["ビタミンC", "食物繊維"]),
    "vegetable-stirfry": (["ビタミンA", "ビタミンC", "食物繊維"], ["カルシウム"]),
    "salmon-salt": (["たんぱく質", "ビタミンD"], ["食物繊維", "ビタミンC"]),
    "miso-soup": (["カルシウム", "食物繊維", "たんぱく質"], ["ビタミンC"]),
    "spinach-ohitashi": (["鉄分", "ビタミンA", "食物繊維"], ["たんぱく質"]),
    "tomato-salad": (["ビタミンC", "食物繊維"], ["たんぱく質", "カルシウム"]),
    "kinpira-gobo": (["食物繊維", "ビタミンA"], ["たんぱく質", "カルシウム"]),
    "broccoli-salt": (["ビタミンC", "食物繊維", "ビタミンA"], ["たんぱく質"]),
}
QUICK_STAPLE_GRID_COLS = 4
QUICK_STAPLE_INGREDIENTS = [
    {"id": "onion", "name": "玉ねぎ", "emoji": "🧅", "category": "農産物（野菜・果物）", "aliases": ["たまねぎ"]},
    {"id": "potato", "name": "じゃがいも", "emoji": "🥔", "category": "農産物（野菜・果物）", "aliases": ["ジャガイモ"]},
    {"id": "carrot", "name": "にんじん", "emoji": "🥕", "category": "農産物（野菜・果物）", "aliases": ["人参"]},
    {"id": "cabbage", "name": "キャベツ", "emoji": "🥬", "category": "農産物（野菜・果物）"},
    {"id": "garlic", "name": "にんにく", "emoji": "🧄", "category": "農産物（野菜・果物）"},
    {"id": "negi", "name": "ねぎ", "emoji": "🌿", "category": "農産物（野菜・果物）", "aliases": ["長ねぎ", "青ねぎ"]},
    {"id": "moyashi", "name": "もやし", "emoji": "🌱", "category": "農産物（野菜・果物）"},
    {"id": "mushroom", "name": "きのこ", "emoji": "🍄", "category": "農産物（野菜・果物）", "aliases": ["しめじ", "えのき"]},
    {"id": "egg", "name": "卵", "emoji": "🥚", "category": "畜産物（肉・卵・乳製品）", "aliases": ["たまご"]},
    {"id": "milk", "name": "牛乳", "emoji": "🥛", "category": "畜産物（肉・卵・乳製品）", "aliases": ["ミルク"]},
    {"id": "minced_meat", "name": "ひき肉（牛・豚・鶏）", "emoji": "🍖", "category": "畜産物（肉・卵・乳製品）", "split": False},
    {"id": "ginger", "name": "しょうが", "emoji": "🫚", "category": "農産物（野菜・果物）", "aliases": ["生姜"]},
    {"id": "pork", "name": "豚肉", "emoji": "🐷", "category": "畜産物（肉・卵・乳製品）"},
    {"id": "chicken", "name": "鶏肉", "emoji": "🐔", "category": "畜産物（肉・卵・乳製品）"},
    {"id": "beef", "name": "牛肉", "emoji": "🐮", "category": "畜産物（肉・卵・乳製品）"},
    {"id": "tofu", "name": "豆腐", "emoji": "🫘", "category": "加工食品・その他", "aliases": ["絹豆腐", "木綿豆腐"]},
    {"id": "rice", "name": "米", "emoji": "🍚", "label": "お米", "category": "加工食品・その他", "aliases": ["お米", "ご飯", "ごはん"]},
    {"id": "pasta", "name": "パスタ", "emoji": "🍝", "category": "加工食品・その他", "aliases": ["スパゲッティ"]},
    {"id": "bread", "name": "食パン", "emoji": "🍞", "category": "加工食品・その他", "aliases": ["パン"]},
    {"id": "salmon", "name": "鮭", "emoji": "🐟", "category": "水産物（魚介類）", "aliases": ["生鮭", "サケ", "しゃけ"]},
]


def canonicalize_seasoning_name(name):
    text = str(name or "").strip()
    return SEASONING_NAME_ALIASES.get(text, text)


def normalize_owned_seasonings(names):
    allowed = set(STAPLE_SEASONING_KEYS)
    out = []
    seen = set()
    for raw in names or []:
        name = canonicalize_seasoning_name(raw)
        if name not in allowed or name in seen:
            continue
        seen.add(name)
        out.append(name)
    return out


def extra_seasoning_options():
    """互換用。その他の常備調味料UIは廃止した。"""
    return []


# ------------------------------------------------------------
# 定番レシピ画像の置き場所（水彩・手書き風イラスト）
#
# 【差し替え手順】
# 1. 推奨: streamlit_app/assets/master_recipes/{レシピID}.png
#    例: ginger-pork.png, curry-rice.png, tomato-pasta.png
# 2. または streamlit_app/assets/images/{レシピID}.jpg / .png
# 3. ローカルファイルが無いときだけ、下の image_url（水彩イラストURL）を使う
# ------------------------------------------------------------
_APP_DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(_APP_DIR, "assets")
ASSETS_IMAGES_DIR = os.path.join(ASSETS_DIR, "images")
MASTER_ILLUSTRATION_DIR = os.path.join(ASSETS_DIR, "master_recipes")
DEFAULT_RECIPE_IMAGE_NAME = "default.jpg"
DEFAULT_RECIPE_IMAGE_URL = ""


def _ensure_assets_images_dir():
    os.makedirs(ASSETS_IMAGES_DIR, exist_ok=True)
    return ASSETS_IMAGES_DIR


def _default_recipe_image_path():
    """読み込み失敗時は水彩イラストを使う。無ければ紙色のプレースホルダ。"""
    for name in ("ginger-pork.png", "tomato-pasta.png", "curry-rice.png"):
        path = os.path.join(MASTER_ILLUSTRATION_DIR, name)
        if os.path.isfile(path):
            return path
    _ensure_assets_images_dir()
    path = os.path.join(ASSETS_IMAGES_DIR, DEFAULT_RECIPE_IMAGE_NAME)
    if os.path.isfile(path):
        return path
    try:
        img = Image.new("RGB", (1200, 900), (250, 244, 234))
        img.save(path, "JPEG", quality=85)
    except Exception:
        return ""
    return path


def _local_recipe_image(recipe_id, folder):
    """指定フォルダ内の {id}.jpg / .png などを返す。"""
    rid = str(recipe_id or "").strip()
    if not rid or not folder:
        return ""
    for ext in (".jpg", ".jpeg", ".png", ".webp"):
        path = os.path.join(folder, rid + ext)
        if os.path.isfile(path):
            return path
    return ""


def master_illustration_path(master):
    """カード／詳細用の画像ソース。

    優先順位:
      1. assets/images/{id}.jpg など（自分で置いた画像）
      2. assets/master_recipes/{id}.png（水彩・手書き風イラスト）
      3. MASTER_RECIPES の image_url（水彩イラストの外部URL）
      4. 他レシピの水彩イラスト、または紙色のプレースホルダ
    """
    master = master or {}
    rid = master.get("id")
    _ensure_assets_images_dir()
    custom = _local_recipe_image(rid, ASSETS_IMAGES_DIR)
    if custom:
        return custom
    watercolor = _local_recipe_image(rid, MASTER_ILLUSTRATION_DIR)
    if watercolor:
        return watercolor
    url = str(master.get("image_url") or "").strip()
    if url:
        return url
    fallback = _default_recipe_image_path()
    return fallback or DEFAULT_RECIPE_IMAGE_URL


def _st_image_responsive(src, caption=""):
    """縦横比を保ったまま幅いっぱいに表示する。"""
    kwargs = {}
    if caption:
        kwargs["caption"] = caption
    try:
        st.image(src, use_container_width=True, **kwargs)
        return True
    except TypeError:
        try:
            st.image(src, width="stretch", **kwargs)
            return True
        except Exception:
            return False
    except Exception:
        return False


def show_recipe_picture(src, caption=""):
    """レシピ画像。壊れたURLや欠ファイルは初期画像へフォールバックする。"""
    seen = []
    for candidate in (
        src,
        DEFAULT_RECIPE_IMAGE_URL,
        _default_recipe_image_path(),
    ):
        text = str(candidate or "").strip()
        if not text or text in seen:
            continue
        seen.append(text)
        if not text.startswith(("http://", "https://")) and not os.path.isfile(text):
            continue
        if _st_image_responsive(text, caption=caption):
            return
    st.caption("料理画像を表示できませんでした。")


import master_catalog as _master_catalog_mod


def _bind_latest_master_catalog():
    """Streamlit が古い master_catalog を掴んでいるとき、朝食メニュー定義へ差し替える。"""
    global MASTER_RECIPES, QUICK_MEAL_PLANS
    global find_recipe_in_catalog, is_calendar_only_recipe
    global iter_gallery_recipes, iter_quick_meal_plans
    global iter_quick_meal_components, quick_meal_set_slot
    global _master_catalog_mod
    needs_reload = not hasattr(_master_catalog_mod, "QUICK_MEAL_PLANS")
    if not hasattr(_master_catalog_mod, "is_calendar_only_recipe"):
        needs_reload = True
    if not hasattr(_master_catalog_mod, "find_recipe_in_catalog"):
        needs_reload = True
    if not hasattr(_master_catalog_mod, "iter_gallery_recipes"):
        needs_reload = True
    if not hasattr(_master_catalog_mod, "iter_quick_meal_plans"):
        needs_reload = True
    if not hasattr(_master_catalog_mod, "iter_quick_meal_components"):
        needs_reload = True
    if getattr(_master_catalog_mod, "MASTER_SIDE_PAIRING_VERSION", 0) < 1:
        needs_reload = True
    if needs_reload:
        _master_catalog_mod = importlib.reload(_master_catalog_mod)
    MASTER_RECIPES = _master_catalog_mod.MASTER_RECIPES
    QUICK_MEAL_PLANS = list(getattr(_master_catalog_mod, "QUICK_MEAL_PLANS", None) or [])
    find_recipe_in_catalog = getattr(
        _master_catalog_mod, "find_recipe_in_catalog", None
    ) or (lambda recipe_id=None, name=None: None)

    def _fallback_is_calendar_only(recipe):
        if not isinstance(recipe, dict):
            return False
        if recipe.get("is_calendar_only"):
            return True
        cat = str(recipe.get("category") or "").strip().lower()
        return cat in {"quick_meal", "quick-meal"}

    is_calendar_only_recipe = getattr(
        _master_catalog_mod, "is_calendar_only_recipe", None
    ) or _fallback_is_calendar_only
    iter_quick_meal_plans = getattr(
        _master_catalog_mod, "iter_quick_meal_plans", None
    ) or (lambda: list(QUICK_MEAL_PLANS))
    iter_gallery_recipes = getattr(
        _master_catalog_mod, "iter_gallery_recipes", None
    ) or (
        lambda recipes=None: [
            m
            for m in (MASTER_RECIPES if recipes is None else recipes)
            if not is_calendar_only_recipe(m)
        ]
    )
    quick_meal_set_slot = getattr(_master_catalog_mod, "quick_meal_set_slot", None) or (
        lambda recipe: str((recipe or {}).get("set_slot") or "combo")
    )
    iter_quick_meal_components = getattr(
        _master_catalog_mod, "iter_quick_meal_components", None
    ) or (
        lambda slot=None: [
            m
            for m in QUICK_MEAL_PLANS
            if quick_meal_set_slot(m) != "combo"
            and (slot is None or quick_meal_set_slot(m) == slot)
        ]
    )


_bind_latest_master_catalog()

if hasattr(_database_mod, "register_master_recipe_catalog"):
    _database_mod.register_master_recipe_catalog(MASTER_RECIPES)


def get_monthly_featured_recipe(year_month=None):
    """現在の年月（または指定年月）の特集レシピを1件返す。詳細＋運営コメント。"""
    _bind_latest_database()
    func = getattr(_database_mod, "get_monthly_featured_recipe", None)
    if func is None:
        return None
    return func(year_month=year_month, catalog=MASTER_RECIPES)


@functools.lru_cache(maxsize=24)
def _file_to_data_uri(path):
    ext = os.path.splitext(path)[1].lower()
    mime = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".gif": "image/gif",
    }.get(ext, "image/jpeg")
    with open(path, "rb") as fh:
        payload = base64.b64encode(fh.read()).decode("ascii")
    return f"data:{mime};base64,{payload}"


def _image_src_for_html(src):
    text = str(src or "").strip()
    if not text:
        return ""
    if text.startswith(("http://", "https://", "data:")):
        return text
    if os.path.isfile(text):
        try:
            return _file_to_data_uri(os.path.abspath(text))
        except OSError:
            return ""
    return ""


def _featured_month_label(featured):
    ym = str((featured or {}).get("target_month") or "")
    parts = ym.split("-")
    if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
        return f"{int(parts[0])}年{int(parts[1]):02d}月"
    return ym or "今月"


def _open_monthly_featured_recipe():
    """特集バナーから、レシピ一覧を経由せず特集ページへ直通する。"""
    featured = get_monthly_featured_recipe()
    rid = str((featured or {}).get("recipe_id") or "").strip()
    if not rid:
        return
    st.session_state[FEATURED_PAGE_KEY] = True
    st.session_state.pop("selected_master_id", None)


def _close_monthly_featured_page():
    st.session_state[FEATURED_PAGE_KEY] = False


def consume_featured_open_request():
    """バナーカードのリンク（?featured=1）を特集ページ表示に変換する。"""
    flag = str(_qp_get("featured") or "").strip().lower()
    if flag in ("1", "true", "open"):
        _open_monthly_featured_recipe()
        _qp_delete("featured")


def render_featured_recipe_page():
    """月イチ特集の専用ページ。レシピタブの一覧は出さない。"""
    featured = get_monthly_featured_recipe()
    st.button("← 戻る", key="featured_page_back", on_click=_close_monthly_featured_page)
    if not featured:
        st.info("今月の特集レシピはまだありません。")
        return
    recipe = featured.get("recipe")
    if not recipe:
        st.warning("特集レシピの詳細を見つけられませんでした。")
        return
    month_label = _featured_month_label(featured)
    st.markdown(f"##### 👑 今月の手作りレシピ（{month_label}）")
    comment = str(featured.get("admin_comment") or "").strip()
    if comment:
        st.info(comment)
    df_inv = get_inventory()
    if df_inv is None:
        df_inv = pd.DataFrame()
    render_master_recipe_detail(recipe, df_inv)


def render_monthly_featured_banner(key_suffix="home", clickable=True, show_button=None):
    """Cookpad の『今週のおすすめ』に近い、月イチ特集の写真バナー。"""
    featured = get_monthly_featured_recipe()
    if not featured:
        return
    recipe = featured.get("recipe") or {"id": featured.get("recipe_id")}
    name = featured.get("recipe_name") or featured.get("recipe_id") or ""
    comment = featured.get("admin_comment") or ""
    src = _image_src_for_html(master_illustration_path(recipe))
    safe_name = html.escape(name)
    safe_comment = html.escape(comment)
    safe_src = html.escape(src, quote=True) if src else ""
    img_html = (
        f'<img src="{safe_src}" alt="{safe_name}">' if safe_src else ""
    )
    card_inner = f"""
  <div class="featured-card">
    {img_html}
    <div class="featured-grad">
      <span class="featured-badge">👑 運営の手作り</span>
      <p class="featured-name">{safe_name}</p>
      <p class="featured-note">{safe_comment}</p>
    </div>
  </div>
    """
    card_html = card_inner
    st.markdown(
        f"""
<div class="featured-home">
  <div class="featured-kicker">今月のおすすめ</div>
  {card_html}
</div>
        """,
        unsafe_allow_html=True,
    )
    if show_button is None:
        show_button = clickable
    if not show_button:
        return
    btn_kwargs = {
        "key": f"featured_open_{key_suffix}",
        "type": "primary",
        "on_click": _open_monthly_featured_recipe,
    }
    try:
        st.button("このレシピを見る", width="stretch", **btn_kwargs)
    except TypeError:
        st.button("このレシピを見る", use_container_width=True, **btn_kwargs)
    st.caption("同じ画面のまま、特集の詳細へ切り替わります。")


def render_monthly_featured_preview():
    render_monthly_featured_banner(key_suffix="preview")


def _apply_master_recipe_sort_meta():
    """ソート・フィルター用の属性が欠けていても一覧が動くように補完する。"""
    for recipe in list(MASTER_RECIPES) + list(QUICK_MEAL_PLANS):
        recipe.setdefault("favorite_count", 0)
        recipe.setdefault("role", "main")
        if not recipe.get("cooking_time"):
            found = re.search(r"(\d+)", str(recipe.get("time") or ""))
            recipe["cooking_time"] = int(found.group(1)) if found else 30
        recipe.setdefault("wash_up_score", 2)
        recipe.setdefault("tool_count", int(recipe.get("wash_up_score") or 2))
        recipe.setdefault("category", "その他")
        recipe.setdefault("prep_tips", "")
        profile = MASTER_NUTRIENT_PROFILES.get(recipe.get("id")) or ([], [])
        if not recipe.get("included_nutrients"):
            recipe["included_nutrients"] = list(profile[0])
        if not recipe.get("missing_nutrients"):
            recipe["missing_nutrients"] = list(profile[1])
        if not str(recipe.get("time") or "").strip():
            recipe["time"] = f"{int(recipe['cooking_time'])}分"
        for ing in recipe.get("ingredients") or []:
            if isinstance(ing, dict):
                ing.setdefault("aliases", [])
                ing.setdefault("substitutes", [])
                ing.setdefault("is_expiring_soon", False)


_apply_master_recipe_sort_meta()


# ============================================================
# プロのまかないコラム
# 本文は「body」を書き換えるだけで更新できます。記事を足すときは
# 同じ形の辞書をリストに追加してください。
#   title    … 一覧に出る見出し
#   category … タグ（基本のキ / 料理の科学 / プロの裏話 など）
#   body     … 開いたときに出る本文
# ============================================================
CHEF_COLUMNS = [
    {
        "id": "sashisuseso",
        "title": "料理の基本『さしすせそ』、順番には理由がある！",
        "category": "基本のキ",
        "body": (
            "現場で最初に叩き込まれたのが、調味料は「さ・し・す・せ・そ」の順、ということです。\n"
            "砂糖 → 塩 → 酢 → 醤油 → 味噌。砂糖は分子が大きくて味が染みにくいので先に入れる。"
            "味噌は香りが飛びやすいから、最後にさっと。\n"
            "家でもこの順番を守るだけで、煮物の味が一段と落ち着きます。"
            "（ここを、ご自身の言葉に書き換えてください）"
        ),
    },
    {
        "id": "maillard",
        "title": "なぜお肉に焼き目がつくと美味しく感じるの？",
        "category": "料理の科学",
        "body": (
            "あの香ばしさの正体は、メイラード反応です。アミノ酸と糖が、だいたい160℃以上で"
            "結び付いて、茶色い焼き色と香りの分子が生まれます。\n"
            "だから水気が残ったまま焼くと蒸れて、いつまでも色が付かない。"
            "焼く前にペーパータオルで拭く、詰め込まない、強火で焦がさない。"
            "プロの「焼き目」は、センスというより温度管理です。\n"
            "（ここを、ご自身の言葉に書き換えてください）"
        ),
    },
    {
        "id": "frozen-foods",
        "title": "ぶっちゃけ、プロの料理人も冷凍食品って食べるの？",
        "category": "プロの裏話",
        "body": (
            "食べます。というか、厨房でも普通に使います。枝豆、うどん、ほうれん草、"
            "しっかり凍結された魚介。品質が安定していて、仕込みの手数を減らしてくれます。\n"
            "恥ずかしいことでも、手抜きでもない。プロは「どこに手間を残すか」を選んでいるだけです。"
            "家でも、冷凍の味方を上手に使った人が、結局いちばん長く料理を続けます。\n"
            "（ここを、ご自身の言葉に書き換えてください）"
        ),
    },
]


def _chef_column_categories():
    cats = []
    for item in CHEF_COLUMNS:
        cat = str(item.get("category") or "").strip()
        if cat and cat not in cats:
            cats.append(cat)
    return cats


def render_chef_column_article(item):
    title = str(item.get("title") or "").strip() or "無題"
    category = str(item.get("category") or "").strip() or "コラム"
    body = str(item.get("body") or "").strip() or "（本文はまだありません）"
    safe_cat = (
        category.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    )
    safe_body = (
        body.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    )
    with st.expander(f"[{category}]  {title}", expanded=False):
        st.markdown(
            f'<span class="chef-tag">[{safe_cat}]</span>',
            unsafe_allow_html=True,
        )
        st.markdown(
            f'<div class="chef-column-body">{safe_body}</div>',
            unsafe_allow_html=True,
        )


def render_chef_column_page():
    """元プロ料理人のコラム。カテゴリは st.tabs、記事は expander。"""
    st.header("✍️ プロのまかないコラム")
    st.caption("厨房にいた人間が、自分の言葉で書く小さな読み物です。レシピ検索とは別の、息抜き用のページ。")
    labels = ["すべて"] + _chef_column_categories()
    tabs = st.tabs(labels)
    for tab, label in zip(tabs, labels):
        with tab:
            items = [
                item
                for item in CHEF_COLUMNS
                if label == "すべて" or str(item.get("category") or "").strip() == label
            ]
            if not items:
                st.caption("このカテゴリの記事はまだありません。")
                continue
            for item in items:
                render_chef_column_article(item)


def persist_user_profile():
    """パーソナル設定（調理スキル・カロリー上限・評価・調味料）をDBへ保存する。"""
    global save_user_profile, load_user_profile
    _bind_latest_database()
    payload = {
        "gender": st.session_state.get("user_gender"),
        "age_group": st.session_state.get("user_age_group"),
        "activity_level": st.session_state.get("user_activity_level"),
        "cooking_skill": st.session_state.get("cooking_skill") or "普通",
        "daily_calorie_limit": st.session_state.get("daily_calorie_limit") or None,
        "calorie_target_is_manual": bool(st.session_state.get("calorie_target_is_manual")),
        "recipe_feedback": st.session_state.get("recipe_feedback") or [],
        "owned_seasonings": st.session_state.get("owned_seasonings"),
        "last_servings": st.session_state.get("last_servings") or MASTER_DEFAULT_SERVINGS,
        "diet_prefs": {
            "allergies": st.session_state.get("allergies") or "",
            "diet_restrictions": list(st.session_state.get("diet_restrictions") or []),
            "health_styles": list(st.session_state.get("health_styles") or []),
            "life_stage_needs": [],
            "pet_share": [],
            "meal_styles": list(st.session_state.get("meal_styles") or []),
            "household_ng": list(st.session_state.get("household_ng") or []),
            "household_custom": list(st.session_state.get("household_custom") or []),
            "monthly_food_budget": int(
                st.session_state.get("monthly_food_budget")
                or DEFAULT_MONTHLY_FOOD_BUDGET
            ),
            "taste_profile": _kitchen_assist.normalize_taste_profile(
                st.session_state.get("taste_profile")
            ),
            "priority_consume_names": list(
                st.session_state.get("priority_consume_names") or []
            ),
        },
    }
    sanitizer = getattr(_database_mod, "sanitize_diet_prefs", None)
    if sanitizer:
        payload["diet_prefs"] = sanitizer(payload["diet_prefs"])

    def _call(func):
        params = inspect.signature(func).parameters
        has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
        accepted = payload if has_var_kw else {k: v for k, v in payload.items() if k in params}
        func(**accepted)

    try:
        _call(save_user_profile)
        return
    except TypeError:
        pass
    importlib.reload(_database_mod)
    save_user_profile = _database_mod.save_user_profile
    load_user_profile = _database_mod.load_user_profile
    _call(save_user_profile)


def _household_prefs_from_session():
    try:
        budget = int(
            st.session_state.get("monthly_food_budget") or DEFAULT_MONTHLY_FOOD_BUDGET
        )
    except (TypeError, ValueError):
        budget = DEFAULT_MONTHLY_FOOD_BUDGET
    return {
        "owned_seasonings": list(st.session_state.get("owned_seasonings") or []),
        "monthly_food_budget": budget,
        "household_ng": list(st.session_state.get("household_ng") or []),
        "household_custom": list(st.session_state.get("household_custom") or []),
        "allergies": str(st.session_state.get("allergies") or ""),
    }


def _household_prefs_sig(prefs):
    payload = prefs if isinstance(prefs, dict) else {}
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)


def apply_household_prefs_to_session(prefs):
    """グループ共通の世帯設定をウィジェット用 session に写す。"""
    prefs = prefs if isinstance(prefs, dict) else {}
    ng = normalize_household_ng_labels(prefs.get("household_ng") or [])
    custom = normalize_household_custom_labels(prefs.get("household_custom") or [])
    st.session_state["household_ng"] = ng
    st.session_state["household_custom"] = custom
    for item in HOUSEHOLD_NG_OPTIONS:
        st.session_state[household_flag_key("ng", item)] = item in ng
    for item in HOUSEHOLD_CUSTOM_OPTIONS:
        st.session_state[household_flag_key("custom", item)] = item in custom
    owned = normalize_owned_seasonings(
        prefs.get("owned_seasonings")
        if prefs.get("owned_seasonings") is not None
        else DEFAULT_OWNED_SEASONINGS
    )
    st.session_state["owned_seasonings"] = owned
    owned_set = set(owned)
    for name in STAPLE_SEASONING_KEYS:
        st.session_state[f"seasoning_flag_{name}"] = name in owned_set
    try:
        budget = int(prefs.get("monthly_food_budget") or DEFAULT_MONTHLY_FOOD_BUDGET)
    except (TypeError, ValueError):
        budget = DEFAULT_MONTHLY_FOOD_BUDGET
    st.session_state["monthly_food_budget"] = budget
    st.session_state["allergies"] = str(prefs.get("allergies") or "")
    st.session_state["_household_db_sig"] = _household_prefs_sig(
        _household_prefs_from_session()
    )


def hydrate_household_prefs_from_db():
    """他メンバーの更新を、未編集なら取り込む。"""
    if not st.session_state.get("auth_user_id"):
        return
    try:
        prefs = load_household_prefs()
    except Exception:
        return
    db_sig = _household_prefs_sig(prefs)
    last = st.session_state.get("_household_db_sig")
    if last == db_sig:
        return
    local = _household_prefs_from_session()
    if last and _household_prefs_sig(local) != last:
        return
    apply_household_prefs_to_session(prefs)


def persist_household_prefs_from_session():
    prefs = _household_prefs_from_session()
    try:
        saved = save_household_prefs(prefs)
        st.session_state["_household_db_sig"] = _household_prefs_sig(
            saved if isinstance(saved, dict) else prefs
        )
    except Exception:
        pass


def hydrate_meal_calendar_from_db():
    uid = st.session_state.get("auth_user_id")
    if not uid:
        return
    try:
        state = load_meal_calendar_state()
    except Exception:
        return
    token = state.get("sync_token") or ""
    first = st.session_state.get("calendar_loaded_for") != uid
    if not first and st.session_state.get("_cal_local_dirty"):
        return
    if not first and token == st.session_state.get("_cal_sync_token"):
        return
    if state.get("plan"):
        st.session_state["meal_calendar_plan"] = state["plan"]
    elif first:
        st.session_state.pop("meal_calendar_plan", None)
    st.session_state["meal_calendar_shared"] = bool(state.get("shared"))
    st.session_state["_cal_saved_shared"] = bool(state.get("shared"))
    st.session_state["_cal_sync_token"] = token
    st.session_state["calendar_loaded_for"] = uid
    st.session_state["_cal_local_dirty"] = False


def persist_meal_calendar_plan(plan=None, shared=None):
    if plan is None:
        plan = st.session_state.get("meal_calendar_plan")
    if shared is None:
        shared = bool(st.session_state.get("meal_calendar_shared"))
    if isinstance(plan, dict):
        st.session_state["meal_calendar_plan"] = plan
    st.session_state["_cal_saved_shared"] = bool(shared)
    try:
        state = save_meal_calendar(plan, shared=bool(shared))
    except Exception:
        state = {}
    st.session_state["_cal_sync_token"] = state.get("sync_token") or ""
    st.session_state["_cal_saved_shared"] = bool(state.get("shared", shared))
    st.session_state["_cal_local_dirty"] = False
    st.session_state["calendar_loaded_for"] = st.session_state.get("auth_user_id")
    return state


def household_ng_alias_map():
    base = DIET_NG_ALIASES if isinstance(globals().get("DIET_NG_ALIASES"), dict) else {}
    milk_aliases = list(
        base.get("乳（牛乳・乳製品）")
        or base.get("乳")
        or ["牛乳", "ミルク", "生クリーム", "チーズ", "バター", "ヨーグルト", "脱脂粉乳", "練乳", "乳製品"]
    )
    peanut_aliases = list(
        base.get("落花生（ピーナッツ）")
        or base.get("落花生")
        or ["落花生", "ピーナッツ", "ピーナツ"]
    )
    return {
        "卵": list(base.get("卵") or ["卵", "たまご", "玉子", "卵黄", "卵白", "マヨネーズ"]),
        "乳（牛乳・乳製品）": milk_aliases,
        "小麦": list(
            base.get("小麦")
            or ["小麦", "小麦粉", "パン粉", "パスタ", "スパゲッティ", "うどん", "パン"]
        ),
        "そば": list(base.get("そば") or ["そば", "蕎麦"]),
        "落花生（ピーナッツ）": peanut_aliases,
        "えび": list(base.get("えび") or ["えび", "エビ", "海老"]),
        "かに": list(base.get("かに") or ["かに", "カニ", "蟹", "カニカマ"]),
        "くるみ": list(base.get("くるみ") or ["くるみ", "クルミ", "胡桃"]),
        "カシューナッツ": list(
            base.get("カシューナッツ") or ["カシューナッツ", "カシュー", "かしゅー"]
        ),
    }


def household_flag_key(kind, item):
    return f"hh_{kind}_{item}"


def normalize_household_ng_labels(items):
    mapped = []
    for item in items or []:
        label = _LEGACY_HOUSEHOLD_NG_MAP.get(item, item)
        if label in HOUSEHOLD_NG_OPTIONS and label not in mapped:
            mapped.append(label)
    return mapped


def migrate_household_ng_from_legacy():
    mapped = []
    for item in list(st.session_state.get("household_ng") or []) + list(
        st.session_state.get("diet_restrictions") or []
    ):
        label = _LEGACY_HOUSEHOLD_NG_MAP.get(item, item)
        if label in HOUSEHOLD_NG_OPTIONS and label not in mapped:
            mapped.append(label)
    return mapped


def normalize_household_custom_labels(items):
    mapped = []
    for item in items or []:
        label = _LEGACY_HOUSEHOLD_CUSTOM_MAP.get(item, item)
        if label in HOUSEHOLD_CUSTOM_OPTIONS and label not in mapped:
            mapped.append(label)
    return mapped


def migrate_household_custom_from_legacy():
    mapped = []
    health = st.session_state.get("health_styles") or []
    existing = list(st.session_state.get("household_custom") or [])
    if (
        "減塩意識（塩分控えめ）" in existing
        or "減塩意識" in existing
        or "減塩" in health
    ):
        mapped.append("減塩意識（塩分控えめ）")
    if (
        "筋トレ・高タンパク" in existing
        or "筋トレ/高タンパク" in existing
        or "筋トレ（高タンパク）" in health
        or "高タンパク" in (st.session_state.get("meal_styles") or [])
    ):
        mapped.append("筋トレ・高タンパク")
    if (
        "糖質オフ（ロカボ）" in existing
        or "糖質オフ" in existing
        or "糖質制限" in health
        or "低糖質" in (st.session_state.get("meal_styles") or [])
    ):
        mapped.append("糖質オフ（ロカボ）")
    if "子供向け（マイルド）" in existing or "子供向け" in existing:
        mapped.append("子供向け（マイルド）")
    return normalize_household_custom_labels(mapped)


def ensure_household_flag_state():
    """チェックボックス用キーを、保存済み世帯設定から初期化する。"""
    ng = normalize_household_ng_labels(st.session_state.get("household_ng") or [])
    if not st.session_state.get("_hh_ng_keys_migrated_v4"):
        for old, new in _LEGACY_HOUSEHOLD_NG_MAP.items():
            old_key = household_flag_key("ng", old)
            if old_key in st.session_state:
                if st.session_state.get(old_key) and new and new not in ng:
                    ng.append(new)
                if old != new:
                    st.session_state.pop(old_key, None)
        for dropped in _DROPPED_HOUSEHOLD_NG:
            st.session_state.pop(household_flag_key("ng", dropped), None)
        st.session_state["_hh_ng_keys_migrated_v4"] = True
    if not ng:
        ng = migrate_household_ng_from_legacy()
    st.session_state["household_ng"] = normalize_household_ng_labels(ng)
    custom = normalize_household_custom_labels(st.session_state.get("household_custom") or [])
    if not st.session_state.get("_hh_custom_keys_migrated_v3"):
        for old, new in _LEGACY_HOUSEHOLD_CUSTOM_MAP.items():
            old_key = household_flag_key("custom", old)
            if old_key in st.session_state:
                if st.session_state.get(old_key) and new and new not in custom:
                    custom.append(new)
                st.session_state.pop(old_key, None)
        for dropped in _DROPPED_HOUSEHOLD_CUSTOM:
            st.session_state.pop(household_flag_key("custom", dropped), None)
        st.session_state["_hh_custom_keys_migrated_v3"] = True
        st.session_state.pop("_hh_custom_keys_migrated", None)
    if not custom:
        custom = migrate_household_custom_from_legacy()
    st.session_state["household_custom"] = custom
    for item in HOUSEHOLD_NG_OPTIONS:
        key = household_flag_key("ng", item)
        if key not in st.session_state:
            st.session_state[key] = item in (st.session_state.get("household_ng") or [])
    for item in HOUSEHOLD_CUSTOM_OPTIONS:
        key = household_flag_key("custom", item)
        if key not in st.session_state:
            st.session_state[key] = item in (st.session_state.get("household_custom") or [])


def collect_household_flags(kind, options):
    return [item for item in options if st.session_state.get(household_flag_key(kind, item))]


def sync_household_prefs():
    """世帯チェックを検索除外・AI制約・注記用の session に写す。"""
    ng = collect_household_flags("ng", HOUSEHOLD_NG_OPTIONS)
    custom = collect_household_flags("custom", HOUSEHOLD_CUSTOM_OPTIONS)
    st.session_state["household_ng"] = ng
    st.session_state["household_custom"] = custom
    mapped_diet = []
    for item in ng:
        mapped = HOUSEHOLD_NG_TO_DIET.get(item, item)
        if mapped and mapped not in mapped_diet:
            mapped_diet.append(mapped)
    extra = [
        x
        for x in (st.session_state.get("diet_restrictions") or [])
        if x not in HOUSEHOLD_NG_OPTIONS
        and x not in HOUSEHOLD_NG_TO_DIET.values()
        and x not in _DROPPED_NG_DIET_LABELS
        and x not in mapped_diet
    ]
    st.session_state["diet_restrictions"] = mapped_diet + extra
    health = [
        x
        for x in (st.session_state.get("health_styles") or [])
        if x not in {"減塩", "筋トレ（高タンパク）", "糖質制限"}
    ]
    if (
        "減塩意識（塩分控えめ）" in custom or "減塩意識" in custom
    ) and "減塩" not in health:
        health.append("減塩")
    if "筋トレ・高タンパク" in custom and "筋トレ（高タンパク）" not in health:
        health.append("筋トレ（高タンパク）")
    if "糖質オフ（ロカボ）" in custom and "糖質制限" not in health:
        health.append("糖質制限")
    st.session_state["health_styles"] = health
    st.session_state["life_stage_needs"] = []
    st.session_state["pet_share"] = []
    mapped = sync_health_styles_to_meal_styles()
    if "子供向け（マイルド）" in custom and "子供向け（マイルド）" not in mapped:
        mapped.append("子供向け（マイルド）")
        st.session_state["meal_styles"] = mapped
    return mapped


def sync_health_styles_to_meal_styles():
    """ヘルスケア選択を既存の meal_styles 値へ写す。"""
    mapped = []
    for item in st.session_state.get("health_styles") or []:
        style = HEALTH_STYLE_TO_MEAL_STYLE.get(item, item)
        if style and style not in mapped:
            mapped.append(style)
    if "ヴィーガン" in (st.session_state.get("diet_restrictions") or []) and "ヴィーガン" not in mapped:
        mapped.append("ヴィーガン")
    st.session_state["meal_styles"] = mapped
    return mapped


def current_recipe_prefs(cooking_time=None, meal_slots=None):
    limit = st.session_state.get("daily_calorie_limit") or 0
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = 0
    styles = sync_household_prefs()
    allergy_text = st.session_state.get("allergies") or ""
    hh_tokens = current_household_ng_tokens()
    if hh_tokens:
        extra = "、".join(hh_tokens)
        allergy_text = "、".join(p for p in (allergy_text, extra) if p)
    return RecipePrefs(
        servings=st.session_state.get("recipe_servings") or "2人分",
        meal_slots=meal_slots or st.session_state.get("recipe_meal_slots") or list(DEFAULT_MEAL_SLOTS),
        allergies=allergy_text,
        meal_styles=list(styles),
        owned_seasonings=list(st.session_state.get("owned_seasonings") or []),
        staple_type=st.session_state.get("recipe_staple_type") or "指定なし",
        cooking_time=cooking_time
        or st.session_state.get("recipe_cooking_time")
        or "20〜30分",
        cooking_skill=st.session_state.get("cooking_skill") or "普通",
        daily_calorie_limit=limit or None,
        past_feedback=list(st.session_state.get("recipe_feedback") or []),
        diet_restrictions=list(st.session_state.get("diet_restrictions") or []),
        life_stage_needs=[],
        pet_share=[],
        household_custom=list(st.session_state.get("household_custom") or []),
    )


_DIET_STRICT_LABELS = {
    "卵",
    "乳",
    "乳（牛乳・乳製品）",
    "小麦",
    "えび",
    "かに",
    "落花生",
    "落花生（ピーナッツ）",
    "そば",
    "くるみ",
    "カシューナッツ",
    "ヴィーガン",
}


def _food_name_hits_token(name, token):
    """食材名が NG トークンに当たるか。1文字トークンは完全一致のみ。"""
    raw_name = str(name or "").strip()
    raw_tok = str(token or "").strip()
    if not raw_name or not raw_tok:
        return False
    if names_match_ingredient(raw_name, raw_tok):
        return True
    compact_name = re.sub(r"\s+", "", raw_name)
    compact_tok = re.sub(r"\s+", "", raw_tok)
    if len(compact_tok) >= 2 and compact_tok in compact_name:
        return True
    if len(compact_name) >= 2 and compact_name in compact_tok:
        return True
    return False


def _iter_payload_ingredients(payload):
    if not isinstance(payload, dict):
        return
    for key in ("ingredients", "used_ingredients"):
        for ing in payload.get(key) or []:
            yield ing
    for dish in payload.get("dishes") or []:
        if not isinstance(dish, dict):
            continue
        for ing in dish.get("used_ingredients") or []:
            yield ing
        for ing in dish.get("ingredients") or []:
            yield ing


def _ingredient_display_name(ing):
    if isinstance(ing, dict):
        return str(ing.get("name") or ing.get("item") or ing.get("item_name") or "").strip()
    return str(ing or "").strip()


def _ingredient_alias_names(ing):
    names = []
    primary = _ingredient_display_name(ing)
    if primary:
        names.append(primary)
    if not isinstance(ing, dict):
        return names
    for alias in ing.get("aliases") or []:
        text = str(alias or "").strip()
        if text and text not in names:
            names.append(text)
    return names


def _ingredient_substitute_names(ing):
    if not isinstance(ing, dict):
        return []
    names = []
    for sub in ing.get("substitutes") or []:
        text = str(sub or "").strip()
        if text and text not in names:
            names.append(text)
    return names


def collect_recipe_food_names(payload, include_substitutes=False):
    names = []
    if isinstance(payload, dict):
        for key in ("name", "recipe_name"):
            text = str(payload.get(key) or "").strip()
            if text:
                names.append(text)
        for dish in payload.get("dishes") or []:
            if isinstance(dish, dict):
                text = str(dish.get("recipe_name") or "").strip()
                if text:
                    names.append(text)
    for ing in _iter_payload_ingredients(payload):
        names.extend(_ingredient_alias_names(ing))
        if include_substitutes:
            names.extend(_ingredient_substitute_names(ing))
    seen = set()
    out = []
    for name in names:
        if name and name not in seen:
            seen.add(name)
            out.append(name)
    return out


def current_household_ng_tokens():
    names = []
    seen = set()
    aliases = household_ng_alias_map()

    def add(item):
        text = str(item or "").strip()
        if text and text not in seen:
            seen.add(text)
            names.append(text)

    for label in st.session_state.get("household_ng") or []:
        add(label)
        for alias in aliases.get(label) or []:
            add(alias)
    return names


def current_diet_ng_tokens():
    names = expand_ng_food_labels(
        st.session_state.get("allergies") or "",
        st.session_state.get("diet_restrictions") or [],
    )
    seen = set(names)
    for token in current_household_ng_tokens():
        if token not in seen:
            seen.add(token)
            names.append(token)
    return names


def _names_hit_tokens(names, tokens):
    hits = []
    seen = set()
    for name in names:
        for tok in tokens:
            if _food_name_hits_token(name, tok):
                if name not in seen:
                    seen.add(name)
                    hits.append(name)
                break
    return hits


def evaluate_diet_for_payload(payload):
    """世帯の絶対NGとその他NGは完全除外。"""
    ng_tokens = current_diet_ng_tokens()
    names = collect_recipe_food_names(payload, include_substitutes=False)
    exclude_hits = _names_hit_tokens(names, ng_tokens) if ng_tokens else []
    return {
        "exclude": bool(exclude_hits),
        "exclude_hits": exclude_hits,
        "required_swaps": [],
        "pet_hits": [],
        "pet_unsafe": False,
    }


def evaluate_diet_for_master(master):
    return evaluate_diet_for_payload(master or {})


def _payload_has_food(payload, tokens):
    return bool(_names_hit_tokens(collect_recipe_food_names(payload), tokens))


def main_nav_options():
    opts = [
        NAV_INVENTORY,
        NAV_RECIPE,
        NAV_COLUMN,
        NAV_SHOP,
        NAV_CALENDAR,
        NAV_NUTRITION,
        NAV_MYPAGE,
        NAV_EXPENSE,
    ]
    if st.session_state.get("is_admin"):
        opts.append(NAV_ADMIN)
    return opts


PENDING_MAIN_NAV_KEY = "pending_main_nav"
PENDING_RECIPE_SUB_NAV_KEY = "pending_recipe_sub_nav"


def apply_pending_nav():
    """keyed ナビのウィジェットを描く前に、予約済みの画面遷移を反映する。"""
    pending_main = st.session_state.pop(PENDING_MAIN_NAV_KEY, None)
    if pending_main:
        st.session_state["main_nav"] = pending_main
    pending_sub = st.session_state.pop(PENDING_RECIPE_SUB_NAV_KEY, None)
    if pending_sub:
        st.session_state["recipe_sub_nav"] = pending_sub


def request_nav(main_nav=None, recipe_sub_nav=None):
    """描画後の直接代入を避け、次ランのウィジェット生成前に遷移する。"""
    if main_nav:
        st.session_state[PENDING_MAIN_NAV_KEY] = main_nav
    if recipe_sub_nav:
        st.session_state[PENDING_RECIPE_SUB_NAV_KEY] = recipe_sub_nav


def stay_on_recipe_screen(sub_nav=None):
    """レシピ画面に留まる。main_nav ウィジェット生成後の直接代入はしない。"""
    request_nav(NAV_RECIPE, sub_nav)


def go_to_recipe_gallery():
    """在庫画面のボタン on_click 用。コールバックはウィジェット生成前に走る。"""
    st.session_state["main_nav"] = NAV_RECIPE
    st.session_state["recipe_sub_nav"] = RECIPE_SUB_MASTER


def render_recipe_sub_nav():
    """在庫マッチ / 履歴 / 残り物アレンジを keyed ナビで保持する。"""
    legacy = {
        "📖 定番レシピ": RECIPE_SUB_MASTER,
        "🪄 残り物でAI提案": RECIPE_SUB_AI,
    }
    current = st.session_state.get("recipe_sub_nav")
    if current in legacy:
        st.session_state["recipe_sub_nav"] = legacy[current]
    options = [RECIPE_SUB_MASTER, RECIPE_SUB_HISTORY, RECIPE_SUB_AI]
    if st.session_state.get("recipe_sub_nav") not in options:
        st.session_state["recipe_sub_nav"] = RECIPE_SUB_MASTER
    if hasattr(st, "segmented_control"):
        try:
            st.segmented_control(
                "レシピメニュー",
                options=options,
                key="recipe_sub_nav",
            )
            return
        except TypeError:
            st.segmented_control("レシピメニュー", options=options, key="recipe_sub_nav")
            return
    st.radio("レシピメニュー", options=options, key="recipe_sub_nav", horizontal=True)


def render_main_nav():
    """st.tabs は rerun で先頭タブに戻るため、keyed なナビで画面を保持する。"""
    apply_pending_nav()
    options = main_nav_options()
    st.session_state.pop("nutrition_handoff", None)
    if st.session_state.get("main_nav") == "🍳 AIレシピ提案":
        st.session_state["main_nav"] = NAV_RECIPE
    if st.session_state.get("main_nav") not in options:
        st.session_state["main_nav"] = NAV_INVENTORY
    if hasattr(st, "segmented_control"):
        try:
            st.segmented_control(
                "メインメニュー",
                options=options,
                key="main_nav",
                label_visibility="collapsed",
            )
            return
        except TypeError:
            st.segmented_control("メインメニュー", options=options, key="main_nav")
            return
    st.radio(
        "メインメニュー",
        options=options,
        key="main_nav",
        horizontal=True,
        label_visibility="collapsed",
    )


def _is_streamlit_flow_control(exc):
    names = {cls.__name__ for cls in type(exc).__mro__}
    return bool(names & {"RerunException", "StopException", "RerunData"})


def _safe_render(label, fn, *args, **kwargs):
    """ページ描画の例外で白画面にしない。st.rerun / st.stop は通す。"""
    try:
        fn(*args, **kwargs)
    except Exception as exc:
        if _is_streamlit_flow_control(exc):
            raise
        st.error(f"{label}の表示に失敗しました。もう一度タブを開くか、ページを再読み込みしてください。")
        st.exception(exc)


def _inventory_qty_is_blank(row):
    helper = globals().get("inventory_quantity_is_unspecified") or _inventory_quantity_is_unspecified_fallback
    return helper(row.get("quantity"))


def format_stock_label(row):
    has_stock = bool(row.get("has_stock", 1))
    if not has_stock:
        return "なし"
    if _inventory_qty_is_blank(row):
        return "あり（数量未定）"
    unit = str(row.get("unit") or "").strip()
    return f"{format_qty(row.get('quantity'))}{unit}"


def _strip_duplicate_unit_text(text):
    """`1/2個(約100g)個` や `50ml本` のような二重単位を落とす。"""
    t = str(text or "").strip()
    if not t:
        return t
    t = re.sub(r"(個|本|枚|匹|缶|瓶|箱|パック|袋|丁|玉|房)(\s*)\1+", r"\1", t)
    t = re.sub(r"(個)(\([^)]*\))\1", r"\1\2", t)
    t = re.sub(r"(ml|mL|g|kg|L)(本|個|パック|袋|瓶|缶)$", r"\1", t)
    return t


def _ingredient_amount_label(ing):
    if not isinstance(ing, dict):
        return _strip_duplicate_unit_text(ing)
    row = sanitize_ingredient_amount(ing)
    disp = str(row.get("display_amount") or "").strip()
    if disp:
        return _strip_duplicate_unit_text(disp)
    qty = row.get("quantity")
    if qty in (None, ""):
        qty = row.get("used_quantity")
    if qty in (None, ""):
        return ""
    unit = str(row.get("unit") or "").strip()
    if str(qty) in ("少々", "適量", "適宜") or not unit:
        return _strip_duplicate_unit_text(qty)
    qty_text = str(qty)
    if unit and (qty_text.endswith(unit) or re.search(rf"{re.escape(unit)}$", qty_text)):
        return _strip_duplicate_unit_text(qty_text)
    return _strip_duplicate_unit_text(f"{qty_text}{unit}")


def format_shortage_label(item):
    """不足表示。単位不一致や異常に大きい数量は数値を出さず『数量不足』にとどめる。"""
    name = item.get("name") or ""
    reason = item.get("reason") or ""
    qty = item.get("need_qty")
    if qty in (None, ""):
        qty = item.get("quantity")
    unit = str(item.get("need_unit") or item.get("unit") or "").strip()
    try:
        qn = float(qty)
    except (TypeError, ValueError):
        qn = 0
    count_units = {"個", "本", "枚", "匹", "缶", "瓶", "箱", "パック", "袋", "丁", "玉", "房", "切れ"}
    unreliable = (
        item.get("incomparable")
        or (unit in count_units and qn > 12)
        or (unit in {"ml", "g"} and qn > 8000)
        or (unit in {"L", "kg"} and qn > 20)
    )
    if unreliable:
        return f"{name}（{reason or '数量不足'}）" if (name or reason) else name
    label = format_missing_label(item)
    return _strip_duplicate_unit_text(label)


def inject_responsive_css():
    """狭い画面で列・ボタン・入力が崩れないようにする。"""
    st.markdown(
        """
<style>
@media (max-width: 768px) {
  .block-container {
    padding-left: 0.7rem !important;
    padding-right: 0.7rem !important;
    padding-top: 1rem !important;
  }
  div[data-testid="stHorizontalBlock"] {
    flex-wrap: wrap !important;
    row-gap: 0.55rem !important;
  }
  div[data-testid="stHorizontalBlock"] > div[data-testid="column"] {
    width: 100% !important;
    min-width: 100% !important;
    flex: 1 1 100% !important;
  }
  div[data-testid="stHorizontalBlock"]:has(> div:nth-child(4) div[data-testid="stCheckbox"]):has(> div:nth-child(1) div[data-testid="stCheckbox"]) > div[data-testid="column"] {
    width: 50% !important;
    min-width: 46% !important;
    flex: 1 1 46% !important;
  }
  div.stButton > button,
  div.stFormSubmitButton > button,
  div.stDownloadButton > button,
  div[data-testid="stLinkButton"] a {
    width: 100% !important;
    min-height: 2.75rem !important;
  }
  div[data-testid="stTextInput"] input,
  div[data-testid="stNumberInput"] input,
  div[data-testid="stTextArea"] textarea,
  div[data-testid="stSelectbox"] div[data-baseweb="select"] > div,
  div[data-testid="stMultiSelect"] div[data-baseweb="select"] > div {
    min-height: 2.5rem !important;
  }
  div[data-testid="stFileUploader"] {
    width: 100% !important;
  }
  div[data-testid="stDataFrame"],
  div[data-testid="stTable"],
  div[data-testid="stElementContainer"] table {
    display: block;
    max-width: 100%;
    overflow-x: auto !important;
  }
  div[data-testid="stTabs"] [data-baseweb="tab-list"] {
    flex-wrap: wrap !important;
  }
}
[data-testid="stImage"] img {
  max-width: 100% !important;
  height: auto !important;
}
div[data-testid="stVerticalBlockBorderWrapper"] [data-testid="stImage"] img {
  width: 100% !important;
  aspect-ratio: 4 / 3;
  object-fit: cover;
  border-radius: 12px;
}
div[data-testid="stVerticalBlockBorderWrapper"]:has(.mbti-card) [data-testid="stImage"] img {
  aspect-ratio: 1 / 1 !important;
  object-fit: contain !important;
  background: transparent;
  border-radius: 24px;
}
.mbti-card {
  border-radius: 22px;
  padding: 1.35rem 1.4rem 1.15rem;
  color: #fff8f6;
  position: relative;
  overflow: hidden;
  box-shadow: 0 16px 36px rgba(40, 24, 16, 0.16);
  margin: 0.1rem 0 0.85rem;
}
.mbti-card.passion { background: linear-gradient(145deg, #ff7a66 0%, #d94438 52%, #8b1e18 100%); }
.mbti-card.natural { background: linear-gradient(145deg, #8ed16a 0%, #3d9a4a 52%, #1d5c2c 100%); }
.mbti-card.logical { background: linear-gradient(145deg, #7eb6ff 0%, #2f6fdb 52%, #1a3f86 100%); }
.mbti-card.healing {
  background: linear-gradient(145deg, #ffe07a 0%, #f0c02e 52%, #c48a12 100%);
  color: #4a3208;
}
.mbti-kicker {
  letter-spacing: 0.18em;
  font-size: 0.72rem;
  font-weight: 700;
  opacity: 0.82;
}
.mbti-code {
  font-size: 2.55rem;
  font-weight: 800;
  letter-spacing: 0.14em;
  line-height: 1.05;
  margin: 0.15rem 0 0.2rem;
}
.mbti-nick { font-size: 1.22rem; font-weight: 700; }
.mbti-tag {
  display: inline-block;
  background: rgba(255,255,255,0.22);
  border-radius: 999px;
  padding: 0.2rem 0.8rem;
  font-weight: 700;
  margin-top: 0.55rem;
}
.mbti-catch { margin-top: 0.7rem; line-height: 1.6; font-size: 0.98rem; }
.mbti-char-mini { margin-top: 0.65rem; font-weight: 700; opacity: 0.95; }
.mbti-char-frame {
  border-radius: 24px;
  min-height: 220px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 0.4rem;
  border: 3px solid rgba(255,255,255,0.35);
}
.mbti-char-frame.passion { background: #c44536; color: #fff; }
.mbti-char-frame.natural { background: #2f7a3e; color: #fff; }
.mbti-char-frame.logical { background: #1f4f9a; color: #fff; }
.mbti-char-frame.healing { background: #f0c02e; color: #4a3208; }
.mbti-char-emoji { font-size: 4.6rem; line-height: 1; }
.mbti-char-caption { font-weight: 700; }
.mbti-axis { margin: 0.55rem 0 0.85rem; }
.mbti-axis-label { font-size: 0.84rem; font-weight: 800; color: #5c4a32; }
.mbti-axis-names {
  display: flex;
  justify-content: space-between;
  font-size: 0.78rem;
  color: #7a6a58;
  margin: 0.15rem 0 0.25rem;
}
.mbti-axis-names .is-picked { color: #3b2f22; font-weight: 800; }
.mbti-axis-track {
  height: 0.72rem;
  background: #efe6d8;
  border-radius: 999px;
  overflow: hidden;
  display: flex;
}
.mbti-axis-track .left { background: #e09a3e; display: block; }
.mbti-axis-track .right { background: #5b8def; display: block; }
.mypage-status {
  margin: 0.35rem 0 0.85rem;
  padding: 0.85rem 1rem;
  border-radius: 16px;
  background: #eef6ea;
  color: #23462c;
  font-weight: 800;
  line-height: 1.45;
}
.mypage-letters {
  display: flex;
  gap: 0.5rem;
  margin: 0 0 1.1rem;
}
.mypage-letter {
  flex: 1;
  text-align: center;
  background: #fff;
  border: 1px solid #e4e8e2;
  border-radius: 14px;
  padding: 0.55rem 0.2rem;
  font-size: 0.72rem;
  color: #6b7a6e;
}
.mypage-letter b {
  display: block;
  font-size: 1.05rem;
  color: #1f3d28;
  margin-bottom: 0.12rem;
}
.mypage-stats {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.85rem;
  margin: 0.2rem 0 0.85rem;
}
.mypage-stat {
  background: #fff;
  border: 1px solid #e4e8e2;
  border-radius: 22px;
  padding: 1.1rem 1rem 1rem;
}
.mypage-stat .kicker {
  font-size: 0.75rem;
  font-weight: 700;
  color: #7a877e;
  letter-spacing: 0.04em;
}
.mypage-stat .num {
  font-size: 2.4rem;
  font-weight: 800;
  letter-spacing: -0.04em;
  line-height: 1;
  margin: 0.35rem 0 0.2rem;
  color: #1c2a20;
}
.mypage-stat .sub {
  color: #3b7a4a;
  font-weight: 800;
}
.mypage-ring-wrap { text-align: center; }
.mypage-ring {
  width: 88px;
  height: 88px;
  margin: 0 auto 0.55rem;
  border-radius: 50%;
  display: grid;
  place-items: center;
}
.mypage-ring > span {
  width: 64px;
  height: 64px;
  border-radius: 50%;
  background: #fff;
  display: grid;
  place-items: center;
  font-weight: 800;
  font-size: 1.25rem;
  color: #1c2a20;
}
.mypage-week-card, .mypage-control {
  background: #fff;
  border: 1px solid #e4e8e2;
  border-radius: 22px;
  padding: 1rem 1.05rem 1.05rem;
  margin-bottom: 0.85rem;
}
.mypage-week {
  display: flex;
  gap: 0.35rem;
  margin-top: 0.85rem;
}
.mypage-day { flex: 1; text-align: center; }
.mypage-dot {
  width: 34px;
  height: 34px;
  margin: 0 auto 0.35rem;
  border-radius: 50%;
  display: grid;
  place-items: center;
  background: #e7eee8;
  color: #8aa090;
  font-size: 0.72rem;
  font-weight: 700;
}
.mypage-dot.on { background: #3b7a4a; color: #fff; }
.mypage-day small { color: #8aa090; font-size: 0.72rem; }
.mypage-hscroll {
  display: flex;
  gap: 0.75rem;
  overflow-x: auto;
  padding: 0.15rem 0 0.85rem;
  -webkit-overflow-scrolling: touch;
}
.mypage-badge {
  min-width: 128px;
  padding: 0.9rem 0.85rem;
  border-radius: 20px;
  border: 1px solid #e4e8e2;
  background: #fff;
}
.mypage-badge.on {
  background: #eef6ea;
  border-color: #cfe3c4;
}
.mypage-badge.off { opacity: 0.48; }
.mypage-badge .emo { font-size: 1.45rem; display: block; margin-bottom: 1.1rem; }
.mypage-badge .ttl { font-weight: 800; font-size: 0.86rem; }
.mypage-badge .cap { font-size: 0.72rem; color: #7a877e; margin-top: 0.15rem; }
.mypage-section {
  margin: 1.4rem 0 0.35rem;
  font-size: 1.25rem;
  font-weight: 800;
  letter-spacing: -0.02em;
  color: #1c2a20;
}
.mypage-cap { color: #7a877e; font-size: 0.88rem; margin-bottom: 0.7rem; }
.mypage-greet h2 {
  margin: 0;
  font-size: 1.7rem;
  letter-spacing: -0.03em;
  color: #1c2a20;
}
.mypage-greet p { margin: 0.25rem 0 0; color: #7a877e; }
.mypage-hero {
  background: linear-gradient(135deg, #3b7a4a 0%, #2a5c38 55%, #16352a 100%);
  color: #fff;
  border-radius: 28px;
  padding: 1.35rem 1.4rem 1.25rem;
  margin: 0.55rem 0 1rem;
  box-shadow: 0 14px 28px rgba(59, 122, 74, 0.28);
}
.mypage-hero-top { display: flex; gap: 1rem; align-items: center; }
.mypage-hero-emo {
  width: 72px;
  height: 72px;
  border-radius: 24px;
  background: rgba(255,255,255,0.14);
  display: grid;
  place-items: center;
  font-size: 2.1rem;
}
.mypage-hero .kicker {
  opacity: 0.78;
  font-size: 0.75rem;
  letter-spacing: 0.12em;
  font-weight: 700;
}
.mypage-hero .code {
  font-size: 2.1rem;
  font-weight: 800;
  letter-spacing: 0.18em;
  line-height: 1.05;
}
.mypage-hero .char { font-weight: 700; margin-top: 0.15rem; }
.mypage-hero-status {
  margin-top: 1rem;
  padding: 0.75rem 0.9rem;
  background: rgba(255,255,255,0.12);
  border-radius: 16px;
  font-weight: 700;
  line-height: 1.4;
}
.mypage-hero-catch { margin: 0.7rem 0 0.9rem; opacity: 0.86; line-height: 1.5; }
.mypage-hero-letters { display: flex; gap: 0.5rem; }
.mypage-hero-letter {
  flex: 1;
  text-align: center;
  background: rgba(255,255,255,0.1);
  border-radius: 14px;
  padding: 0.6rem 0.15rem;
}
.mypage-hero-letter b { display: block; font-size: 1.05rem; }
.mypage-hero-letter span {
  display: block;
  font-size: 0.68rem;
  opacity: 0.75;
  margin-top: 0.12rem;
}
.mypage-tile {
  display: flex;
  gap: 0.85rem;
  align-items: flex-start;
  padding: 0.85rem 0;
  border-bottom: 1px solid #eef2ee;
}
.mypage-tile:last-child { border-bottom: 0; }
.mypage-tile .emo {
  width: 42px;
  height: 42px;
  border-radius: 50%;
  background: #eef6ea;
  display: grid;
  place-items: center;
  font-size: 1.15rem;
  flex: 0 0 42px;
}
.mypage-tile .ttl { font-weight: 800; color: #1c2a20; }
.mypage-tile .sub { color: #7a877e; font-size: 0.86rem; margin-top: 0.1rem; }
.chef-tag {
  display: inline-block;
  background: #fff4e5;
  color: #9a5708;
  border: 1px solid #f0d5a8;
  border-radius: 999px;
  padding: 0.12rem 0.75rem;
  font-size: 0.82rem;
  font-weight: 600;
  letter-spacing: 0.02em;
}
.chef-column-body {
  line-height: 1.95;
  font-size: 1.05rem;
  white-space: pre-wrap;
  margin-top: 0.6rem;
}
.recipe-badges {
  display: flex;
  flex-wrap: wrap;
  gap: 0.35rem;
  margin: 0.35rem 0 0.45rem;
}
.recipe-badge {
  display: inline-block;
  background: #f4efe6;
  color: #5c4a32;
  border: 1px solid #e4d5c1;
  border-radius: 999px;
  padding: 0.12rem 0.65rem;
  font-size: 0.78rem;
  font-weight: 600;
  letter-spacing: 0.01em;
}
.recipe-badge.genre {
  background: #eef6ea;
  color: #3d6b2e;
  border-color: #cfe3c4;
}
.recipe-badge.expiry {
  background: #fff4e5;
  color: #9a5708;
  border-color: #f0d5a8;
}
.recipe-badge.choimuzu {
  background: #fde8ef;
  color: #b42318;
  border-color: #f3c4c0;
  font-weight: 800;
}
.recipe-badge.stamp {
  background: #fff6e8;
  color: #9a5708;
  border-color: #f0d5a8;
}
.priority-badge {
  display: inline-block;
  background: #fff4e5;
  color: #9a5708;
  border: 1px solid #f0d5a8;
  border-radius: 999px;
  padding: 0.1rem 0.65rem;
  font-size: 0.78rem;
  font-weight: 800;
  margin-left: 0.35rem;
}
.ing-suggest {
  display: block;
  color: #9a5708;
  font-size: 0.86rem;
  font-weight: 700;
  margin-top: 0.12rem;
}
.term-tip {
  border-bottom: 1px dotted #9a5708;
  cursor: help;
  position: relative;
  color: #9a5708;
  font-weight: 800;
}
.term-tip .term-bubble {
  display: none;
  position: absolute;
  left: 0;
  bottom: calc(100% + 6px);
  z-index: 30;
  min-width: 12rem;
  max-width: 18rem;
  background: #3b2f22;
  color: #fff8f0;
  padding: 0.55rem 0.7rem;
  border-radius: 10px;
  font-size: 0.82rem;
  font-weight: 600;
  line-height: 1.5;
  box-shadow: 0 8px 20px rgba(0,0,0,.18);
  white-space: normal;
}
.term-tip:hover .term-bubble,
.term-tip:focus .term-bubble,
.term-tip:active .term-bubble {
  display: block;
}
.recipe-badge.is-sort {
  background: #fff1d6;
  color: #9a5708;
  border-color: #e8c48a;
  box-shadow: 0 0 0 1px #f0d5a8 inset;
}
.ing-list {
  margin: 0.2rem 0 0.8rem;
}
.ing-row {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 0.25rem 0.45rem;
  padding: 0.28rem 0;
  border-bottom: 1px dashed #eadfce;
  line-height: 1.5;
}
.ing-order {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 1.45rem;
  height: 1.45rem;
  border-radius: 999px;
  background: #efe4d2;
  color: #7a5420;
  font-size: 0.78rem;
  font-weight: 700;
}
.ing-name {
  font-weight: 800;
  color: #3b2f22;
  font-size: 1.28rem;
}
.ing-amt {
  color: #6b5a48;
  font-size: 1.12rem;
}
.recipe-step {
  font-size: 1.22rem;
  font-weight: 600;
  color: #3b2f22;
  margin: 0.45rem 0;
  line-height: 1.65;
}
.ing-sub {
  color: #2d6a4f;
  font-size: 0.86rem;
  font-weight: 600;
}
.qty-unset-hint {
  color: #9a9086;
  font-size: 0.78rem;
  font-weight: 500;
}
.price-tier {
  display: inline-block;
  border-radius: 999px;
  padding: 0.12rem 0.6rem;
  font-size: 0.75rem;
  font-weight: 700;
  margin-top: 0.15rem;
  line-height: 1.4;
}
.price-tier.low {
  background: #e7f6ec;
  color: #1f7a46;
  border: 1px solid #b7e0c4;
}
.price-tier.mid {
  background: #fff8e8;
  color: #8a6a12;
  border: 1px solid #ead7a0;
}
.price-tier.high {
  background: #fdecea;
  color: #b42318;
  border: 1px solid #f3c4c0;
}
.price-tier.none {
  background: #f3f1ee;
  color: #6f675f;
  border: 1px solid #ddd6cc;
}
.pet-ng-badge {
  display: inline-block;
  border-radius: 999px;
  padding: 0.12rem 0.55rem;
  font-size: 0.75rem;
  font-weight: 700;
  background: #fdecea;
  color: #b42318;
  border: 1px solid #f3c4c0;
  margin: 0.15rem 0.2rem 0.15rem 0;
}
.swap-badge {
  display: inline-block;
  border-radius: 999px;
  padding: 0.12rem 0.55rem;
  font-size: 0.75rem;
  font-weight: 700;
  background: #fff4e8;
  color: #9a5708;
  border: 1px solid #f0d5a8;
  margin: 0.15rem 0.2rem 0.15rem 0;
}
.nutrient-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 0.35rem;
  margin: 0.35rem 0 0.2rem;
}
.nutrient-chip {
  display: inline-block;
  border-radius: 999px;
  padding: 0.12rem 0.7rem;
  font-size: 0.8rem;
  font-weight: 700;
}
.nutrient-chip.ok {
  background: #e7f6ec;
  color: #1f7a46;
  border: 1px solid #b7e0c4;
}
.nutrient-chip.lack {
  background: #fff4e8;
  color: #9a5708;
  border: 1px solid #f0d5a8;
}
.nutrient-bar {
  display: flex;
  height: 1.15rem;
  border-radius: 999px;
  overflow: hidden;
  background: #f4efe6;
  margin: 0.35rem 0 0.7rem;
  font-size: 0.72rem;
  font-weight: 700;
}
.nutrient-bar .ok {
  background: #3d9a63;
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
}
.nutrient-bar .lack {
  background: #e09a3e;
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
}
div[data-testid="stHorizontalBlock"]:has(> div:nth-child(4) div[data-testid="stCheckbox"]):has(> div:nth-child(1) div[data-testid="stCheckbox"]) div[data-testid="stCheckbox"] {
  background: #fbf6ee;
  border: 1px solid #eadfce;
  border-radius: 12px;
  padding: 0.4rem 0.5rem;
  min-height: 2.7rem;
}
.featured-home {
  margin: 0.15rem 0 0.35rem;
}
.featured-kicker {
  font-size: 1.18rem;
  font-weight: 800;
  color: #2f2418;
  margin: 0 0 0.55rem;
  letter-spacing: 0.02em;
}
.featured-card {
  position: relative;
  border-radius: 18px;
  overflow: hidden;
  box-shadow: 0 12px 28px rgba(40, 24, 16, 0.16);
  background: #f3ebe1;
}
.featured-card img {
  width: 100%;
  height: 210px;
  object-fit: cover;
  object-position: center 58%;
  transform: scale(1.18);
  display: block;
}
@media (min-width: 769px) {
  .featured-card img {
    height: 280px;
  }
}
.featured-grad {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  padding: 2.8rem 1rem 0.9rem;
  background: linear-gradient(
    to top,
    rgba(18, 10, 6, 0.88) 0%,
    rgba(18, 10, 6, 0.55) 42%,
    rgba(18, 10, 6, 0) 100%
  );
  color: #fffaf4 !important;
}
.featured-badge {
  display: inline-block;
  background: #ffc44d;
  color: #5c3a08 !important;
  font-size: 0.72rem;
  font-weight: 800;
  border-radius: 999px;
  padding: 0.16rem 0.7rem;
  letter-spacing: 0.02em;
}
.featured-grad .featured-name,
.featured-grad p.featured-name {
  margin: 0.38rem 0 0.12rem;
  font-size: 1.22rem;
  font-weight: 800;
  line-height: 1.3;
  color: #fffaf4 !important;
  text-shadow: 0 1px 8px rgba(0, 0, 0, 0.35);
}
.featured-grad .featured-note,
.featured-grad p.featured-note {
  margin: 0;
  font-size: 0.84rem;
  line-height: 1.45;
  color: #fffaf4 !important;
  opacity: 0.95;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  text-shadow: 0 1px 8px rgba(0, 0, 0, 0.35);
}
</style>
        """,
        unsafe_allow_html=True,
    )


def render_disclaimer_and_feedback():
    st.sidebar.caption(DISCLAIMER_TEXT)
    st.sidebar.link_button(
        "💬 ご意見・バグ報告はこちら",
        FEEDBACK_FORM_URL,
        use_container_width=True,
    )


inject_responsive_css()


def _ai_exc(e, fallback=None):
    """API上限は _gemini_generate 側で警告済み。生のPythonエラーは出さない。"""
    if isinstance(e, ApiQuotaExceeded):
        return
    if isinstance(e, GeminiCallError):
        msg = str(e).strip()
        if msg:
            st.error(msg)
            return
    st.error(fallback or AI_GENERIC_ERROR)


def _ai_signature(*parts):
    payload = json.dumps(parts, ensure_ascii=False, default=str, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _ai_run_cached(result_key, signature, producer):
    """同じ signature の結果が session にあれば Gemini を再呼び出ししない。"""
    sig_key = f"{result_key}__sig"
    if (
        signature
        and st.session_state.get(sig_key) == signature
        and st.session_state.get(result_key) is not None
    ):
        return st.session_state[result_key], True
    value = producer()
    st.session_state[result_key] = value
    st.session_state[sig_key] = signature
    return value, False


def _quick_staple_names(item):
    names = [str(item.get("name") or "").strip()]
    label = str(item.get("label") or "").strip()
    if label and label not in names:
        names.append(label)
    for alias in item.get("aliases") or []:
        text = str(alias or "").strip()
        if text and text not in names:
            names.append(text)
    return [n for n in names if n]


def _quick_staple_widget_key(staple_id):
    return f"quick_staple_{staple_id}"


def _quick_staple_matching_rows(item, inventory_df=None):
    if inventory_df is None:
        inventory_df = get_inventory()
    names = _quick_staple_names(item)
    rows = []
    if inventory_df is None or getattr(inventory_df, "empty", True):
        return rows
    for _, row in inventory_df.iterrows():
        has_stock = row.get("has_stock", 1)
        try:
            if pd.isna(has_stock):
                has_stock = 1
        except (TypeError, ValueError):
            pass
        if not bool(has_stock):
            continue
        row_name = str(row.get("name") or "").strip()
        if not row_name:
            continue
        if any(names_match_ingredient(n, row_name) for n in names):
            rows.append(row)
    return rows


def _quick_add_staple(item):
    df = get_inventory()
    if _quick_staple_matching_rows(item, df):
        sync_inventory_session(df)
        return False
    add_item(
        item["name"],
        "",
        "",
        item.get("category") or "加工食品・その他",
        "",
        0,
        has_stock=True,
    )
    sync_inventory_session(get_inventory())
    return True


def _quick_remove_staple(item):
    rows = _quick_staple_matching_rows(item)
    if not rows:
        sync_inventory_session(get_inventory())
        return 0
    for row in rows:
        delete_item(int(row["id"]))
    sync_inventory_session(get_inventory())
    return len(rows)


def _on_quick_staple_toggle(staple_id):
    """チェックONでざっくり登録、OFFで在庫から外す。コールバックはウィジェット生成前に走る。"""
    item = next((x for x in QUICK_STAPLE_INGREDIENTS if x["id"] == staple_id), None)
    if not item:
        return
    wanted = bool(st.session_state.get(_quick_staple_widget_key(staple_id)))
    label = item.get("label") or item.get("name")
    if wanted:
        _quick_add_staple(item)
        st.toast(f"「{label}」を「あり（数量未定）」で追加しました", icon="🛒")
    else:
        removed = _quick_remove_staple(item)
        if removed:
            st.toast(f"「{label}」を在庫から外しました", icon="🗑️")


def render_quick_staple_add():
    """キーボード不要の定番食材クイック追加。数量は「あり（数量未定）」。"""
    _ensure_quick_register_no_expiry()
    st.markdown("##### 🛒 定番食材のクイック追加")
    st.caption(
        "チェックするだけで在庫に「あり（数量未定）」として登録します。"
        "賞味期限はなしとして扱うので、期限アラートの対象外です。"
        "外すと在庫から削除されます。数量や賞味期限は「📋 在庫一覧」の編集から後で足せます。"
    )
    inventory_df = get_inventory()
    with st.container(border=True):
        for row_start in range(0, len(QUICK_STAPLE_INGREDIENTS), QUICK_STAPLE_GRID_COLS):
            chunk = QUICK_STAPLE_INGREDIENTS[row_start : row_start + QUICK_STAPLE_GRID_COLS]
            cols = st.columns(QUICK_STAPLE_GRID_COLS)
            for index, item in enumerate(chunk):
                key = _quick_staple_widget_key(item["id"])
                in_stock = bool(_quick_staple_matching_rows(item, inventory_df))
                st.session_state[key] = in_stock
                label = f"{item['emoji']} {item.get('label') or item['name']}"
                with cols[index]:
                    st.checkbox(
                        label,
                        key=key,
                        on_change=_on_quick_staple_toggle,
                        args=(item["id"],),
                    )


_BULK_NAME_SPLIT_RE = re.compile(r"[,、，\s\u3000]+")
_BULK_QTY_TOKEN_RE = re.compile(
    r"^[\d０-９]+(?:[.．][\d０-９]+)?(?:円|g|kg|ml|l|L|個|本|枚|袋|パック|玉|丁|切れ|グラム|キロ)?$"
)


def split_bulk_ingredient_names(text):
    """カンマ・読点・スペース区切りの食材名を分割する。数量っぽいトークンは捨てる。"""
    names = []
    seen = set()
    for raw in _BULK_NAME_SPLIT_RE.split(str(text or "").strip()):
        token = str(raw or "").strip()
        if not token or _BULK_QTY_TOKEN_RE.match(token):
            continue
        name = clean_ingredient_name(token) or token
        if not name:
            continue
        key = re.sub(r"\s+", "", name).casefold()
        if key in seen:
            continue
        seen.add(key)
        names.append(name)
    return names


def quick_staple_exclude_names():
    names = []
    for item in QUICK_STAPLE_INGREDIENTS:
        names.extend(_quick_staple_names(item))
    return names


def _inventory_rows_matching_name(name, inventory_df=None, origin=None):
    if inventory_df is None:
        inventory_df = get_inventory()
    rows = []
    if inventory_df is None or getattr(inventory_df, "empty", True):
        return rows
    for _, row in inventory_df.iterrows():
        has_stock = row.get("has_stock", 1)
        try:
            if pd.isna(has_stock):
                has_stock = 1
        except (TypeError, ValueError):
            pass
        if not bool(has_stock):
            continue
        row_name = str(row.get("name") or "").strip()
        if not row_name or not names_match_ingredient(name, row_name):
            continue
        if origin is not None and not produce_origins_comparable(row.get("origin"), origin):
            continue
        rows.append(row)
    return rows


def register_simple_ingredients(names, category_by_name=None):
    """数量未定の在庫としてまとめて追加する。既にある名前はスキップ。"""
    added = []
    skipped = []
    invalid = []
    inventory_df = get_inventory()
    categories = category_by_name or {}
    for raw in names or []:
        name, origin_val = split_ingredient_origin(raw)
        if not name:
            invalid.append(str(raw or "").strip())
            continue
        if _inventory_rows_matching_name(name, inventory_df, origin=origin_val):
            skipped.append(format_name_with_origin(name, origin_val) or name)
            continue
        category = categories.get(name) or guess_inventory_category(name)
        add_item(name, "", "", category, "", 0, has_stock=True, origin=origin_val)
        added.append(format_name_with_origin(name, origin_val) or name)
        inventory_df = get_inventory()
    if added:
        sync_inventory_session(get_inventory())
    return {"added": added, "skipped": skipped, "invalid": invalid}


def _toast_simple_register_result(result):
    added = result.get("added") or []
    skipped = result.get("skipped") or []
    if added:
        st.toast("、".join(added) + " を在庫に追加しました", icon="🛒")
    if skipped:
        st.toast("、".join(skipped) + " はすでに在庫にあります", icon="ℹ️")
    if not added and not skipped:
        st.warning("登録できる食材名がありません。")


def _on_frequent_buy_pill():
    name = st.session_state.get("freq_buy_pills")
    if name:
        st.session_state["pending_freq_add"] = name
        st.session_state["_freq_buy_reset"] = True


def render_easy_bulk_ingredient_add():
    """定番チェック以外の食材を、区切りテキストと履歴チップで登録する。"""
    st.markdown("##### ✨ 定番以外をまとめて登録")
    st.caption(
        "カンマ（, 、）またはスペースで区切ると、一度に複数登録します。"
        "数量は「あり（数量未定）」で、賞味期限はなしとして登録します。"
    )
    with st.form("easy_bulk_add_form", clear_on_submit=True):
        bulk_text = st.text_input(
            "食材名",
            placeholder="例: オクラ, トマト ごま油",
            help="「オクラ, 納豆 ごま油」のように入力すると分割して登録します。",
            key="easy_bulk_names",
        )
        submitted = st.form_submit_button("在庫に登録", type="primary")
    if submitted:
        names = split_bulk_ingredient_names(bulk_text)
        if not names:
            st.warning("食材名を入力してください。カンマまたはスペースで区切れます。")
        else:
            result = register_simple_ingredients(names)
            _toast_simple_register_result(result)
            if result.get("added"):
                st.success("、".join(result["added"]) + " を追加しました。")
                st.rerun()

    fetcher = globals().get("get_frequent_purchase_names") or get_frequent_purchase_names
    try:
        frequent = fetcher(limit=8, exclude_names=quick_staple_exclude_names()) or []
    except TypeError:
        frequent = fetcher(limit=8) or []
    names = [str(item.get("name") or "").strip() for item in frequent if str(item.get("name") or "").strip()]
    if not names:
        return
    if st.session_state.get("_freq_buy_reset"):
        st.session_state["freq_buy_pills"] = None
        st.session_state["_freq_buy_reset"] = False
    pending = st.session_state.pop("pending_freq_add", None)
    if hasattr(st, "pills"):
        st.pills(
            "あなたがよく買う食材",
            names,
            selection_mode="single",
            key="freq_buy_pills",
            on_change=_on_frequent_buy_pill,
        )
    else:
        chip_cols = st.columns(min(len(names), 5))
        for index, name in enumerate(names):
            with chip_cols[index % len(chip_cols)]:
                if st.button(name, key=f"freq_buy_btn_{index}"):
                    pending = name
    pending = pending or st.session_state.pop("pending_freq_add", None)
    if pending:
        category_by_name = {
            str(item.get("name") or "").strip(): item.get("category")
            for item in frequent
        }
        result = register_simple_ingredients([pending], category_by_name=category_by_name)
        _toast_simple_register_result(result)
        st.rerun()


RECEIPT_NON_PERISHABLE_NAMES = (
    "しょうゆ",
    "醤油",
    "みりん",
    "酢",
    "油",
    "砂糖",
    "塩",
    "こしょう",
    "胡椒",
    "料理酒",
    "ごま油",
    "オリーブ",
    "コンソメ",
    "味噌",
    "みそ",
    "玉ねぎ",
    "たまねぎ",
    "じゃがいも",
    "にんじん",
    "人参",
    "にんにく",
    "しょうが",
    "生姜",
    "ごぼう",
    "れんこん",
    "里芋",
    "米",
    "パスタ",
    "小麦粉",
)
RECEIPT_PERISHABLE_NAMES = (
    "肉",
    "豚",
    "牛",
    "鶏",
    "ひき肉",
    "魚",
    "鮭",
    "マグロ",
    "刺身",
    "えび",
    "エビ",
    "牛乳",
    "ミルク",
    "ヨーグルト",
    "豆腐",
    "納豆",
    "卵",
    "食パン",
    "パン",
    "もやし",
    "レタス",
    "ほうれん草",
    "きのこ",
    "ねぎ",
    "キャベツ",
    "トマト",
    "きゅうり",
    "ハム",
    "ベーコン",
    "ソーセージ",
)
RECEIPT_CONFIRM_MOCK_ITEMS = [
    {
        "name": "鶏もも肉",
        "quantity": 300,
        "unit": "g",
        "category": "畜産物（肉・卵・乳製品）",
        "days_to_expiry": 2,
        "price": 298,
        "origin": "国産",
    },
    {
        "name": "豚バラ",
        "quantity": 200,
        "unit": "g",
        "category": "畜産物（肉・卵・乳製品）",
        "days_to_expiry": 3,
        "price": 214,
        "origin": "国産",
    },
    {
        "name": "牛乳",
        "quantity": 1,
        "unit": "本",
        "category": "畜産物（肉・卵・乳製品）",
        "days_to_expiry": 5,
        "price": 198,
        "origin": "国産",
    },
    {
        "name": "豆腐",
        "quantity": 1,
        "unit": "丁",
        "category": "加工食品・その他",
        "days_to_expiry": 3,
        "price": 88,
        "origin": "国産",
    },
    {
        "name": "玉ねぎ",
        "quantity": 3,
        "unit": "個",
        "category": "農産物（野菜・果物）",
        "days_to_expiry": 30,
        "price": 98,
        "origin": "国産",
    },
    {
        "name": "にんじん",
        "quantity": 2,
        "unit": "本",
        "category": "農産物（野菜・果物）",
        "days_to_expiry": 30,
        "price": 88,
        "origin": "国産",
    },
    {
        "name": "しょうゆ",
        "quantity": 1,
        "unit": "本",
        "category": "調味料",
        "days_to_expiry": 180,
        "price": 198,
        "origin": "",
    },
]


def item_is_perishable(name="", category=""):
    """生鮮・日配は期限アラート対象。調味料・根菜は対象外。"""
    text = str(name or "").strip()
    cat = str(category or "").strip()
    if cat == "調味料":
        return False
    if any(token in text for token in RECEIPT_NON_PERISHABLE_NAMES):
        return False
    if cat in ("水産物（魚介類）", "畜産物（肉・卵・乳製品）"):
        return True
    if any(token in text for token in RECEIPT_PERISHABLE_NAMES):
        return True
    if cat == "農産物（野菜・果物）":
        return True
    return False


def _predicted_expiry_date(item):
    perishable = item_is_perishable(item.get("name"), item.get("category"))
    days = item.get("days_to_expiry")
    try:
        days = int(days)
    except (TypeError, ValueError):
        days = 7 if perishable else 30
    if not perishable and days < 14:
        days = 30
    return date.today() + timedelta(days=max(1, days))


def render_receipt_confirmation_panel():
    """レシート／一括解析の確認。期限はAI予測済み。合っていれば1タップで登録。"""
    items = list(st.session_state.get("parsed_items") or [])
    st.caption(
        "AIが読んだ内容です。生鮮の期限は最初から入っています。"
        "だいたい合っていれば、下のボタン1回で在庫に入ります。"
    )
    if not items:
        if st.button("デモ確認画面を表示", key="receipt_confirm_demo"):
            st.session_state["parsed_items"] = [dict(row) for row in RECEIPT_CONFIRM_MOCK_ITEMS]
            st.rerun()
        st.caption("テキストまたはレシートで解析すると、ここに確認リストが出ます。")
        return

    sig = tuple(
        (
            item.get("name"),
            item.get("quantity"),
            item.get("days_to_expiry"),
            item.get("price"),
        )
        for item in items
    )
    if st.session_state.get("_receipt_confirm_sig") != sig:
        for key in list(st.session_state.keys()):
            if str(key).startswith("rc_"):
                del st.session_state[key]
        st.session_state["_receipt_confirm_sig"] = sig

    today = date.today()
    perishable_n = 0
    for idx, raw in enumerate(items):
        parsed = apply_origin_to_parsed_item(raw)
        perishable = item_is_perishable(parsed.get("name"), parsed.get("category"))
        if perishable:
            perishable_n += 1
        qty = parsed.get("quantity")
        qty_txt = "" if qty in (None, "") else str(qty)
        unit_txt = str(parsed.get("unit") or "")
        predicted = _predicted_expiry_date(parsed)
        exp_key = f"rc_exp_{idx}"
        if exp_key not in st.session_state:
            st.session_state[exp_key] = predicted
        name_key = f"rc_name_{idx}"
        if name_key not in st.session_state:
            st.session_state[name_key] = str(parsed.get("name") or "")
        qty_key = f"rc_qty_{idx}"
        if qty_key not in st.session_state:
            st.session_state[qty_key] = qty_txt
        unit_key = f"rc_unit_{idx}"
        if unit_key not in st.session_state:
            st.session_state[unit_key] = unit_txt
        cat_key = f"rc_cat_{idx}"
        if cat_key not in st.session_state:
            cat_val = parsed.get("category")
            st.session_state[cat_key] = cat_val if cat_val in CATEGORY_LIST else CATEGORY_LIST[0]
        origin_key = f"rc_origin_{idx}"
        if origin_key not in st.session_state:
            st.session_state[origin_key] = origin_form_choice(parsed.get("origin"))
        price_key = f"rc_price_{idx}"
        if price_key not in st.session_state:
            st.session_state[price_key] = parse_price(parsed.get("price", 0))
        custom_key = f"rc_custom_exp_{idx}"
        if custom_key not in st.session_state:
            st.session_state[custom_key] = False

        with st.container(border=True):
            head, expiry_col = st.columns([3, 2])
            with head:
                st.markdown(f"**{st.session_state[name_key] or parsed.get('name') or '食材'}**")
                bits = [part for part in (qty_txt, unit_txt) if part]
                origin_label = origin_form_choice(parsed.get("origin"))
                if origin_label and origin_label != "未設定":
                    bits.append(origin_label)
                if bits:
                    st.caption(" ／ ".join(bits))
                if perishable:
                    st.caption("生鮮・日配 ／ 期限はAI予測。チップをタップして変更")
                else:
                    st.caption("常備品 ／ 約1ヶ月 · 期限アラート対象外")
            with expiry_col:
                if perishable:
                    st.date_input(
                        "賞味期限",
                        min_value=today,
                        key=exp_key,
                        help="AIの予測日です。タップして数回で変えられます。",
                    )
                else:
                    st.caption("約1ヶ月")
                    st.checkbox("期限を指定する", key=custom_key)
                    if st.session_state.get(custom_key):
                        st.date_input(
                            "賞味期限",
                            min_value=today,
                            key=exp_key,
                            help="指定した場合だけ期限を保存します。",
                        )
            with st.expander("詳細を直す", expanded=False):
                st.text_input("名前", key=name_key)
                d1, d2, d3 = st.columns(3)
                d1.text_input("数量（空可）", key=qty_key)
                d2.text_input("単位", key=unit_key)
                d3.number_input("金額(円)", min_value=0, step=1, key=price_key)
                st.selectbox("カテゴリ", CATEGORY_LIST, key=cat_key)
                st.selectbox("産地", ORIGIN_FORM_CHOICES, key=origin_key)

    st.caption(f"生鮮 {perishable_n}件は期限を目立たせています。調味料・根菜はアラート対象外です。")
    register_label = f"この内容で在庫に登録（全{len(items)}件）"
    if st.button(register_label, type="primary", key="receipt_confirm_register"):
        added = 0
        for idx, raw in enumerate(items):
            parsed = apply_origin_to_parsed_item(raw)
            perishable = item_is_perishable(parsed.get("name"), parsed.get("category"))
            name = str(st.session_state.get(f"rc_name_{idx}") or parsed.get("name") or "").strip()
            if not name:
                continue
            qty = st.session_state.get(f"rc_qty_{idx}")
            unit = st.session_state.get(f"rc_unit_{idx}") or parsed.get("unit") or ""
            category = st.session_state.get(f"rc_cat_{idx}") or parsed.get("category") or CATEGORY_LIST[-1]
            origin_choice = st.session_state.get(f"rc_origin_{idx}")
            price = st.session_state.get(f"rc_price_{idx}")
            if perishable or st.session_state.get(f"rc_custom_exp_{idx}"):
                expiry_val = st.session_state.get(f"rc_exp_{idx}") or _predicted_expiry_date(parsed)
            else:
                expiry_val = ""
            add_item(
                name,
                qty,
                unit,
                category,
                expiry_val,
                price,
                origin=origin_from_form_choice(origin_choice),
            )
            added += 1
        st.session_state.pop("parsed_items", None)
        for key in list(st.session_state.keys()):
            if str(key).startswith("rc_"):
                del st.session_state[key]
        st.success(f"{added}件の食材をまとめて追加しました！")
        st.rerun()


def format_inventory_expiry_label(row_or_value, with_icon=True):
    """在庫の賞味期限表示。空・不正は期限なし。"""
    if hasattr(row_or_value, "get"):
        value = row_or_value.get("expiry_date")
    else:
        value = row_or_value
    parsed = parse_expiry_date(value)
    if parsed is None:
        return "期限なし"
    prefix = "⏳ " if with_icon else ""
    return f"{prefix}{parsed.isoformat()}"


def _ensure_quick_register_no_expiry():
    """以前のクイック登録に付いていた仮の7日期限を、ユーザー単位で一度だけ消す。"""
    uid = None
    try:
        uid = get_current_user_id()
    except Exception:
        uid = None
    if uid is None:
        return
    flag = f"_cleared_quick_expiry_{uid}"
    if st.session_state.get(flag):
        return
    st.session_state[flag] = True
    clearer = globals().get("clear_unspecified_qty_placeholder_expiry")
    if not callable(clearer):
        return
    try:
        cleared = clearer()
    except Exception:
        return
    if cleared:
        sync_inventory_session(get_inventory())


def _render_inventory_qty_cell(col, row):
    if bool(row.get("has_stock", 1)) and _inventory_qty_is_blank(row):
        col.markdown(
            'あり（数量未定）<br><span class="qty-unset-hint">数量未登録</span>',
            unsafe_allow_html=True,
        )
        return
    col.write(format_stock_label(row))


UNIT_PRICE_BAND = 0.15
_UNIT_PRICE_COUNT_UNITS = {
    "個",
    "枚",
    "匹",
    "本",
    "缶",
    "瓶",
    "箱",
    "パック",
    "袋",
    "丁",
    "玉",
    "房",
    "切れ",
    "その他",
}


def _row_get(row, key, default=None):
    if hasattr(row, "get"):
        return row.get(key, default)
    try:
        return row[key]
    except Exception:
        return default


def _row_id(row):
    val = _row_get(row, "id")
    try:
        if val is None or val == "":
            return None
        return int(val)
    except (TypeError, ValueError):
        return None


def _positive_qty(value):
    if _inventory_qty_is_blank({"quantity": value}):
        return None
    try:
        qty = float(value)
    except (TypeError, ValueError):
        return None
    if qty != qty or qty <= 0:
        return None
    return qty


def standard_unit_basis(quantity, unit):
    """数量を『1個』または『100g / 100ml』あたりの基準量に直す。"""
    qty = _positive_qty(quantity)
    if qty is None:
        return None
    nu = normalize_unit(unit)
    raw = str(unit or "").strip() or "個"
    if nu == "g":
        return {"basis": qty / 100.0, "family": "weight", "label": "100g"}
    if nu == "kg":
        return {"basis": qty * 10.0, "family": "weight", "label": "100g"}
    if nu == "ml":
        return {"basis": qty / 100.0, "family": "volume", "label": "100ml"}
    if nu == "L":
        return {"basis": qty * 10.0, "family": "volume", "label": "100ml"}
    label = raw if raw in _UNIT_PRICE_COUNT_UNITS else (nu or raw or "個")
    if label == "その他":
        label = "個"
    return {"basis": qty, "family": f"count:{label}", "label": f"1{label}"}


def compute_unit_price_record(
    name, total_price, quantity, unit, category="", source="", row_id=None, origin=""
):
    """合計金額から単価を自動計算する。"""
    total = parse_price(total_price)
    basis = standard_unit_basis(quantity, unit)
    if total <= 0 or not basis or basis["basis"] <= 0:
        return None
    clean_name, origin_val = split_ingredient_origin(name, origin)
    return {
        "name": clean_name,
        "origin": origin_val,
        "total_price": total,
        "quantity": _positive_qty(quantity),
        "unit_type": str(unit or "").strip(),
        "unit_price": total / basis["basis"],
        "label": basis["label"],
        "family": basis["family"],
        "category": category or "",
        "source": source,
        "row_id": row_id,
    }


def collect_unit_price_samples():
    """在庫・買い物リスト・購入履歴から、比較用の単価サンプルを集める。"""
    samples = []
    df_inv = get_inventory()
    if df_inv is not None and not getattr(df_inv, "empty", True):
        for _, row in df_inv.iterrows():
            rec = compute_unit_price_record(
                row.get("name"),
                row.get("price"),
                row.get("quantity"),
                row.get("unit"),
                row.get("category") or "",
                source="inventory",
                row_id=_row_id(row),
                origin=row.get("origin") or "",
            )
            if rec:
                samples.append(rec)
    df_shop = get_shopping_list()
    if df_shop is not None and not getattr(df_shop, "empty", True):
        for _, row in df_shop.iterrows():
            rec = compute_unit_price_record(
                row.get("item_name"),
                shopping_row_estimated_price(row),
                row.get("quantity"),
                row.get("unit"),
                row.get("category") or "",
                source="shopping",
                row_id=_row_id(row),
                origin=row.get("origin") or "",
            )
            if rec:
                samples.append(rec)
    df_hist = get_purchase_history()
    if df_hist is not None and not getattr(df_hist, "empty", True):
        for _, row in df_hist.iterrows():
            rec = compute_unit_price_record(
                row.get("name"),
                row.get("price"),
                row.get("quantity"),
                row.get("unit"),
                row.get("category") or "",
                source="history",
                row_id=_row_id(row),
                origin=row.get("origin") or "",
            )
            if rec:
                samples.append(rec)
    return samples


def _matching_unit_price_samples(name, family, samples, exclude=None, origin=""):
    out = []
    exclude = exclude or (None, None)
    for rec in samples:
        if rec.get("family") != family:
            continue
        if rec.get("source") == exclude[0] and rec.get("row_id") == exclude[1]:
            continue
        if not produce_origins_comparable(origin, rec.get("origin")):
            continue
        if names_match_ingredient(name, rec.get("name")):
            out.append(rec)
    return out


def _market_unit_price_sample(name, quantity, unit, category=""):
    qty = _positive_qty(quantity) or 1.0
    unit_val = str(unit or "").strip() or "個"
    estimate = estimate_ingredient_price(name, qty, unit_val, category or "")
    return compute_unit_price_record(
        name, estimate, qty, unit_val, category, source="market", row_id=None
    )


def judge_unit_price(record, samples=None):
    """直近単価を過去平均と比べ、底値 / 標準 / 高値中 を返す。"""
    if not record:
        return None
    samples = samples if samples is not None else collect_unit_price_samples()
    origin = record.get("origin") or ""
    past = _matching_unit_price_samples(
        record["name"],
        record["family"],
        samples,
        exclude=(record.get("source"), record.get("row_id")),
        origin=origin,
    )
    hist_prices = [
        p["unit_price"]
        for p in past
        if p.get("source") == "history" and p.get("unit_price")
    ]
    other_prices = [
        p["unit_price"]
        for p in past
        if p.get("source") != "history" and p.get("unit_price")
    ]
    prices = hist_prices or other_prices
    # 産地が付いているときは市場の平均単価と混ぜない（国産と外国産の差を高値と誤らない）
    if not prices and not origin:
        market = _market_unit_price_sample(
            record["name"],
            record.get("quantity"),
            record.get("unit_type"),
            record.get("category"),
        )
        if market and market.get("family") == record["family"]:
            prices = [market["unit_price"]]
    if not prices:
        avg = record["unit_price"]
        if origin:
            tier, emoji, css = "判定なし", "⚪", "none"
        else:
            tier, emoji, css = "標準", "🟡", "mid"
    else:
        avg = sum(prices) / len(prices)
        if record["unit_price"] <= avg * (1 - UNIT_PRICE_BAND):
            tier, emoji, css = "底値", "🟢", "low"
        elif record["unit_price"] >= avg * (1 + UNIT_PRICE_BAND):
            tier, emoji, css = "高値中", "🔴", "high"
        else:
            tier, emoji, css = "標準", "🟡", "mid"
    yen = int(round(record["unit_price"]))
    label = record.get("label") or "1個"
    if label.startswith("1"):
        per = f"{label}あたり{yen}円"
    else:
        per = f"{label}あたり{yen}円"
    return {
        "tier": tier,
        "emoji": emoji,
        "css": css,
        "text": f"{emoji} {per} ({tier})",
        "average": avg,
        "unit_price": record["unit_price"],
        "total_price": record["total_price"],
        "quantity": record["quantity"],
        "unit_type": record["unit_type"],
        "label": label,
    }


def unit_price_judgment_for_row(row, source, samples=None):
    samples = samples if samples is not None else collect_unit_price_samples()
    origin = _row_get(row, "origin") or ""
    if source == "shopping":
        rec = compute_unit_price_record(
            _row_get(row, "item_name"),
            shopping_row_estimated_price(row),
            _row_get(row, "quantity"),
            _row_get(row, "unit"),
            _row_get(row, "category") or "",
            source="shopping",
            row_id=_row_id(row),
            origin=origin,
        )
    elif source == "history":
        rec = compute_unit_price_record(
            _row_get(row, "name"),
            _row_get(row, "price"),
            _row_get(row, "quantity"),
            _row_get(row, "unit"),
            _row_get(row, "category") or "",
            source="history",
            row_id=_row_id(row),
            origin=origin,
        )
    else:
        rec = compute_unit_price_record(
            _row_get(row, "name"),
            _row_get(row, "price"),
            _row_get(row, "quantity"),
            _row_get(row, "unit"),
            _row_get(row, "category") or "",
            source="inventory",
            row_id=_row_id(row),
            origin=origin,
        )
        # 調理で残量が減っても、直近購入時の単価で判定する
        name = rec["name"] if rec else str(_row_get(row, "name") or "").strip()
        family = rec["family"] if rec else None
        origin_val = rec["origin"] if rec else origin
        hist = [
            s
            for s in samples
            if s.get("source") == "history"
            and names_match_ingredient(name, s.get("name"))
            and produce_origins_comparable(origin_val, s.get("origin"))
            and (family is None or s.get("family") == family)
        ]
        if hist:
            rec = hist[0]
    return judge_unit_price(rec, samples=samples)


def render_unit_price_badge(judgment):
    if not judgment:
        return
    text = str(judgment.get("text") or "")
    css = judgment.get("css") or "mid"
    esc = (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
    st.markdown(
        f'<span class="price-tier {css}">{esc}</span>',
        unsafe_allow_html=True,
    )


def render_priority_consume_badge(row):
    """期限近・長期未消費・過去フラグの食材に優先消費マークを付ける。"""
    history = list(st.session_state.get("priority_consume_names") or [])
    reason = _kitchen_assist.priority_consume_reason(row, history_names=history)
    if not reason:
        return
    name = str(row.get("name") or "").strip()
    if name:
        st.session_state["priority_consume_names"] = _kitchen_assist.remember_priority_names(
            history, [name]
        )
    st.markdown(
        f'<span class="priority-badge" title="{_html_esc(reason)}">⚠️ 優先消費</span>',
        unsafe_allow_html=True,
    )
    st.caption(reason)


def render_inventory_item_editor(row, key_prefix, compact=False):
    """在庫1件の表示行と、数量・賞味期限などを後から足す編集フォーム。"""
    item_id = int(row["id"])
    edit_key = f"{key_prefix}_{item_id}"
    is_editing = st.session_state.get("editing_inventory_key") == edit_key
    qty_blank = _inventory_qty_is_blank(row)

    price_samples = st.session_state.get("_unit_price_samples")
    judgment = unit_price_judgment_for_row(row, "inventory", samples=price_samples)
    display_name = format_name_with_origin(row["name"], row.get("origin"))
    if compact:
        cols = st.columns([2.2, 1.7, 1.5, 1.9, 0.7])
        cols[0].write(f"**{display_name}**")
        with cols[0]:
            render_unit_price_badge(judgment)
            render_priority_consume_badge(row)
        _render_inventory_qty_cell(cols[1], row)
        cols[2].write(format_inventory_expiry_label(row))
        edit_col, del_col = cols[3], cols[4]
        edit_label = "✏️ 編集（詳細を追加）"
    else:
        cols = st.columns([2.2, 1.6, 1.5, 1.4, 1.9, 0.7])
        cols[0].write(f"**{display_name}**")
        with cols[0]:
            render_unit_price_badge(judgment)
            render_priority_consume_badge(row)
        _render_inventory_qty_cell(cols[1], row)
        cols[2].write(f"🏷️ {row['category']}")
        cols[3].write(format_inventory_expiry_label(row))
        edit_col, del_col = cols[4], cols[5]
        edit_label = "✏️ 編集（詳細を追加）"
    edit_kwargs = {"key": f"edit_{edit_key}", "use_container_width": True}
    if qty_blank and bool(row.get("has_stock", 1)):
        edit_kwargs["type"] = "primary"
        edit_kwargs["help"] = "数量や賞味期限を後から追加できます"
    if edit_col.button(edit_label, **edit_kwargs):
        st.session_state["editing_inventory_key"] = None if is_editing else edit_key
        st.rerun()
    if del_col.button("削除", key=f"del_{edit_key}", use_container_width=True):
        delete_item(item_id)
        if st.session_state.get("editing_inventory_key") == edit_key:
            st.session_state["editing_inventory_key"] = None
        sync_inventory_session(get_inventory())
        st.rerun()

    if not is_editing:
        return

    unit_none = "（指定なし）"
    unit_options = [unit_none] + list(INVENTORY_UNIT_OPTIONS)
    current_unit = str(row.get("unit") or "").strip() or unit_none
    if current_unit not in unit_options:
        unit_options = [current_unit] + unit_options
    cat_idx = CATEGORY_LIST.index(row["category"]) if row["category"] in CATEGORY_LIST else 0
    has_expiry = parse_expiry_date(row.get("expiry_date")) is not None
    expiry_val = parse_expiry_date(row.get("expiry_date")) or date.today()
    try:
        qty_default = 0.0 if qty_blank else float(row.get("quantity") or 0)
    except (TypeError, ValueError):
        qty_default = 0.0
    with st.expander("📝 数量・賞味期限を追加 / 編集", expanded=True):
        if qty_blank:
            st.caption(
                "ざっくり登録の食材です。数量を足すと不足判定がより正確になります。"
                "賞味期限は任意で、未設定のままなら期限アラートの対象外です。"
            )
        with st.form(f"inv_edit_form_{edit_key}"):
            q1, q2, q3 = st.columns([1.2, 1, 1.4])
            new_qty = q1.number_input(
                "数量",
                min_value=0.0,
                step=0.5,
                value=qty_default,
                help="0 のままだと「あり（数量未定）」のままです。",
            )
            new_unit = q2.selectbox("単位", unit_options, index=unit_options.index(current_unit))
            new_exp = q3.date_input("賞味期限", value=expiry_val)
            no_expiry = st.checkbox(
                "賞味期限なし",
                value=not has_expiry,
                help="チェックすると日付は保存しません。クイック登録の食材は期限なしです。",
            )
            e0 = st.checkbox("在庫あり", value=bool(row.get("has_stock", 1)))
            e1, e_origin, e4, e6 = st.columns([2, 1.1, 1.6, 1])
            new_name = e1.text_input("食材名", value=str(row["name"]))
            origin_idx = list(ORIGIN_FORM_CHOICES).index(origin_form_choice(row.get("origin")))
            new_origin = e_origin.selectbox(
                "産地",
                ORIGIN_FORM_CHOICES,
                index=origin_idx,
                key=f"inv_origin_{edit_key}",
            )
            new_cat = e4.selectbox("カテゴリ", CATEGORY_LIST, index=cat_idx)
            new_price = e6.number_input(
                "購入金額（円）",
                min_value=0,
                step=1,
                value=int(parse_price(row.get("price", 0))),
            )
            if judgment:
                st.caption(
                    f"自動単価: {judgment['text']}"
                    + (
                        f" ／ 過去平均 {int(round(judgment['average']))}円"
                        if judgment.get("average")
                        else ""
                    )
                )
            save_col, cancel_col = st.columns(2)
            saved = save_col.form_submit_button("更新する", type="primary")
            cancelled = cancel_col.form_submit_button("キャンセル")
            if cancelled:
                st.session_state["editing_inventory_key"] = None
                st.rerun()
            if saved:
                unit_val = "" if new_unit == unit_none else new_unit
                qty_to_save = "" if not new_qty else new_qty
                expiry_to_save = "" if no_expiry else new_exp
                if update_inventory_item(
                    item_id,
                    new_name,
                    qty_to_save,
                    unit_val,
                    new_cat,
                    expiry_to_save,
                    new_price,
                    has_stock=e0,
                    origin=origin_from_form_choice(new_origin),
                ):
                    st.session_state["editing_inventory_key"] = None
                    sync_inventory_session(get_inventory())
                    st.success(f"「{new_name}」の詳細を更新しました。")
                    st.rerun()
                else:
                    st.error("食材名を入力してください。")


RETAIL_PACKAGES = {
    "酢": {"qty": 500, "unit": "ml", "pack": "本"},
    "醤油": {"qty": 500, "unit": "ml", "pack": "本"},
    "みりん": {"qty": 500, "unit": "ml", "pack": "本"},
    "酒": {"qty": 500, "unit": "ml", "pack": "本"},
    "ごま油": {"qty": 200, "unit": "ml", "pack": "本"},
    "油": {"qty": 1000, "unit": "ml", "pack": "本"},
    "サラダ油": {"qty": 1000, "unit": "ml", "pack": "本"},
    "オリーブオイル": {"qty": 250, "unit": "ml", "pack": "本"},
    "オイスターソース": {"qty": 250, "unit": "g", "pack": "本"},
    "ケチャップ": {"qty": 400, "unit": "g", "pack": "本"},
    "マヨネーズ": {"qty": 400, "unit": "g", "pack": "本"},
    "めんつゆ": {"qty": 500, "unit": "ml", "pack": "本"},
    "味噌": {"qty": 500, "unit": "g", "pack": "パック"},
    "砂糖": {"qty": 1000, "unit": "g", "pack": "袋"},
    "塩": {"qty": 100, "unit": "g", "pack": "袋"},
    "こしょう": {"qty": 1, "unit": "本", "pack": "本"},
    "コンソメ": {"qty": 1, "unit": "箱", "pack": "箱"},
    "鶏ガラスープの素": {"qty": 1, "unit": "箱", "pack": "箱"},
    "レモン汁": {"qty": 120, "unit": "ml", "pack": "本"},
    "チューブにんにく": {"qty": 1, "unit": "本", "pack": "本"},
}

# スーパー想定の概算単価（円 / 基準単位）
INGREDIENT_UNIT_PRICES = {
    "トマト": (80, "個"),
    "ミニトマト": (198, "パック"),
    "にんじん": (50, "本"),
    "人参": (50, "本"),
    "玉ねぎ": (40, "個"),
    "じゃがいも": (40, "個"),
    "キャベツ": (150, "個"),
    "レタス": (150, "個"),
    "白菜": (200, "個"),
    "小松菜": (100, "袋"),
    "ほうれん草": (100, "袋"),
    "きゅうり": (50, "本"),
    "なす": (80, "本"),
    "ピーマン": (80, "袋"),
    "パプリカ": (150, "個"),
    "もやし": (30, "袋"),
    "ねぎ": (80, "本"),
    "長ねぎ": (80, "本"),
    "にんにく": (40, "個"),
    "しょうが": (50, "個"),
    "きのこ": (128, "パック"),
    "しめじ": (100, "パック"),
    "えのき": (80, "袋"),
    "豆腐": (80, "丁"),
    "納豆": (100, "パック"),
    "卵": (30, "個"),
    "牛乳": (200, "本"),
    "ヨーグルト": (120, "個"),
    "チーズ": (180, "袋"),
    "鶏むね肉": (2, "g"),
    "鶏もも肉": (2, "g"),
    "豚バラ肉": (3, "g"),
    "豚こま": (2, "g"),
    "牛肉": (5, "g"),
    "ひき肉": (2, "g"),
    "鮭": (250, "切"),
    "さば": (180, "切"),
    "ツナ": (120, "缶"),
    "米": (0.4, "g"),
    "パスタ": (150, "袋"),
    "うどん": (120, "袋"),
    "食パン": (150, "袋"),
    "醤油": (250, "本"),
    "みりん": (250, "本"),
    "味噌": (280, "パック"),
    "砂糖": (200, "袋"),
    "塩": (100, "袋"),
    "油": (300, "本"),
    "ごま油": (350, "本"),
    "マヨネーズ": (280, "本"),
    "ケチャップ": (220, "本"),
    "バナナ": (100, "本"),
    "りんご": (120, "個"),
    "みかん": (40, "個"),
    "キウイ": (80, "個"),
}

CATEGORY_FALLBACK_PRICE = {
    "農産物（野菜・果物）": 80,
    "水産物（魚介類）": 250,
    "畜産物（肉・卵・乳製品）": 180,
    "調味料": 250,
    "飲料": 150,
    "加工食品・その他": 160,
}

UNIT_FALLBACK_PRICE = {
    "g": 1.5,
    "ml": 0.5,
    "個": 80,
    "本": 90,
    "枚": 60,
    "玉": 120,
    "パック": 180,
    "袋": 150,
    "缶": 130,
    "箱": 250,
    "切れ": 180,
    "丁": 80,
}


def render_shopping_forecast_banner(df_shop=None):
    """次回買い物の合計予想金額と、今月の残り予算の比較"""
    if df_shop is None:
        df_shop = get_shopping_list()
    unbought = df_shop
    if unbought is not None and not unbought.empty:
        unbought = unbought[unbought["is_bought"].astype(int) == 0]
        total = int(sum(shopping_row_estimated_price(row) for _, row in unbought.iterrows()))
    else:
        total = 0
    budget = parse_price(st.session_state.get("monthly_food_budget") or 0)
    spent = get_current_month_spent()
    remaining = budget - spent
    st.markdown(
        f"<div style='font-size:2.1rem;font-weight:800;line-height:1.3;margin:0.2rem 0 0.6rem 0;'>"
        f"次回買い物の合計予想金額：¥{total:,}</div>",
        unsafe_allow_html=True,
    )
    m1, m2, m3 = st.columns(3)
    m1.metric("今月の食費予算", f"¥{budget:,}")
    m2.metric("今月の支出済", f"¥{spent:,}")
    m3.metric("残り予算", f"¥{remaining:,}")
    if total <= 0:
        st.caption("未購入の買い物リストから概算しています。")
    elif remaining < 0:
        st.error(f"今月の食費はすでに予算を ¥{abs(remaining):,} オーバーしています。追加の買い物は控えましょう。")
    elif total > remaining:
        st.error(
            f"予算オーバーの可能性があります。予想買い物額 ¥{total:,} が残り予算 ¥{remaining:,} を超えています。"
        )
    elif remaining > 0 and total >= remaining * 0.8:
        st.warning(f"残り予算の8割に近づいています（予想 ¥{total:,} / 残り ¥{remaining:,}）。")
    else:
        st.success(f"予算内に収まりそうです（予想 ¥{total:,} / 残り ¥{remaining:,}）。")
    return total


def render_purchase_history_panel(key_prefix="shop_hist", limit=40):
    """買い物リスト用の過去の購入履歴。"""
    df_hist = get_purchase_history()
    if df_hist is None or getattr(df_hist, "empty", True):
        st.info("まだ購入履歴がありません。買い物リストで購入済みにすると、ここに記録されます。")
        return
    rows = df_hist.head(limit)
    st.caption("直近の購入から新しい順です。家計の月次集計は「💰 家計・支出」でも確認できます。")
    for _, row in rows.iterrows():
        name = str(row.get("name") or "").strip() or "（無題）"
        when = str(row.get("purchased_at") or "")[:16]
        qty = row.get("quantity")
        unit = str(row.get("unit") or "").strip()
        qty_txt = ""
        try:
            if qty not in (None, "") and not pd.isna(qty):
                qty_txt = f"{format_qty(qty)}{unit}".strip()
        except (TypeError, ValueError):
            qty_txt = ""
        price = parse_price(row.get("price"))
        bits = [when, name]
        if qty_txt:
            bits.append(qty_txt)
        if price:
            bits.append(f"¥{price:,}")
        st.write(" ／ ".join(bits))


def render_shopping_list_panel():
    """買い物リスト画面"""
    st.header("🛒 買い物リスト")
    st.caption("食材名と数量（またはメモ）だけをチェックします。食費の目安は「📅 自動献立カレンダー」で確認できます。")
    tab_list, tab_hist = st.tabs(["買い物リスト", "過去の購入履歴"])
    with tab_hist:
        render_purchase_history_panel()
    with tab_list:
        _render_shopping_list_body()


def _render_shopping_list_body():
    df_shop = get_shopping_list()

    with st.expander("➕ 欲しい食材を手動追加", expanded=False):
        m1, m2, m3 = st.columns([2, 1, 1])
        with m1:
            manual_name = st.text_input("食材名", placeholder="例: トマト", key="shop_manual_name")
        with m2:
            manual_qty = st.number_input(
                "数量",
                min_value=0.0,
                value=1.0,
                step=0.5,
                key="shop_manual_qty",
            )
        with m3:
            manual_unit = st.selectbox(
                "単位",
                INVENTORY_UNIT_OPTIONS,
                index=0,
                key="shop_manual_unit",
            )
        manual_memo = st.text_input(
            "メモ（任意）",
            placeholder="例: 特売があれば / 2人前分",
            key="shop_manual_memo",
        )
        if st.button("リストに追加", key="shop_manual_add"):
            if not (manual_name or "").strip():
                st.warning("食材名を入力してください。")
            elif add_shopping_item(
                clean_ingredient_name(manual_name),
                added_reason=str(manual_memo or "").strip(),
                quantity=manual_qty,
                unit=manual_unit,
            ):
                qty_txt = format_qty(manual_qty)
                st.success(
                    f"「{clean_ingredient_name(manual_name)} {qty_txt} {manual_unit}」を買い物リストに追加しました。"
                )
                st.rerun()
            else:
                st.info("同じ未購入の食材がすでにリストにあります。")

    unbought_n = int((df_shop["is_bought"] == 0).sum()) if not df_shop.empty else 0
    bought_n = int((df_shop["is_bought"] == 1).sum()) if not df_shop.empty else 0
    if df_shop.empty:
        st.info("買い物リストは空です。レシピの不足食材から追加するか、上から手動追加してください。")
        return

    st.caption(f"未購入 {unbought_n} ／ 購入済み {bought_n}　・　買ったらチェックして、下のボタンで在庫へ移せます。")

    def _shop_qty_text(row):
        qty = row.get("quantity")
        unit = str(row.get("unit") or "").strip()
        qty_txt = format_qty(qty) if pd.notna(qty) else ""
        return f"{qty_txt} {unit}".strip()

    def _render_shop_row(row):
        item_id = int(row["id"])
        col_chk, col_name, col_edit, col_del = st.columns([1, 4, 1, 1])
        with col_chk:
            checked = st.checkbox(
                "購入済み",
                value=bool(int(row["is_bought"])),
                key=f"shop_bought_{item_id}",
                label_visibility="collapsed",
            )
        if checked != bool(int(row["is_bought"])):
            set_shopping_item_bought(item_id, checked)
            st.rerun()
        qty = row.get("quantity")
        unit = row.get("unit") or ""
        qty_unit = _shop_qty_text(row)
        line = f"**{row['item_name']}**"
        if qty_unit:
            line += f"　{qty_unit}"
        with col_name:
            st.write(line)
            memo = str(row.get("added_reason") or "").strip()
            if memo:
                st.caption(memo)
        if col_edit.button("✏️", key=f"shop_edit_{item_id}", help="編集"):
            st.session_state["shop_edit_id"] = item_id
            st.rerun()
        if col_del.button("削除", key=f"shop_del_{item_id}"):
            delete_shopping_item(item_id)
            if st.session_state.get("shop_edit_id") == item_id:
                st.session_state.pop("shop_edit_id", None)
            st.rerun()

        if st.session_state.get("shop_edit_id") == item_id:
            with st.container():
                e1, e2, e3 = st.columns([2, 1, 1])
                new_name = e1.text_input("食材名", value=str(row["item_name"]), key=f"shop_e_name_{item_id}")
                new_qty = e2.number_input(
                    "数量",
                    min_value=0.0,
                    value=float(qty) if pd.notna(qty) else 1.0,
                    step=0.1,
                    key=f"shop_e_qty_{item_id}",
                )
                new_unit = e3.text_input("単位", value=str(unit or "個"), key=f"shop_e_unit_{item_id}")
                new_memo = st.text_input(
                    "メモ",
                    value=str(row.get("added_reason") or ""),
                    key=f"shop_e_memo_{item_id}",
                )
                s1, s2 = st.columns(2)
                if s1.button("保存", key=f"shop_e_save_{item_id}"):
                    if update_shopping_item(
                        item_id,
                        new_name,
                        new_qty,
                        new_unit,
                        added_reason=new_memo,
                    ):
                        st.session_state.pop("shop_edit_id", None)
                        st.success("買い物リストを更新しました。")
                        st.rerun()
                    else:
                        st.warning("食材名を入力してください。")
                if s2.button("キャンセル", key=f"shop_e_cancel_{item_id}"):
                    st.session_state.pop("shop_edit_id", None)
                    st.rerun()

    for _, row in df_shop.iterrows():
        _render_shop_row(row)

    st.divider()
    if st.button("🛒 チェックした食材を在庫に一括登録", type="primary", key="shop_move_bought"):
        moved = move_bought_shopping_items_to_inventory()
        if moved:
            st.success(f"{moved}件を在庫に登録し、買い物リストから削除しました。（賞味期限は本日+7日。同じ食材があれば数量を加算します）")
            st.rerun()
        else:
            st.warning("購入済みにチェックした食材がありません。")


def render_nutrition_radar(analysis, chart_key="nutrition_radar_chart"):
    """たんぱく質・脂質・炭水化物・ビタミン・食物繊維のレーダーチャート。"""
    if not isinstance(analysis, dict):
        return
    if not any(analysis.get(k) for k in ("protein", "fat", "carbohydrate", "vitamins", "fiber")):
        return
    radar_df = pd.DataFrame(
        {
            "r": [
                int(analysis.get("protein") or 3),
                int(analysis.get("fat") or 3),
                int(analysis.get("carbohydrate") or 3),
                int(analysis.get("vitamins") or 3),
                int(analysis.get("fiber") or 3),
            ],
            "theta": ["たんぱく質", "脂質", "炭水化物", "ビタミン", "食物繊維"],
        }
    )
    fig = px.line_polar(radar_df, r="r", theta="theta", line_close=True, range_r=[0, 5])
    fig.update_traces(fill="toself")
    fig.update_layout(
        margin=dict(l=20, r=20, t=20, b=20),
        height=280,
        transition={"duration": 400},
    )
    st.plotly_chart(fig, use_container_width=True, key=chart_key)
    advice = str(analysis.get("advice") or "").strip()
    if advice and not _looks_like_image_prompt(advice):
        st.success(advice)


NUTRIENT_FOOD_FALLBACKS = (
    (("ビタミンc", "ビタミンｃ", "ビタミンC"), ("パプリカ", "ブロッコリー", "キウイ")),
    (("ビタミンa", "ビタミンａ"), ("にんじん", "かぼちゃ", "ほうれん草")),
    (("ビタミン",), ("パプリカ", "ブロッコリー", "にんじん")),
    (("鉄",), ("ひじき", "ほうれん草", "レバー")),
    (("食物繊維", "食物せんい", "ファイバー"), ("ひじき", "ごぼう", "納豆")),
    (("たんぱく", "蛋白", "プロテイン"), ("さば缶", "卵", "豆腐")),
    (("カルシウム",), ("ヨーグルト", "牛乳", "小松菜")),
    (("オメガ", "dha", "epa"), ("さば缶", "いわし")),
    (("野菜",), ("パプリカ", "ほうれん草")),
    (("海藻", "ミネラル"), ("ひじき", "わかめ")),
    (("魚",), ("さば缶", "鮭")),
)
DEFAULT_NUTRITION_FOODS = ["パプリカ", "さば缶", "ひじき"]
SAMPLE_NUTRITION_RESULT = {
    "score": 72,
    "summary": "たんぱく質はしっかり摂れていて、食事の土台は安定しています。",
    "good_points": [
        "たんぱく質が十分に摂れています",
        "主食と主菜のバランスが安定しています",
    ],
    "lacking_nutrients": ["ビタミンC", "食物繊維", "鉄分"],
    "recommended_ingredients": ["パプリカ", "さば缶", "ひじき"],
    "age_group_advice": "無理なく続けられる範囲で、色のついた野菜と海藻を足してみましょう。",
    "advice": "たんぱく質は十分です。ビタミンCと食物繊維を含む定番レシピを足すとさらにバランスが良くなります！",
    "nutrition_analysis": {
        "protein": 4,
        "fat": 3,
        "carbohydrate": 3,
        "vitamins": 2,
        "fiber": 2,
        "advice": "たんぱく質は十分です。野菜と海藻を足すとさらにバランスが良くなります！",
    },
}


def _looks_like_image_prompt(text):
    """画像生成用の英文プロンプトを画面に出さないための判定。"""
    t = str(text or "").strip().lower()
    if not t:
        return False
    needles = (
        "watercolor",
        "hand-drawn illustration",
        "no photorealism",
        "image_prompt",
        "soft paper texture",
        "no watermark",
        "japanese recipe book style",
    )
    return any(n in t for n in needles)


def _clean_recommended_food_name(name):
    text = str(name or "").strip()
    text = re.sub(r"^[\d]+[\.\)、]\s*", "", text)
    text = re.sub(r"^[\-・●]\s*", "", text)
    text = text.strip(" 　[]()（）")
    if not text or _looks_like_image_prompt(text):
        return ""
    if len(text) > 20:
        return ""
    if re.search(r"[A-Za-z]{8,}", text):
        return ""
    if any(ch in text for ch in "。！!？?"):
        return ""
    return text


def recommended_foods_for_nutrition(result):
    """不足栄養を補う買い物向けの食材名だけを返す。"""
    result = result or {}
    foods = []
    seen = set()

    def add_food(raw):
        food = _clean_recommended_food_name(raw)
        if food and food not in seen:
            seen.add(food)
            foods.append(food)

    for name in result.get("recommended_ingredients") or []:
        add_food(name)

    lacks = [str(x).strip() for x in (result.get("lacking_nutrients") or []) if str(x).strip()]
    lack_text = " ".join(lacks)
    lack_l = lack_text.lower()
    if lacks:
        matched = False
        for keys, recs in NUTRIENT_FOOD_FALLBACKS:
            if any(k.lower() in lack_l or k in lack_text for k in keys):
                matched = True
                for rec in recs:
                    add_food(rec)
        if not foods or (not matched and len(foods) < 3):
            for rec in DEFAULT_NUTRITION_FOODS:
                add_food(rec)
    return foods[:8]


def format_positive_nutrition_advice(result):
    """良い点を褒めたうえで、定番レシピ提案へつなげる前向きな一言にする。"""
    result = result or {}
    goods = [
        str(x).strip()
        for x in (result.get("good_points") or [])
        if str(x).strip() and not _looks_like_image_prompt(x)
    ]
    lacks = [
        str(x).strip()
        for x in (result.get("lacking_nutrients") or [])
        if str(x).strip() and not _looks_like_image_prompt(x)
    ]
    if goods:
        praise = goods[0]
        if not praise.endswith(("。", "！", "!")):
            praise += "。"
    else:
        score = result.get("score") or 0
        praise = (
            "全体のバランスはよく整っています。"
            if int(score or 0) >= 70
            else "今の食事から良い土台はできています。"
        )
    if lacks:
        return (
            f"{praise}{'、'.join(lacks[:3])}を含む定番レシピを下から選ぶと、"
            "不足分を献立で補えます。"
        )
    return praise + "この調子で続けましょう！"


def add_foods_to_shopping_list(names, reason="栄養診断おすすめ"):
    """おすすめ食材を買い物リストへ登録し、追加件数を返す。"""
    added = 0
    added_names = []
    for raw in names or []:
        food = _clean_recommended_food_name(raw) or str(raw or "").strip()
        if not food or _looks_like_image_prompt(food):
            continue
        if add_shopping_item(food, added_reason=reason, skip_duplicate=True):
            added += 1
            added_names.append(food)
    if added_names:
        prev = list(st.session_state.get("nutrition_shop_just_added") or [])
        for name in added_names:
            if name not in prev:
                prev.append(name)
        st.session_state["nutrition_shop_just_added"] = prev
    return added


def find_master_by_id(master_id):
    """定番レシピとカレンダー専用の朝食メニューから ID で探す。"""
    hit = find_recipe_in_catalog(recipe_id=master_id)
    if hit:
        return hit
    store = st.session_state.get("calendar_set_recipes") or {}
    return store.get(str(master_id or ""))


def _master_by_recipe_name(name):
    text = str(name or "").strip()
    if not text:
        return None
    return find_recipe_in_catalog(name=text)


def _calendar_plan_as_history_rows(plan=None, eaten_only=False):
    """献立カレンダーを栄養診断・MBTI用の履歴形にする。"""
    plan = plan if isinstance(plan, dict) else (st.session_state.get("meal_calendar_plan") or {})
    rows = []
    if not isinstance(plan, dict):
        return rows
    for day in plan.get("days") or []:
        cooked_at = str(day.get("date") or "")[:10]
        for slot, _label in MEAL_CALENDAR_SLOTS:
            meal = day.get(slot)
            if not isinstance(meal, dict) or meal.get("skipped"):
                continue
            if eaten_only and not meal.get("eaten"):
                continue
            name = str(meal.get("name") or "").strip()
            if not name:
                continue
            ingredients = []
            for raw in meal.get("uses_inventory") or meal.get("ingredients") or []:
                piece = raw.get("name") if isinstance(raw, dict) else raw
                piece = str(piece or "").strip()
                if piece:
                    ingredients.append(piece)
            rows.append(
                {
                    "recipe_name": name,
                    "ingredients": ingredients,
                    "cooked_at": cooked_at,
                    "source": meal.get("source") or "calendar",
                    "master_id": meal.get("master_id") or _meal_master_id(meal) or "",
                    "calories": meal.get("calories") or meal.get("estimated_calories"),
                    "category": meal.get("category") or "",
                    "cooking_time": meal.get("cooking_time") or meal.get("time"),
                    "steps": meal.get("steps") or [],
                    "eaten": bool(meal.get("eaten")),
                    "composition": meal.get("composition") or [],
                    "dishes": meal.get("dishes") or [],
                    "set_parts": meal.get("set_parts") or [],
                    "set_part_ids": meal.get("set_part_ids") or [],
                    "slot": slot,
                }
            )
    return rows


def _annotate_history_implied_staple(history):
    """AI診断用。主食以外にはみなし白米のメモを付ける。"""
    out = []
    annotator = globals().get("implied_staple_for_eaten_recipe")
    for item in history or []:
        row = dict(item) if isinstance(item, dict) else {"recipe_name": str(item)}
        if callable(annotator):
            try:
                staple = annotator(row)
            except Exception:
                staple = None
            if staple:
                row["implied_staple"] = {
                    "name": staple.get("name"),
                    "grams": staple.get("grams"),
                    "reason": staple.get("reason"),
                    "calories": staple.get("calories"),
                    "carbohydrate_g": staple.get("carbohydrate_g"),
                }
                row["nutrition_note"] = staple.get("reason")
                try:
                    row["calories_with_implied_staple"] = int(
                        round(float(row.get("calories") or 0) + float(staple.get("calories") or 0))
                    )
                    row["carbohydrate_g_with_implied_staple"] = round(
                        float(row.get("carbohydrate_g") or 0)
                        + float(staple.get("carbohydrate_g") or 0),
                        1,
                    )
                except (TypeError, ValueError):
                    pass
        out.append(row)
    return out


def _merge_diagnosis_history(base, extra):
    seen = set()
    out = []
    for item in list(base or []) + list(extra or []):
        key = (
            str(item.get("recipe_name") or ""),
            str(item.get("cooked_at") or "")[:10],
            str(item.get("master_id") or ""),
        )
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def _food_mbti_history_rows():
    rows = []
    try:
        raw = get_recent_cooking_history(days=365, limit=80)
    except Exception:
        raw = []
    for item in raw or []:
        row = dict(item or {})
        master = None
        if row.get("master_id"):
            master = find_master_by_id(row.get("master_id"))
        if master is None:
            master = _master_by_recipe_name(row.get("recipe_name"))
        if master:
            if not row.get("master_id"):
                row["master_id"] = master.get("id")
            if row.get("calories") in (None, ""):
                row["calories"] = master.get("calories")
            if not row.get("category"):
                row["category"] = master.get("category")
            if row.get("cooking_time") in (None, ""):
                row["cooking_time"] = master.get("cooking_time")
            if not row.get("steps"):
                row["steps"] = master.get("steps")
        rows.append(row)
    return _merge_diagnosis_history(rows, _calendar_plan_as_history_rows())


def _food_mbti_saved_recipe_rows():
    rows = []
    try:
        df = get_recipes()
    except Exception:
        return rows
    if df is None or getattr(df, "empty", True):
        return rows
    for _, raw in df.iterrows():
        details = {}
        try:
            details = json.loads(raw.get("details_json") or "{}")
        except (TypeError, json.JSONDecodeError, ValueError):
            details = {}
        if not isinstance(details, dict):
            details = {}
        fav = raw.get("is_favorite")
        try:
            is_fav = int(fav or 0) == 1
        except (TypeError, ValueError):
            is_fav = bool(fav)
        rows.append(
            {
                "recipe_name": raw.get("recipe_name"),
                "category": raw.get("category"),
                "time": raw.get("time"),
                "is_favorite": is_fav,
                "details": details,
                "master_id": details.get("master_id") or "",
            }
        )
    return rows


def _food_mbti_feedback_rows():
    rows = []
    for item in st.session_state.get("recipe_feedback") or []:
        if not isinstance(item, dict):
            continue
        row = dict(item)
        if not row.get("master_id"):
            master = _master_by_recipe_name(row.get("recipe_name"))
            if master:
                row["master_id"] = master.get("id")
        rows.append(row)
    return rows


def diagnose_food_mbti_from_session():
    """セッションとDBの履歴から食のMBTIを判定する。"""
    try:
        ensure_master_favorite_ids()
    except Exception:
        pass
    leftover_used = bool(
        st.session_state.get("rescue_recipe_ready")
        or st.session_state.get("leftover_rescue_result")
    )
    prefs = {
        "household_custom": list(st.session_state.get("household_custom") or []),
        "health_styles": list(st.session_state.get("health_styles") or []),
        "meal_styles": list(st.session_state.get("meal_styles") or []),
        "cooking_skill": st.session_state.get("cooking_skill") or "普通",
        "daily_calorie_limit": st.session_state.get("daily_calorie_limit") or 0,
        "cooking_time": st.session_state.get("recipe_cooking_time") or "",
    }
    try:
        cooking_logs_summary = get_cooking_logs_summary(days=365, limit=500)
    except Exception:
        cooking_logs_summary = None
    return _food_mbti.diagnose_food_mbti(
        feedback=_food_mbti_feedback_rows(),
        cooking_history=_food_mbti_history_rows(),
        saved_recipes=_food_mbti_saved_recipe_rows(),
        favorite_master_ids=list(st.session_state.get("master_favorite_ids") or []),
        prefs=prefs,
        leftover_used=leftover_used,
        cooking_logs_summary=cooking_logs_summary,
    )


def render_food_mbti_profile():
    """マイ味覚プロファイル: タイプカード・キャラ・解説・シェア。"""
    _food_mbti.ensure_character_placeholders()
    result = diagnose_food_mbti_from_session()
    group = result.get("group") or _food_mbti.GROUPS["healing"]

    st.markdown("##### 🍽️ マイ味覚プロファイル")
    st.caption(
        "調理フィードバック、献立カレンダーの予定と「調理完了（食べた！）」、"
        "レシピ選択履歴から食のMBTI（4文字）を判定します。"
        "グループで献立を共有している場合は、そのカレンダーも判定に使います。"
        "辛味の好みはコク旨（S）側に含めます。"
    )
    if result.get("provisional"):
        st.info(
            "まだ履歴が少ないので仮診断です。"
            "献立カレンダーの「調理完了（食べた！）」や「この料理を作った！」を残すと、"
            "タイプの精度と信頼度が上がります。"
        )
    else:
        conf_label = {
            "high": "履歴からの本診断",
            "mid": "履歴を反映した診断",
            "low": "仮診断",
        }.get(result.get("confidence"), "診断")
        st.caption(f"{conf_label}（信号 {result.get('sample_count') or 0} 件）")

    with st.container(border=True):
        st.markdown(_food_mbti.type_card_html(result), unsafe_allow_html=True)
        col_char, col_copy = st.columns([1, 1.35])
        with col_char:
            img = _food_mbti.character_image_path(group.get("id"))
            if img:
                try:
                    st.image(img, caption=result.get("char_title") or group.get("char_name"), width="stretch")
                except TypeError:
                    st.image(
                        img,
                        caption=result.get("char_title") or group.get("char_name"),
                        use_container_width=True,
                    )
            else:
                st.markdown(_food_mbti.character_frame_html(result), unsafe_allow_html=True)
            st.caption(str(group.get("tag") or "") + " ／ " + str(result.get("char_title") or ""))
        with col_copy:
            st.markdown("**キャラの特徴・食の性格**")
            st.write(result.get("catchcopy") or "")
            st.markdown("**長所**")
            for item in result.get("strengths") or []:
                st.success(item)
            st.markdown("**相性の良い料理ジャンル**")
            st.write("／".join(result.get("genres") or []))
        st.info("💡 " + str(result.get("advice") or ""))
        bars = "".join(
            _food_mbti.axis_bar_html((result.get("axis") or {}).get(key) or {})
            for key, *_rest in _food_mbti.AXIS_ORDER
        )
        st.markdown(bars, unsafe_allow_html=True)

    st.markdown("**診断画像を保存**")
    st.caption("保存した画像はLINEやInstagramでシェアできます！")
    try:
        image_bytes = _food_mbti.generate_share_image(result)
    except Exception:
        image_bytes = b""
    if image_bytes:
        st.download_button(
            "MBTI診断画像を保存",
            data=image_bytes,
            file_name=f"food-mbti-{result.get('code') or 'type'}.png",
            mime="image/png",
            type="primary",
            use_container_width=True,
            key="food_mbti_download_image",
        )
    else:
        st.caption("診断画像を作れませんでした。ページを再読み込みしてください。")


def render_nutrition_dashboard():
    """栄養バランス診断 + マイ味覚プロファイル。"""
    st.header("📊 栄養診断")
    tab_balance, tab_mbti = st.tabs(["📊 栄養バランス", "🍽️ マイ味覚プロファイル"])
    with tab_balance:
        render_nutrition_balance_panel()
    with tab_mbti:
        render_food_mbti_profile()


_MYPAGE_LETTER_JA = {
    "S": "コク旨",
    "A": "さっぱり",
    "F": "爆速",
    "C": "こだわり",
    "H": "ヘルシー",
    "J": "満足",
    "R": "定番",
    "E": "冒険",
}


def _mypage_display_name():
    if st.session_state.get("is_admin"):
        return str(st.session_state.get("admin_username") or "管理者")
    if st.session_state.get("auth_is_anonymous"):
        return "ゲスト"
    return str(st.session_state.get("auth_username") or "").strip() or "ゲスト"


def _mypage_parse_day(raw):
    text = str(raw or "")[:10]
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _mypage_when_label(cooked_at, slot=""):
    day = _mypage_parse_day(cooked_at)
    slot_ja = {
        "breakfast": "朝食",
        "lunch": "昼食",
        "dinner": "夕食",
    }.get(str(slot or "").strip().lower(), "")
    if day is None:
        return str(cooked_at or "日時不明")[:16]
    today = date.today()
    delta = (today - day).days
    if delta == 0:
        base = "今日"
    elif delta == 1:
        base = "昨日"
    elif 1 < delta < 7:
        base = f"{delta}日前"
    else:
        base = f"{day.month}/{day.day}"
    return f"{base}・{slot_ja}" if slot_ja else base


def _mypage_streak(dates, today):
    dates = dates or set()
    cursor = today
    if cursor not in dates:
        cursor = today - timedelta(days=1)
        if cursor not in dates:
            return 0
    streak = 0
    while cursor in dates:
        streak += 1
        cursor -= timedelta(days=1)
    return streak


def _mypage_milestone(total):
    if total >= 100:
        return "100食達成！"
    if total >= 10:
        return "10食達成"
    if total >= 1:
        return "はじめての自炊"
    return "最初の一皿を記録しよう"


def _mypage_history_bundle():
    try:
        hist = list(get_recent_cooking_history(days=365, limit=400) or [])
    except Exception:
        hist = []
    dates = set()
    for item in hist:
        day = _mypage_parse_day(item.get("cooked_at"))
        if day:
            dates.add(day)
    calendar_recent = []
    plan = st.session_state.get("meal_calendar_plan") or {}
    if isinstance(plan, dict):
        for day in plan.get("days") or []:
            cooked_at = str(day.get("date") or "")[:10]
            day_d = _mypage_parse_day(cooked_at)
            for slot, _label in MEAL_CALENDAR_SLOTS:
                meal = day.get(slot)
                if not isinstance(meal, dict) or not meal.get("eaten"):
                    continue
                if day_d:
                    dates.add(day_d)
                master_id = meal.get("master_id") or ""
                lookup = globals().get("_meal_master_id")
                if not master_id and callable(lookup):
                    master_id = lookup(meal) or ""
                calendar_recent.append(
                    {
                        "recipe_name": meal.get("name") or "料理",
                        "cooked_at": cooked_at,
                        "slot": slot,
                        "master_id": master_id,
                        "calories": meal.get("calories") or meal.get("estimated_calories"),
                        "stamp": meal.get("stamp") or "",
                        "quick_comment": meal.get("quick_comment") or "",
                        "difficulty": meal.get("difficulty") or "",
                    }
                )
    return hist, dates, calendar_recent


def _mypage_open_item(item):
    item = item if isinstance(item, dict) else {}
    master = None
    if item.get("master"):
        master = item.get("master")
    elif item.get("master_id"):
        master = find_master_by_id(item.get("master_id"))
    if master is None:
        master = _master_by_recipe_name(item.get("recipe_name") or item.get("name"))
    if master and master.get("id"):
        st.session_state["selected_master_id"] = master.get("id")
        stay_on_recipe_screen(RECIPE_SUB_MASTER)
        st.rerun()
        return
    details = item.get("details")
    if isinstance(details, dict) and details:
        st.session_state["recipe_result"] = normalize_meal_recipe(details)
        st.session_state["cook_step"] = 0
        st.session_state["cook_scale"] = 1.0
        st.session_state.pop("nutrient_boost_recipe", None)
        stay_on_recipe_screen(RECIPE_SUB_AI)
        st.rerun()
        return
    stay_on_recipe_screen(RECIPE_SUB_HISTORY)
    st.rerun()


def _mypage_favorites():
    items = []
    seen = set()
    try:
        ensure_master_favorite_ids()
    except Exception:
        pass
    for mid in st.session_state.get("master_favorite_ids") or []:
        master = find_master_by_id(mid)
        if not master:
            continue
        key = str(master.get("id") or master.get("name") or "")
        if not key or key in seen:
            continue
        seen.add(key)
        items.append(
            {
                "id": master.get("id"),
                "name": master.get("name") or "レシピ",
                "subtitle": master.get("genre") or master.get("category") or "お気に入り",
                "master": master,
            }
        )
    try:
        df = get_recipes(favorite_only=True)
    except Exception:
        df = None
    if df is not None and not getattr(df, "empty", True):
        for _, raw in df.iterrows():
            name = str(raw.get("recipe_name") or "").strip()
            details = {}
            try:
                details = json.loads(raw.get("details_json") or "{}")
            except (TypeError, json.JSONDecodeError, ValueError):
                details = {}
            if not isinstance(details, dict):
                details = {}
            mid = str(details.get("master_id") or "")
            key = mid or name
            if not key or key in seen:
                continue
            seen.add(key)
            items.append(
                {
                    "id": mid or f"saved-{raw.get('id')}",
                    "name": name or "保存レシピ",
                    "subtitle": str(raw.get("category") or "保存レシピ"),
                    "master": find_master_by_id(mid) if mid else None,
                    "details": details,
                }
            )
    return items[:8]


def _mypage_do_logout():
    st.session_state["is_admin"] = False
    st.session_state["admin_username"] = ""
    _reset_user_scoped_session()
    identity = create_anonymous_user()
    _apply_user_identity(identity)
    _persist_identity_browser(identity.get("internal_id"))
    st.rerun()


def render_my_page():
    """Flutter マイページ相当: ヒーロー / ライブラリ / コントロールルーム。"""
    display_name = _mypage_display_name()
    hist, cook_dates, calendar_recent = _mypage_history_bundle()
    today = date.today()
    try:
        stats = get_user_stats() or {}
    except Exception:
        stats = {}
    try:
        badge_count = int(stats.get("cook_badge_count") or 0)
    except (TypeError, ValueError):
        badge_count = 0
    total = max(badge_count, len(hist), len(calendar_recent))
    month_dates = {d for d in cook_dates if d.year == today.year and d.month == today.month}
    month_cooked = len(month_dates)
    if today.month == 12:
        next_month = date(today.year + 1, 1, 1)
    else:
        next_month = date(today.year, today.month + 1, 1)
    month_len = (next_month - date(today.year, today.month, 1)).days
    streak = _mypage_streak(cook_dates, today)
    try:
        info = get_current_group_info() or {}
    except Exception:
        info = {}
    members = list(info.get("members") or [])
    member_count = len(members)
    next_left = 0
    for threshold in (1, 10, 100, 103):
        if total < threshold:
            next_left = threshold - total
            break
    badges = [
        ("🥄", "はじめての自炊", "1食めを記録", total >= 1),
        ("✨", "10食達成", "習慣の入口", total >= 10),
        ("🏆", "100食達成", "もう台所の常連", total >= 100),
        (
            "👨‍🍳",
            "週末シェフ",
            f"あと{max(0, 103 - total)}食" if total < 103 else "達成",
            total >= 103,
        ),
        ("🔥", "連続7日", "連続記録を伸ばす", streak >= 7),
        ("☀️", "おうちの太陽", "家族ごはん", member_count >= 2),
    ]
    recent = []
    seen_recent = set()
    for item in list(hist) + list(calendar_recent):
        key = (str(item.get("recipe_name") or ""), str(item.get("cooked_at") or "")[:10])
        if key in seen_recent:
            continue
        seen_recent.add(key)
        recent.append(item)
        if len(recent) >= 5:
            break
    favorites = _mypage_favorites()

    try:
        _food_mbti.ensure_character_placeholders()
        result = diagnose_food_mbti_from_session()
    except Exception:
        result = _food_mbti.catalog_entry("SFJR")
        result["provisional"] = True
    group = result.get("group") or _food_mbti.GROUPS.get("healing") or {}
    code = str(result.get("code") or "SFJR")
    nick = str(result.get("nickname") or "")
    char_title = str(result.get("char_title") or group.get("char_name") or "")
    catch = str(result.get("catchcopy") or "")
    emoji = str(group.get("emoji") or "💛")
    letter_html = []
    for ch in code:
        ja = _MYPAGE_LETTER_JA.get(ch)
        if not ja:
            pair = _food_mbti.LETTER_LABELS.get(ch) or ("", ch)
            ja = pair[1] if isinstance(pair, (list, tuple)) and len(pair) > 1 else ch
        letter_html.append(
            f'<div class="mypage-hero-letter"><b>{html.escape(ch)}</b>'
            f"<span>{html.escape(str(ja))}</span></div>"
        )

    greet = html.escape(display_name)
    st.markdown(
        f'<div class="mypage-greet"><h2>おかえりなさい、{greet}</h2>'
        f"<p>今日の台所を、ひとつ楽にする。</p></div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        f'<div class="mypage-hero">'
        f'<div class="mypage-hero-top">'
        f'<div class="mypage-hero-emo">{html.escape(emoji)}</div>'
        f"<div><div class=\"kicker\">食のMBTI</div>"
        f'<div class="code">{html.escape(code)}</div>'
        f'<div class="char">{html.escape(char_title)}</div></div></div>'
        f'<div class="mypage-hero-status">あなたの食生活は{html.escape(nick)}タイプ！</div>'
        f'<div class="mypage-hero-catch">{html.escape(catch)}</div>'
        f'<div class="mypage-hero-letters">{"".join(letter_html)}</div>'
        f"</div>",
        unsafe_allow_html=True,
    )
    if result.get("provisional"):
        st.caption("まだ履歴が少ないので仮診断です。作った記録を残すと精度が上がります。")

    pct = int(round(100.0 * month_cooked / month_len)) if month_len else 0
    pct = max(0, min(100, pct))
    st.markdown(
        f'<div class="mypage-stats">'
        f'<div class="mypage-stat"><div class="kicker">累計調理</div>'
        f'<div class="num">{int(total)}</div>'
        f'<div class="sub">食　{html.escape(_mypage_milestone(total))}</div></div>'
        f'<div class="mypage-stat mypage-ring-wrap">'
        f'<div class="mypage-ring" style="background: conic-gradient(#3b7a4a {pct}%, #e7eee8 0);">'
        f"<span>{int(month_cooked)}</span></div>"
        f"<div class=\"kicker\">今月の自炊</div>"
        f"<div class=\"sub\">{int(month_cooked)} / {int(month_len)}日</div></div></div>",
        unsafe_allow_html=True,
    )

    week_ja = "月火水木金土日"
    monday = today - timedelta(days=today.weekday())
    dots = []
    for i in range(7):
        day = monday + timedelta(days=i)
        on = " on" if day in cook_dates else ""
        inner = "✓" if day in cook_dates else str(day.day)
        dots.append(
            f'<div class="mypage-day"><div class="mypage-dot{on}">{html.escape(inner)}</div>'
            f"<small>{week_ja[i]}</small></div>"
        )
    st.markdown(
        f'<div class="mypage-week-card">'
        f'<div style="display:flex;justify-content:space-between;align-items:center;">'
        f'<b>連続記録</b><span style="color:#3b7a4a;font-weight:800;">{int(streak)}日連続</span></div>'
        f'<div class="mypage-week">{"".join(dots)}</div></div>',
        unsafe_allow_html=True,
    )

    cap_next = f"次のバッジまであと{next_left}食" if next_left else "主要な調理バッジを達成済み"
    st.markdown(
        f'<div class="mypage-section">実績バッジ</div>'
        f'<div class="mypage-cap">{html.escape(cap_next)}</div>',
        unsafe_allow_html=True,
    )
    badge_cards = []
    for emo, title, caption, unlocked in badges:
        klass = "on" if unlocked else "off"
        badge_cards.append(
            f'<div class="mypage-badge {klass}"><span class="emo">{html.escape(emo)}</span>'
            f'<div class="ttl">{html.escape(title)}</div>'
            f'<div class="cap">{html.escape(caption)}</div></div>'
        )
    st.markdown(
        f'<div class="mypage-hscroll">{"".join(badge_cards)}</div>',
        unsafe_allow_html=True,
    )

    st.markdown(
        '<div class="mypage-section">マイライブラリ</div>'
        '<div class="mypage-cap">作ったもの・好きなものへ、すぐ戻る</div>',
        unsafe_allow_html=True,
    )
    if not recent:
        st.caption("献立カレンダーの「調理完了（食べた！）」や「この料理を作った！」がここに残ります。")
    else:
        cols = st.columns(len(recent))
        for index, item in enumerate(recent):
            name = str(item.get("recipe_name") or "料理").strip() or "料理"
            master = None
            if item.get("master_id"):
                master = find_master_by_id(item.get("master_id"))
            if master is None:
                master = _master_by_recipe_name(name)
            with cols[index]:
                src = master_illustration_path(master) if master else ""
                if src:
                    try:
                        st.image(src, width=168)
                    except Exception:
                        pass
                st.markdown(f"**{name}**")
                st.caption(_mypage_when_label(item.get("cooked_at"), item.get("slot")))
                kcal = item.get("calories")
                if kcal not in (None, "", 0):
                    try:
                        st.caption(f"{int(kcal)} kcal")
                    except (TypeError, ValueError):
                        pass
                memo = str(item.get("memo") or "").strip()
                if memo:
                    st.caption("メモ: " + memo)
                if st.button("もう一度作る", key=f"mypage_recook_{index}", use_container_width=True):
                    payload = dict(item)
                    if master:
                        payload["master"] = master
                    _mypage_open_item(payload)

    st.markdown("**お気に入り**")
    if not favorites:
        st.caption("定番レシピの⭐を付けると、ここに並びます。")
    else:
        with st.container(border=True):
            for index, fav in enumerate(favorites):
                label = f"{fav.get('name') or 'レシピ'}  —  {fav.get('subtitle') or ''}"
                if st.button(label, key=f"mypage_fav_{index}_{fav.get('id')}", use_container_width=True):
                    _mypage_open_item(fav)

    st.markdown(
        '<div class="mypage-section">コントロールルーム</div>'
        '<div class="mypage-cap">普段はしまっておく設定。変更は左のサイドバーからもできます。</div>',
        unsafe_allow_html=True,
    )
    custom = [x for x in (st.session_state.get("household_custom") or []) if x]
    ng = [x for x in (st.session_state.get("household_ng") or []) if x]
    extra_ng = str(st.session_state.get("allergies") or "").strip()
    owned = [x for x in (st.session_state.get("owned_seasonings") or []) if x]
    with st.container(border=True):
        with st.expander("⚙️ 世帯カスタマイズ", expanded=False):
            st.caption("糖質オフ・子供向け・減塩・高タンパク")
            if custom:
                st.write("、".join(custom))
            else:
                st.caption("まだ選んでいません。左のサイドバーから設定できます。")
        with st.expander("🚫 絶対NG食材 / 常備調味料", expanded=False):
            st.caption("提案と買い物リストの前提")
            st.write("NG: " + ("、".join(ng) if ng else "なし"))
            if extra_ng:
                st.write("その他NG: " + extra_ng)
            st.write("常備調味料: " + ("、".join(owned) if owned else "未設定"))
        with st.expander("👨‍👩‍👧‍👦 ファミリーグループ設定", expanded=False):
            st.caption("招待リンクを共有し、相手が「参加する」を許可したときだけ入ります。名前では入れません。")
            st.write(f"グループ: {info.get('group_name') or '未作成'}")
            if not members:
                st.caption("メンバーはまだいません。")
            for member in members:
                mark = "あなた" if member.get("is_self") else (member.get("role") or "member")
                st.write(f"- {member.get('display_name') or 'メンバー'}（{mark}）")
            token = st.session_state.get("group_invite_token") or ""
            if token:
                invite_url = f"{public_app_base_url()}/?group_invite={quote(token, safe='')}"
                st.code(invite_url, language=None)
            if info.get("is_admin") and st.button("招待リンクを作る", key="mypage_group_invite"):
                result_inv = create_group_invite()
                if result_inv.get("ok"):
                    st.session_state["group_invite_token"] = result_inv.get("token") or ""
                    st.session_state["group_invite_expires"] = result_inv.get("expires_at") or ""
                    st.session_state["group_invite_name"] = result_inv.get("group_name") or info.get(
                        "group_name"
                    )
                    st.rerun()
                else:
                    st.error(result_inv.get("message") or "招待リンクを作れませんでした。")
        with st.expander("👤 プロフィール情報", expanded=False):
            st.caption("性別・活動量（基礎代謝のベース）")
            st.write(
                f"{st.session_state.get('user_gender') or ''}／"
                f"{st.session_state.get('user_age_group') or ''}／"
                f"{st.session_state.get('user_activity_level') or ''}"
            )
            st.caption("変更は左のサイドバーのパーソナライズ設定から。")
        with st.expander("🔐 アカウント管理", expanded=False):
            st.caption("ログアウトなどの基本操作")
            if st.session_state.get("auth_is_anonymous") and not st.session_state.get("is_admin"):
                st.write("ゲストとして利用中")
                st.caption("この端末の内部IDで在庫を保存しています。アカウント作成は左のサイドバーから。")
            else:
                st.write(f"ログイン中: {display_name}")
                if st.button("ログアウト", key="mypage_logout", use_container_width=True):
                    _mypage_do_logout()
                st.caption("アカウント作成・ログインは左のサイドバーから。")

    if st.button("🍽️ マイ味覚プロファイルの詳細を見る", key="mypage_open_mbti"):
        request_nav(NAV_NUTRITION)
        st.rerun()


def _nutrition_target_macros(ref):
    """目安エネルギーから脂質・炭水化物の目安gを概算する。"""
    ref = ref or {}
    try:
        energy = float(ref.get("energy_kcal") or 2000)
    except (TypeError, ValueError):
        energy = 2000.0
    try:
        protein = float(ref.get("protein_g") or 65)
    except (TypeError, ValueError):
        protein = 65.0
    try:
        fiber = float(ref.get("fiber_g") or 18)
    except (TypeError, ValueError):
        fiber = 18.0
    try:
        salt = float(ref.get("salt_g") or 7.5)
    except (TypeError, ValueError):
        salt = 7.5
    return {
        "calories": energy,
        "protein_g": protein,
        "fat_g": round(energy * 0.25 / 9.0, 1),
        "carbohydrate_g": round(energy * 0.575 / 4.0, 1),
        "fiber_g": fiber,
        "salt_g": salt,
    }


def render_today_nutrition_intake(ref):
    """カレンダーの「食べた！」などから加算した、本日の摂取栄養と達成率。"""
    try:
        totals = get_daily_nutrition_totals()
        entries = get_daily_nutrition_entries()
    except Exception:
        totals = {
            "calories": 0,
            "protein_g": 0,
            "fat_g": 0,
            "carbohydrate_g": 0,
            "fiber_g": 0,
            "salt_g": 0,
            "count": 0,
        }
        entries = []
    targets = _nutrition_target_macros(ref)
    st.subheader("本日摂取した栄養")
    st.caption(
        "主菜・副菜など主食以外の記録には、年齢・性別・活動量からみた白米の目安を加算しています。"
        "世帯が糖質オフのときは小盛り（半分）です。"
    )
    # バッジは後から実装。ここでは実績データだけ裏で貯める。
    count = int(totals.get("count") or 0)
    if count <= 0 and not entries:
        st.caption(
            "まだ今日の調理記録はありません。"
            "献立カレンダーの「調理完了（食べた！）」を押すと、ここに加算されます。"
        )
        return
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric(
        "エネルギー",
        f"{int(round(totals.get('calories') or 0))} kcal",
        f"目安 {int(targets['calories'])} kcal",
        delta_color="off",
    )
    c2.metric(
        "たんぱく質",
        f"{round(totals.get('protein_g') or 0, 1)} g",
        f"目安 {targets['protein_g']} g",
        delta_color="off",
    )
    c3.metric(
        "脂質",
        f"{round(totals.get('fat_g') or 0, 1)} g",
        f"目安 {targets['fat_g']} g",
        delta_color="off",
    )
    c4.metric(
        "炭水化物",
        f"{round(totals.get('carbohydrate_g') or 0, 1)} g",
        f"目安 {targets['carbohydrate_g']} g",
        delta_color="off",
    )
    c5.metric(
        "食塩相当量",
        f"{round(totals.get('salt_g') or 0, 1)} g",
        f"目標 {targets['salt_g']} g未満",
        delta_color="off",
    )
    rows = [
        ("エネルギー", "calories", "kcal"),
        ("たんぱく質", "protein_g", "g"),
        ("脂質", "fat_g", "g"),
        ("炭水化物", "carbohydrate_g", "g"),
        ("食物繊維", "fiber_g", "g"),
        ("食塩相当量", "salt_g", "g"),
    ]
    pct_labels = []
    pct_vals = []
    for label, key, _unit in rows:
        target = float(targets.get(key) or 0)
        taken = float(totals.get(key) or 0)
        pct = (taken / target * 100.0) if target else 0.0
        pct_labels.append(label)
        pct_vals.append(round(pct, 1))
        st.caption(f"{label} 達成率 {int(round(min(pct, 999)))}%")
        st.progress(min(1.0, max(0.0, pct / 100.0)))
    chart_df = pd.DataFrame({"栄養素": pct_labels, "達成率(%)": pct_vals})
    fig = px.bar(chart_df, x="栄養素", y="達成率(%)", range_y=[0, 150])
    fig.update_layout(margin=dict(l=10, r=10, t=10, b=10), height=260)
    st.plotly_chart(fig, use_container_width=True, key="today_nutrition_achievement")
    with st.expander("今日食べた料理", expanded=False):
        for item in entries:
            slot = item.get("slot") or ""
            prefix = f"{slot} / " if slot else ""
            extra = ""
            staple = item.get("implied_staple") or {}
            if isinstance(staple, dict) and staple.get("grams"):
                extra = f" ／ 白米みなし {int(staple.get('grams') or 0)}g"
            st.write(
                f"- **{prefix}{item.get('recipe_name')}** "
                f"{int(round(item.get('calories') or 0))} kcal"
                f"（P {round(item.get('protein_g') or 0, 1)} / "
                f"F {round(item.get('fat_g') or 0, 1)} / "
                f"C {round(item.get('carbohydrate_g') or 0, 1)} / "
                f"塩 {round(item.get('salt_g') or 0, 1)} g）{extra}"
            )


def render_nutrition_balance_panel():
    """フェーズ4: 栄養バランス診断画面"""
    st.caption(
        "献立カレンダーの「調理完了（食べた！）」と「🍽️ この料理を作った！」した献立が対象です。"
        "グループで献立を共有している場合は、そのカレンダーの調理済みも診断に使います。"
        "未調理の提案は本日の摂取量には含めません。"
    )
    profile = {
        "gender": st.session_state.get("user_gender") or DEFAULT_PROFILE_GENDER,
        "age_group": st.session_state.get("user_age_group") or DEFAULT_PROFILE_AGE_GROUP,
        "activity_level": st.session_state.get("user_activity_level") or DEFAULT_PROFILE_ACTIVITY,
    }
    ref = get_nutrition_reference(
        profile["gender"], profile["age_group"], profile["activity_level"]
    )
    styles = [s for s in (st.session_state.get("meal_styles") or []) if s]
    st.caption(
        f"診断基準: {profile['gender']}／{profile['age_group']}／{profile['activity_level']}"
        + (f"／食事スタイル: {'、'.join(styles)}" if styles else "")
        + f"　（目安 {ref['energy_kcal']} kcal/日・たんぱく質 {ref['protein_g']} g・食塩 {ref['salt_g']} g未満）"
    )
    render_today_nutrition_intake(ref)
    score = compute_comprehensive_nutrition_score(ref)
    st.metric("総合栄養スコア", f"{score} / 100")
    st.caption("直近7日の摂取カロリー達成度とPFCバランスから算出します。")
    try:
        trend = get_nutrition_calorie_trend(days=7)
    except Exception:
        trend = []
    if trend:
        trend_df = pd.DataFrame(trend)
        if not trend_df.empty:
            fig_trend = px.line(
                trend_df,
                x="date",
                y="calories",
                markers=True,
                labels={"date": "日付", "calories": "摂取kcal"},
            )
            fig_trend.update_layout(margin=dict(l=10, r=10, t=10, b=10), height=240)
            st.plotly_chart(fig_trend, use_container_width=True, key="calorie_trend_7d")

    history = _annotate_history_implied_staple(
        _merge_diagnosis_history(
            get_recent_cooking_history(days=7, limit=10),
            _calendar_plan_as_history_rows(eaten_only=True),
        )[:10]
    )
    if not history:
        st.info(
            "まずは料理を作って履歴を貯めましょう！"
            "献立カレンダーの「調理完了（食べた！）」や「🍽️ この料理を作った！」で診断に使われます。"
        )
    else:
        with st.expander("診断に使う直近の食事", expanded=False):
            for item in history:
                ings = "、".join(item.get("ingredients") or []) or "食材情報なし"
                st.write(
                    f"- **{item.get('recipe_name')}**（{item.get('cooked_at') or '日時不明'} / {item.get('source')}）: {ings}"
                )
        if st.button("📊 過去の食事から栄養バランスを診断する", type="primary", key="run_nutrition"):
            if not st.session_state.get("gemini_key"):
                st.error(GEMINI_KEY_MISSING_MSG)
            else:
                try:
                    hist_fp = [
                        (item.get("recipe_name"), item.get("cooked_at"), tuple(item.get("ingredients") or []))
                        for item in history
                    ]
                    sig = _ai_signature(
                        "nutrition",
                        hist_fp,
                        profile,
                        styles,
                        st.session_state.get("diet_restrictions"),
                        st.session_state.get("life_stage_needs"),
                        st.session_state.get("pet_share"),
                    )
                    _ai_run_cached(
                        "nutrition_result",
                        sig,
                        lambda: analyze_nutrition_balance(
                            history,
                            st.session_state["gemini_key"],
                            profile=profile,
                            meal_styles=styles,
                        ),
                    )
                except Exception as e:
                    _ai_exc(e)

    if st.button("🧪 サンプル診断でレシピ提案を試す", key="nutrition_sample"):
        st.session_state["nutrition_result"] = dict(SAMPLE_NUTRITION_RESULT)
        st.rerun()

    result = st.session_state.get("nutrition_result")
    if not result:
        return

    flash = st.session_state.pop("nutrition_shop_flash", None)
    if flash:
        st.success(flash)
        just_added = st.session_state.get("nutrition_shop_just_added") or []
        if just_added:
            st.caption(
                "追加した食材: "
                + "、".join(just_added)
                + "　→「🛒 買い物リスト」タブで確認できます。"
            )

    score = result.get("score", 0)
    st.metric("総合栄養スコア", f"{score} / 100")
    render_nutrition_radar(result.get("nutrition_analysis") or {})
    used_ref = result.get("reference") or ref
    st.caption(
        f"比較した基準: 推定エネルギー約 {used_ref.get('energy_kcal')} kcal／"
        f"たんぱく質約 {used_ref.get('protein_g')} g／鉄約 {used_ref.get('iron_mg')} mg／"
        f"食塩 {used_ref.get('salt_g')} g未満（{used_ref.get('source') or ''}）"
    )
    summary = str(result.get("summary") or "").strip()
    if summary and not _looks_like_image_prompt(summary):
        st.write(summary)

    col_good, col_lack = st.columns(2)
    with col_good:
        st.subheader("👍 良い点")
        goods = result.get("good_points") or []
        if goods:
            for g in goods:
                st.success(g)
        else:
            st.caption("特記事項はありません")
    with col_lack:
        st.subheader("⚠️ 不足ポイント")
        lacks = result.get("lacking_nutrients") or []
        if lacks:
            for x in lacks:
                st.warning(x)
        else:
            st.caption("大きな不足は見当たりません")

    lacks = result.get("lacking_nutrients") or []
    st.info(format_positive_nutrition_advice(result))

    st.subheader("📖 不足栄養を補う定番レシピ")
    if lacks:
        st.caption(
            "単体の食材ではなく、不足栄養を含む Master Recipes（定番レシピ）を提案します。"
            "足りない材料はカードから買い物リストへ送れます。"
        )
        render_nutrition_master_cards(lacks)
    else:
        st.caption("大きな不足はありません。今の食事バランスを維持しましょう。")

    age_advice = str(result.get("age_group_advice") or "").strip()
    if age_advice and not _looks_like_image_prompt(age_advice):
        st.caption("🧑‍⚕️ " + age_advice)


def _qp_get(name):
    if name not in st.query_params:
        return None
    val = st.query_params[name]
    if isinstance(val, list):
        return val[0] if val else ""
    return val


def _qp_delete(*names):
    for name in names:
        if name in st.query_params:
            del st.query_params[name]


def _visible_nutrient_labels(values):
    out = []
    for raw in values or []:
        text = str(raw or "").strip()
        if text and not _looks_like_image_prompt(text) and len(text) <= 20:
            out.append(text)
    return out


def _show_recipe_illustration_bytes(data):
    if not data:
        return
    try:
        st.image(data, caption="水彩・手書き風の料理イラスト", width="stretch")
    except TypeError:
        st.image(data, caption="水彩・手書き風の料理イラスト", use_container_width=True)


def render_recipe_watercolor_image(recipe, cache_key="recipe_illustration"):
    """献立の水彩イラストを生成して表示する。英文プロンプトは出さない。"""
    recipe = recipe or {}
    image_url = str(recipe.get("image_url") or "").strip()
    if image_url or recipe.get("source") == "master":
        show_recipe_picture(image_url)
        return
    sig = _ai_signature(
        "illustration",
        recipe.get("recipe_name"),
        recipe.get("image_prompt"),
        [
            d.get("recipe_name")
            for d in (recipe.get("dishes") or [])
            if isinstance(d, dict)
        ],
    )
    err_key = f"{cache_key}__err"
    cached = st.session_state.get(cache_key)
    if cached and st.session_state.get(f"{cache_key}__sig") == sig:
        _show_recipe_illustration_bytes(cached)
        if st.button("イラストを描き直す", key=f"{cache_key}_redraw"):
            st.session_state.pop(cache_key, None)
            st.session_state.pop(f"{cache_key}__sig", None)
            st.session_state.pop(err_key, None)
            st.rerun()
        return

    if st.session_state.get(f"{cache_key}__sig") == sig and st.session_state.get(err_key):
        st.caption("水彩イラストは今回表示できませんでした。レシピ本文はそのまま使えます。")
        if st.button("水彩イラストを再生成", key=f"{cache_key}_retry"):
            st.session_state.pop(err_key, None)
            st.rerun()
        return

    if not st.session_state.get("gemini_key"):
        st.caption("水彩イラストの生成には Gemini API キーが必要です。")
        return

    try:
        data, _cached = _ai_run_cached(
            cache_key,
            sig,
            lambda: generate_recipe_illustration(
                recipe, st.session_state["gemini_key"]
            ),
        )
        st.session_state.pop(err_key, None)
        _show_recipe_illustration_bytes(data)
    except ApiQuotaExceeded:
        st.session_state[err_key] = "quota"
        st.session_state[f"{cache_key}__sig"] = sig
    except Exception as e:
        st.session_state[err_key] = "fail"
        st.session_state[f"{cache_key}__sig"] = sig
        _ai_exc(e)


def render_recipe_nutrition_snapshot(recipe, show_calories=True):
    """生成直後の献立に含まれる栄養素・不足栄養素を簡易表示する。画像プロンプトは出さない。"""
    recipe = recipe or {}
    calories = recipe.get("total_calories")
    suggestion = str(recipe.get("nutrition_supplement_suggestion") or "").strip()
    if _looks_like_image_prompt(suggestion):
        suggestion = ""
    included = _visible_nutrient_labels(recipe.get("included_nutrients") or [])
    missing = _visible_nutrient_labels(recipe.get("missing_nutrients") or [])
    # image_prompt の英文は画面に出さない。イラスト本体は render_recipe_watercolor_image で表示。
    if show_calories and calories:
        people = servings_count_from_text(recipe.get("servings"))
        st.metric("1人あたり", format_per_person_kcal(calories, people))
        st.caption(f"合計 {int(round(float(calories)))} kcal（{people}人分）")
    if suggestion:
        st.info("➕ " + suggestion)
    if not included and not missing and not (show_calories and calories):
        return
    st.markdown("##### 🥗 この献立の栄養素")
    col_n1, col_n2 = st.columns(2)
    with col_n1:
        st.success("含まれる主な栄養素")
        if included:
            st.markdown(" ".join(f"`{n}`" for n in included))
        else:
            st.caption("情報なし")
    with col_n2:
        st.warning("不足しやすい栄養素")
        if missing:
            st.markdown(" ".join(f"`{n}`" for n in missing))
        else:
            st.caption("特に目立つ不足はありません")

    if missing:
        st.multiselect(
            "栄養補完の構成（複数選択可）",
            NUTRIENT_BOOST_SLOT_OPTIONS,
            key="nutrient_boost_slots",
            help="不足栄養素を補う品目を選んでください。AIレシピ提案と同じく複数選択できます。デフォルトは副菜です。",
        )
        if st.button(
            "💡 不足している栄養素を補う一品を追加提案する",
            key="nutrient_boost_suggest_btn",
        ):
            if not st.session_state.get("gemini_key"):
                st.error(GEMINI_KEY_MISSING_MSG)
            else:
                slots = [
                    s
                    for s in normalize_slot_list(
                        st.session_state.get("nutrient_boost_slots")
                    )
                    if s in NUTRIENT_BOOST_SLOT_OPTIONS
                ]
                if not slots:
                    st.warning("栄養補完の品目を少なくとも1つ選んでください。")
                else:
                    try:
                        sig = _ai_signature(
                            "boost",
                            recipe.get("recipe_name"),
                            recipe.get("missing_nutrients"),
                            slots,
                            st.session_state.get("allergies"),
                            st.session_state.get("diet_restrictions"),
                            st.session_state.get("health_styles"),
                            st.session_state.get("life_stage_needs"),
                            st.session_state.get("pet_share"),
                        )
                        boost, cached = _ai_run_cached(
                            "nutrient_boost_recipe",
                            sig,
                            lambda: generate_nutrient_boost_recipe(
                                recipe,
                                st.session_state["gemini_key"],
                                meal_slots=slots,
                                prefs=current_recipe_prefs(),
                            ),
                        )
                        st.session_state["boost_cook_step"] = 0
                        st.session_state["boost_cook_scale"] = 1.0
                        stay_on_recipe_screen(RECIPE_SUB_AI)
                        if not cached:
                            save_recipe(boost, is_favorite=0)
                        st.rerun()
                    except Exception as e:
                        _ai_exc(e)
    else:
        st.success("栄養バランスはバッチリです！")


def _html_esc(text):
    return (
        str(text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _substitute_caption(subs):
    if not subs:
        return ""
    if len(subs) == 1:
        label = subs[0]
    elif len(subs) == 2:
        label = "、".join(subs)
    else:
        label = f"{subs[0]}など"
    return f"（代用OK: {label}）"


def render_prep_tips_box(tips):
    text = str(tips or "").strip()
    if text and not _looks_like_image_prompt(text):
        st.info(f"💡 プロの段取り（同時進行のコツ）\n\n{text}")


def render_used_ingredients_list(ings):
    """使う順番の番号つき材料リスト。代用がある行は緑の注記を添える。"""
    rows = []
    for ing in ings or []:
        if isinstance(ing, dict):
            name = str(ing.get("name") or "").strip()
            if not name or _looks_like_image_prompt(name):
                continue
            amount = _ingredient_amount_label(ing)
            rows.append(
                {
                    "name": name,
                    "amount": amount,
                    "subs": _ingredient_substitutes(ing),
                    "suggest": _kitchen_assist.ingredient_portion_suggestion(
                        name,
                        amount,
                        st.session_state.get("taste_profile"),
                    ),
                }
            )
        else:
            text = str(ing or "").strip()
            if not text or _looks_like_image_prompt(text):
                continue
            rows.append({"name": text, "amount": "", "subs": [], "suggest": None})
    if not rows:
        st.caption("材料情報がありません")
        return
    st.caption("材料は上から使う順番です。")
    parts = ['<div class="ing-list">']
    for index, row in enumerate(rows, 1):
        amount_html = (
            f'<span class="ing-amt">{_html_esc(row["amount"])}</span>'
            if row["amount"]
            else ""
        )
        sub_html = ""
        caption = _substitute_caption(row["subs"])
        if caption:
            sub_html = f'<span class="ing-sub">{_html_esc(caption)}</span>'
        suggest = row.get("suggest") or {}
        suggest_html = suggest.get("html") or ""
        parts.append(
            '<div class="ing-row">'
            f'<span class="ing-order">{index}</span>'
            f'<span class="ing-name">{_html_esc(row["name"])}</span>'
            f"{amount_html}{sub_html}{suggest_html}"
            "</div>"
        )
    parts.append("</div>")
    st.markdown("".join(parts), unsafe_allow_html=True)


def render_dish_card(dish, heading, servings=None):
    if not dish:
        st.info(f"{heading}はありません")
        return
    dish_name = str(dish.get("recipe_name") or "").strip()
    if _looks_like_image_prompt(dish_name):
        dish_name = ""
    st.markdown(f"#### {heading} {dish_name}".strip())
    bits = [str(dish.get("category") or "ジャンル不明")]
    if dish.get("time"):
        bits.append(str(dish.get("time")))
    kcal = dish.get("total_calories")
    if kcal not in (None, "", 0, "0"):
        people = servings_count_from_text(servings or dish.get("servings"))
        bits.append(f"1人あたり {format_per_person_kcal(kcal, people)}")
    st.caption(" ／ ".join(bits))
    st.write("**材料（使う順番）**")
    render_used_ingredients_list(dish.get("used_ingredients") or [])
    render_prep_tips_box(dish.get("prep_tips"))
    st.write("**手順**")
    beginner = (st.session_state.get("cooking_skill") or "普通") == "苦手"
    step_blob = []
    for i, step in enumerate(dish.get("steps") or [], 1):
        if isinstance(step, dict):
            text = str(step.get("text") or "")
            if _looks_like_image_prompt(text):
                continue
            step_blob.append(text)
            body = _kitchen_assist.annotate_step_with_term_tips(text, enabled=beginner)
            st.markdown(
                f'<p class="recipe-step">{i}. {body}</p>',
                unsafe_allow_html=True,
            )
            for term in step.get("term_explanations") or []:
                if not isinstance(term, dict) or not term.get("term"):
                    continue
                with st.expander(f"用語：{term.get('term')}", expanded=False):
                    st.write(term.get("explanation") or "")
                    image_url = str(term.get("guide_image_url") or "").strip()
                    if not image_url:
                        found = next(
                            (
                                row
                                for row in _ux_friction.terms_in_text(term.get("term") or "")
                                if row.get("term") == term.get("term")
                            ),
                            None,
                        )
                        image_url = str((found or {}).get("guide_image_url") or "").strip()
                    if beginner and image_url:
                        st.image(image_url, caption=term.get("term"), use_container_width=True)
        else:
            if _looks_like_image_prompt(step):
                continue
            step_blob.append(str(step))
            body = _kitchen_assist.annotate_step_with_term_tips(step, enabled=beginner)
            st.markdown(
                f'<p class="recipe-step">{i}. {body}</p>',
                unsafe_allow_html=True,
            )
    if beginner:
        shown = set()
        for term in _ux_friction.terms_in_text(" ".join(step_blob)):
            image_url = str(term.get("guide_image_url") or "").strip()
            if not image_url or term.get("term") in shown:
                continue
            shown.add(term.get("term"))
            with st.expander(f"切り方ガイド：{term.get('term')}", expanded=False):
                st.write(term.get("explanation") or "")
                st.image(image_url, caption=term.get("term"), use_container_width=True)
    point = str(dish.get("point") or "").strip()
    if point and not _looks_like_image_prompt(point):
        st.caption("💡 " + point)


def render_current_shortage_panel(recipe, button_key, show_ok=True):
    """現在の在庫と照合した不足材料を表示し、買い物リストへ追加する"""
    missing = recalc_missing_against_inventory(recipe)
    if not missing:
        if show_ok:
            st.success("現在の在庫で、このレシピの必要材料は足りています。")
        return
    st.warning("現在の不足材料: " + "、".join(format_shortage_label(x) for x in missing))
    if st.button("🛒 現在の不足材料を買い物リストへ追加", key=button_key):
        added = add_missing_ingredients_to_shopping(missing, added_reason="在庫照合")
        if added:
            st.success(f"{added}件を買い物リストに追加しました（市販パッケージ単位）。")
        else:
            st.info("すでにリストにあるか、追加できる食材がありませんでした。")


def render_meal_dishes(recipe, key_prefix="meal"):
    """選択された構成の品目をタブ（複数）またはカード（1品）で表示する"""
    dishes = [d for d in (recipe.get("dishes") or []) if isinstance(d, dict)]
    if not dishes:
        st.info("品目情報がありません")
        return
    labels = []
    for d in dishes:
        slot = d.get("slot") or "料理"
        emoji = MEAL_SLOT_EMOJI.get(slot, "🍽️")
        labels.append(f"{emoji} {slot}")
    people = servings_count_from_text(recipe.get("servings"))
    if len(dishes) == 1:
        render_dish_card(dishes[0], labels[0], servings=people)
        return
    tabs = st.tabs(labels)
    for tab, dish, label in zip(tabs, dishes, labels):
        with tab:
            render_dish_card(dish, label, servings=people)


def render_nutrient_boost_recipe_panel(boost):
    """栄養補完レシピの表示と、買い物・タイマー・お気に入り・調理完了"""
    if not isinstance(boost, dict) or not boost:
        return
    boost = normalize_meal_recipe(boost)
    st.session_state["nutrient_boost_recipe"] = boost

    st.divider()
    col_h1, col_h2 = st.columns([4, 1])
    boost_title = str(boost.get("recipe_name") or "追加の一品")
    if _looks_like_image_prompt(boost_title):
        boost_title = "追加の一品"
    col_h1.subheader(f"🥗 栄養補完レシピ　{boost_title}")
    if col_h2.button("⭐ お気に入りに保存", key="fav_boost_recipe"):
        save_recipe(boost, is_favorite=1)
        st.toast("栄養補完レシピをお気に入りに保存しました！", icon="⭐")

    targets = boost.get("boosts_nutrients") or []
    if targets:
        st.caption("補う栄養素: " + " ／ ".join(targets))
    col_b1, col_b2, col_b3 = st.columns(3)
    col_b1.info(f"⏱️ {boost.get('time', '10〜15分')}")
    col_b2.success(f"🍽️ {boost.get('category', '追加一品')}")
    col_b3.info(f"👥 {boost.get('servings', selected_servings())}")
    if boost.get("composition"):
        st.caption("構成: " + " ／ ".join(boost.get("composition")))
    render_recipe_watercolor_image(boost, cache_key="boost_illustration")

    render_meal_dishes(boost, key_prefix="boost")
    render_current_shortage_panel(boost, "add_missing_boost_shop")
    render_cooking_timer_question_panel(
        boost,
        state_prefix="boost_",
        q_input_key="cook_boost_q_text",
        q_btn_key="cook_boost_q_btn",
    )

    render_meal_share_picker("boost")
    if st.button(
        "🍽️ この料理を作った！（在庫を自動で更新する）",
        type="primary",
        key="cooked_boost_recipe",
    ):
        depleted = _cook_complete_with_group(boost, share_key="boost")
        st.balloons()
        if depleted:
            names = "、".join(x["name"] for x in depleted)
            st.success(
                f"栄養補完レシピの調理完了！在庫を減算更新しました。在庫切れ（{names}）を買い物リストに追加しました。"
            )
        else:
            st.success("栄養補完レシピの調理完了！在庫を減算更新しました！")
        st.session_state.pop("nutrient_boost_recipe", None)
        st.rerun()


def render_expiry_alert_panel(key_prefix):
    """在庫タブ用: 賞味期限アラートのみ（レスキュー生成はレシピタブ）"""
    df_inv = get_inventory()
    expired, soon = get_expiry_alert_items(df_inv)
    if not expired and not soon:
        return

    with st.expander("🚨 賞味期限アラート", expanded=True):
        if expired:
            lines = []
            for x in expired:
                over = abs(x["days_left"])
                lines.append(
                    f"- **{x['name']}**（{format_qty(x['quantity'])}{x['unit']}）: "
                    f"**{over}日超過**（期限 {x['expiry_date']}）"
                )
            st.error("賞味期限切れの食材があります\n\n" + "\n".join(lines))

        if soon:
            lines = []
            for x in soon:
                if x["days_left"] == 0:
                    remain = "今日まで"
                else:
                    remain = f"残り{x['days_left']}日"
                lines.append(
                    f"- **{x['name']}**（{format_qty(x['quantity'])}{x['unit']}）: "
                    f"**{remain}**（期限 {x['expiry_date']}）"
                )
            st.warning("賞味期限が近い食材（今日〜3日以内）があります\n\n" + "\n".join(lines))
        st.caption("期限間近の食材は「🍳 レシピ」の「🪄 残り物アレンジ」で使い切れます。")


def render_leftover_rescue_panel():
    """残り物アレンジタブ用: 期限間近の食材からアレンジを出す。"""
    df_inv = get_inventory()
    expired, soon = get_expiry_alert_items(df_inv)
    if not expired and not soon:
        return

    with st.expander("🚨 残り物レスキュー（期限が近い食材で献立作成）", expanded=True):
        names = [x["name"] for x in (expired + soon)]
        st.caption("対象: " + "、".join(names))
        st.caption(
            "期限間近の食材は、登録済み定番の主菜と副菜を組み合わせて献立化します。"
            "新しい料理は作りません。1つの鍋・1品にごちゃ混ぜにはしません。"
        )
        if st.button("🚨 期限が近い食材でレシピを自動作成", type="primary", key="rescue_btn_recipe"):
            if df_inv.empty:
                st.warning("在庫がありません。")
                return
            slots = list(LEFTOVER_MENU_SLOTS)
            try:
                prefs = current_recipe_prefs(meal_slots=slots)
                inv_fp = [
                    (int(r["id"]), r["name"], format_stock_label(r))
                    for _, r in df_inv.iterrows()
                ]
                sig = _ai_signature(
                    "registered_rescue",
                    [(x.get("name"), x.get("expiry_date")) for x in (expired + soon)],
                    inv_fp,
                    slots,
                    prefs.cooking_skill,
                    prefs.daily_calorie_limit,
                    prefs.allergies,
                    prefs.diet_restrictions,
                    prefs.meal_styles,
                    prefs.life_stage_needs,
                    prefs.pet_share,
                    remembered_servings(),
                )
                res_json, cached = _ai_run_cached(
                    "recipe_result",
                    sig,
                    lambda: compose_registered_menu_recipe(
                        df_inv,
                        meal_slots=slots,
                        leftover=True,
                        leftover_items=expired + soon,
                    ),
                )
                st.session_state["cook_step"] = 0
                st.session_state["cook_scale"] = 1.0
                st.session_state["rescue_recipe_ready"] = True
                st.session_state.pop("nutrient_boost_recipe", None)
                st.session_state["recipe_opened_from_history"] = False
                stay_on_recipe_screen(RECIPE_SUB_AI)
                if not cached:
                    save_recipe(res_json, is_favorite=0)
                st.rerun()
            except Exception as e:
                _ai_exc(e)


def _inventory_stock_rows(inventory_df):
    rows = []
    if inventory_df is None or getattr(inventory_df, "empty", True):
        return rows
    for _, row in inventory_df.iterrows():
        has_stock = row.get("has_stock", 1)
        try:
            if pd.isna(has_stock):
                has_stock = True
        except (TypeError, ValueError):
            pass
        qty = row.get("quantity")
        try:
            if pd.isna(qty):
                qty = None
        except (TypeError, ValueError):
            pass
        in_stock = bool(has_stock) if has_stock not in (None, "") else True
        if not in_stock:
            try:
                in_stock = float(qty or 0) > 0
            except (TypeError, ValueError):
                in_stock = False
        if not in_stock:
            continue
        rows.append(
            {
                "name": str(row.get("name") or "").strip(),
                "quantity": qty,
                "unit": str(row.get("unit") or "").strip(),
                "expiry_date": row.get("expiry_date"),
                "created_at": row.get("created_at"),
                "category": row.get("category"),
            }
        )
    return rows


def _ingredient_substitutes(ing):
    out = []
    if not isinstance(ing, dict):
        return out
    for raw in ing.get("substitutes") or []:
        text = str(raw or "").strip()
        if text and text not in out:
            out.append(text)
    return out


def _master_ingredient_names(ing):
    """本体名・別名・代用食材を、在庫照合と不足抽出で同じ候補として扱う。"""
    names = [str(ing.get("name") or "").strip()]
    for alias in ing.get("aliases") or []:
        text = str(alias or "").strip()
        if text and text not in names:
            names.append(text)
    for sub in _ingredient_substitutes(ing):
        if sub not in names:
            names.append(sub)
    return [n for n in names if n]


def sync_inventory_session(inventory_df=None):
    """DBの在庫を session_state に載せ、マッチングはここを見る。"""
    if inventory_df is None:
        inventory_df = get_inventory()
    if inventory_df is None:
        inventory_df = pd.DataFrame()
    elif not getattr(inventory_df, "empty", True) and "has_stock" in inventory_df.columns:
        inventory_df = inventory_df[inventory_df["has_stock"].fillna(1).astype(int) != 0]
    rows = _inventory_stock_rows(inventory_df)
    st.session_state["inventory_stock"] = rows
    return rows


def _missing_caption(missing):
    if not missing:
        return "✅ 今すぐ作れます！"
    joined = " と ".join(missing)
    return f"あと {joined} があれば作れます"


def _days_until_expiry(value):
    exp = parse_expiry_date(value)
    if exp is None:
        return None
    return (exp - date.today()).days


def _ingredient_expiry_from_stock(names, stock_rows):
    """該当在庫のうち、いちばん期限が近い日数を返す。"""
    best = None
    for n in names:
        for stock in stock_rows:
            stock_name = stock.get("name")
            if not stock_name or not names_match_ingredient(n, stock_name):
                continue
            days = _days_until_expiry(stock.get("expiry_date"))
            if days is None:
                continue
            if best is None or days < best:
                best = days
    return best


def _stock_name_covering(names, stock_rows):
    """本体・別名・代用のいずれかと一致する在庫名を返す。"""
    for n in names:
        for stock in stock_rows:
            stock_name = str(stock.get("name") or "").strip()
            if stock_name and names_match_ingredient(n, stock_name):
                return stock_name
    return None


def match_master_against_inventory(master, inventory_df=None):
    """定番レシピの材料と session_state の在庫を照合する。常備調味料は判定から除外。"""
    stock_rows = st.session_state.get("inventory_stock")
    if stock_rows is None:
        stock_rows = sync_inventory_session(inventory_df)
    missing = []
    expiring = []
    annotated = []
    best_urgency = None
    for ing in master.get("ingredients") or []:
        names = _master_ingredient_names(ing)
        if not names:
            continue
        if any(is_owned_seasoning(n) for n in names):
            annotated.append({**ing, "is_expiring_soon": False})
            continue
        covered = any(
            names_match_ingredient(n, s["name"])
            for n in names
            for s in stock_rows
            if s.get("name")
        )
        days_left = _ingredient_expiry_from_stock(names, stock_rows) if covered else None
        is_soon = days_left is not None and days_left <= EXPIRING_SOON_DAYS
        annotated.append({**ing, "is_expiring_soon": is_soon, "days_left": days_left})
        if is_soon:
            expiring.append({"name": names[0], "days_left": days_left})
            if best_urgency is None or days_left < best_urgency:
                best_urgency = days_left
        if not covered:
            missing.append(names[0])
    n_miss = len(missing)
    n_needed = len(
        [
            ing
            for ing in (master.get("ingredients") or [])
            if _master_ingredient_names(ing)
            and not any(is_owned_seasoning(n) for n in _master_ingredient_names(ing))
        ]
    )
    n_covered = max(0, n_needed - n_miss)
    coverage = 1.0 if n_needed <= 0 else n_covered / n_needed
    if n_miss == 0:
        bucket = "ready"
    elif n_miss <= NEAR_MISS_MISSING_MAX:
        bucket = "almost"
    else:
        bucket = "more"
    return {
        "ready": n_miss == 0,
        "almost": 1 <= n_miss <= NEAR_MISS_MISSING_MAX,
        "missing": missing,
        "missing_count": n_miss,
        "needed_count": n_needed,
        "covered_count": n_covered,
        "coverage": coverage,
        "caption": "✅ 今すぐ作れます！" if n_miss == 0 else _missing_caption(missing),
        "bucket": bucket,
        "ingredients": annotated,
        "expiring_ingredients": expiring,
        "uses_expiring": bool(expiring),
        "expiry_urgency": best_urgency if best_urgency is not None else 999,
    }


def master_role(master):
    role = str((master or {}).get("role") or "main").strip().lower()
    return role if role in ("main", "side", "breakfast") else "main"


def is_calendar_only_master(master):
    return is_calendar_only_recipe(master)


def iter_main_masters():
    return [
        m
        for m in MASTER_RECIPES
        if master_role(m) == "main" and not is_calendar_only_master(m)
    ]


def iter_side_masters():
    return [
        m
        for m in MASTER_RECIPES
        if master_role(m) == "side" and not is_calendar_only_master(m)
    ]


def iter_gallery_masters():
    """レシピタブの一覧用。カレンダー専用の朝食・軽食は出さない。"""
    return iter_gallery_recipes(MASTER_RECIPES)


def classify_master_recipes(inventory_df=None):
    """A: 不足ゼロ / B: 不足1〜2品 / それ以外 に分ける。"""
    if st.session_state.get("inventory_stock") is None:
        sync_inventory_session(inventory_df)
    ready, almost, more = [], [], []
    for master in iter_main_masters():
        if evaluate_diet_for_master(master).get("exclude"):
            continue
        match = match_master_against_inventory(master, inventory_df)
        row = (master, match)
        if match["bucket"] == "ready":
            ready.append(row)
        elif match["bucket"] == "almost":
            almost.append(row)
        else:
            more.append(row)
    return ready, almost, more


def master_cooking_minutes(master):
    raw = master.get("cooking_time")
    try:
        if raw not in (None, ""):
            return int(raw)
    except (TypeError, ValueError):
        pass
    found = re.search(r"(\d+)", str(master.get("time") or ""))
    return int(found.group(1)) if found else 99


def master_wash_up_score(master):
    raw = master.get("wash_up_score")
    if raw in (None, ""):
        raw = master.get("tool_count")
    try:
        score = int(raw)
    except (TypeError, ValueError):
        score = 2
    return max(1, min(3, score))


def master_base_favorite_count(master):
    try:
        return max(0, int(master.get("favorite_count") or 0))
    except (TypeError, ValueError):
        return 0


def ensure_master_favorite_ids():
    """履歴のお気に入りから、定番IDのトグル状態を復元する。"""
    if "master_favorite_ids" in st.session_state:
        current = st.session_state.get("master_favorite_ids") or []
        st.session_state["master_favorite_ids"] = [
            str(x) for x in current if str(x or "").strip()
        ]
        return st.session_state["master_favorite_ids"]
    found = []
    seen = set()
    try:
        df = get_recipes(favorite_only=True)
    except Exception:
        df = None
    if df is not None and not getattr(df, "empty", True):
        for _, row in df.iterrows():
            details = {}
            try:
                details = json.loads(row.get("details_json") or "{}")
            except (TypeError, json.JSONDecodeError, ValueError):
                details = {}
            mid = str(details.get("master_id") or "").strip()
            if not mid:
                name = str(row.get("recipe_name") or details.get("recipe_name") or "").strip()
                hit = find_recipe_in_catalog(name=name)
                if hit and details.get("source") == "master":
                    mid = hit["id"]
            if mid and mid not in seen:
                seen.add(mid)
                found.append(mid)
    st.session_state["master_favorite_ids"] = found
    return found


def is_master_favorited(master_id):
    ensure_master_favorite_ids()
    return str(master_id or "") in set(st.session_state.get("master_favorite_ids") or [])


def master_favorite_count(master):
    """登録済みの人気数 + いまのユーザーがハートを付けていれば +1。"""
    base = master_base_favorite_count(master)
    if is_master_favorited((master or {}).get("id")):
        return base + 1
    return base


def _iter_saved_master_rows(master):
    master = master or {}
    mid = str(master.get("id") or "")
    name = str(master.get("name") or "")
    try:
        df = get_recipes()
    except Exception:
        return
    if df is None or getattr(df, "empty", True):
        return
    for _, row in df.iterrows():
        details = {}
        try:
            details = json.loads(row.get("details_json") or "{}")
        except (TypeError, json.JSONDecodeError, ValueError):
            details = {}
        same_id = str(details.get("master_id") or "") == mid
        same_name = (
            str(row.get("recipe_name") or "") == name and details.get("source") == "master"
        )
        if same_id or same_name:
            yield row


def _unfavorite_saved_master(master):
    """履歴に残した定番のお気に入りフラグを外す。"""
    for row in _iter_saved_master_rows(master):
        if int(row.get("is_favorite") or 0):
            toggle_favorite(int(row["id"]), 1)


def _favorite_saved_master(master):
    """既存の履歴があればフラグを戻し、なければ新規保存する。"""
    reused = False
    for row in _iter_saved_master_rows(master):
        if not int(row.get("is_favorite") or 0):
            toggle_favorite(int(row["id"]), 0)
            reused = True
        else:
            reused = True
    if not reused:
        save_recipe(master_to_recipe(master), is_favorite=1)


def toggle_master_favorite(master_id):
    """カード／詳細のハート。人気順の件数も同じランで更新する。"""
    master = find_master_by_id(master_id)
    if not master:
        return
    ensure_master_favorite_ids()
    ids = set(st.session_state.get("master_favorite_ids") or [])
    if master_id in ids:
        ids.discard(master_id)
        _unfavorite_saved_master(master)
        st.session_state["master_favorite_flash"] = ("off", master.get("name") or "")
    else:
        ids.add(master_id)
        try:
            _favorite_saved_master(master)
        except Exception:
            pass
        try:
            record_recipe_mbti_stamp(master_id, "favorite", mbti_type=current_food_mbti_code())
        except Exception:
            pass
        st.session_state["master_favorite_flash"] = ("on", master.get("name") or "")
    st.session_state["master_favorite_ids"] = list(ids)


def show_master_favorite_flash():
    flash = st.session_state.pop("master_favorite_flash", None)
    if not flash:
        return
    kind, name = flash
    if kind == "on":
        st.toast(f"「{name}」をお気に入りに追加しました", icon="❤️")
    else:
        st.toast(f"「{name}」のお気に入りを外しました", icon="🤍")


def render_master_favorite_button(master, key_prefix):
    mid = master.get("id")
    favored = is_master_favorited(mid)
    label = "❤️ お気に入り中" if favored else "🤍 お気に入り"
    kwargs = {
        "key": f"{key_prefix}_{mid}",
        "on_click": toggle_master_favorite,
        "args": (mid,),
        "use_container_width": True,
        "help": "ON/OFF すると人気順の件数にすぐ反映されます。",
    }
    if favored:
        kwargs["type"] = "primary"
    st.button(label, **kwargs)


def master_genre(master):
    cat = str(master.get("category") or "").strip()
    return cat if cat in MASTER_GENRE_OPTIONS else "その他"


def wash_up_label(score):
    try:
        return WASH_UP_LABELS.get(int(score), "普通")
    except (TypeError, ValueError):
        return "普通"


def _match_bucket_rank(match):
    bucket = match.get("bucket")
    if bucket == "ready":
        return 0
    if bucket == "almost":
        return 1
    return 2


def personal_difficulty_map():
    """自分の調理後評価から、レシピごとの最新難易度を拾う。"""
    out = {}
    for item in st.session_state.get("recipe_feedback") or []:
        if not isinstance(item, dict):
            continue
        mid = str(item.get("master_id") or "").strip()
        diff = str(item.get("difficulty") or "").strip()
        if mid and diff in DIFFICULTY_CHOICES:
            out[mid] = diff
    return out


def refresh_recipe_social_caches():
    """公開スタンプと難易度集計を一覧・詳細で共有する。"""
    try:
        st.session_state["_public_stamp_counts"] = recipe_public_stamp_counts() or {}
    except Exception:
        st.session_state["_public_stamp_counts"] = {}
    try:
        st.session_state["_difficulty_counts"] = difficulty_counts_by_recipe() or {}
    except Exception:
        st.session_state["_difficulty_counts"] = {}


def collect_master_recipe_pairs(inventory_df=None, slot=None):
    if st.session_state.get("inventory_stock") is None:
        sync_inventory_session(inventory_df)
    gallery = iter_gallery_masters()
    if slot == "すべて":
        recipes = list(gallery)
    elif slot:
        recipes = _kitchen_assist.filter_masters_by_slot(gallery, slot)
    else:
        recipes = [m for m in gallery if master_role(m) == "main"]
    recipes = [m for m in recipes if not is_calendar_only_master(m)]
    return [
        (master, match_master_against_inventory(master, inventory_df))
        for master in recipes
    ]


def _preference_genre_counts():
    history = []
    try:
        history = get_recent_cooking_history(days=120, limit=40)
    except Exception:
        history = []
    for item in history or []:
        master = _master_by_recipe_name((item or {}).get("recipe_name"))
        if master:
            item["category"] = master.get("category")
    saved = []
    try:
        saved = _food_mbti_saved_recipe_rows()
    except Exception:
        saved = []
    return _kitchen_assist.genre_frequency(
        history,
        st.session_state.get("recipe_feedback") or [],
        saved,
    )


def filter_and_sort_master_pairs(pairs, sort_mode, genres, prioritize_expiry):
    """ジャンル絞り込みのあと、選択中のソート（＋賞味期限優先）で並べる。"""
    if genres:
        allowed = set(genres)
        pairs = [item for item in pairs if master_genre(item[0]) in allowed]
    pref_counts = _preference_genre_counts() if sort_mode == MASTER_SORT_PREF else {}
    profile = st.session_state.get("taste_profile")
    mbti_code = current_food_mbti_code()
    try:
        mbti_counts = mbti_stamp_counts_by_recipe(mbti_code) if mbti_code else {}
    except Exception:
        mbti_counts = {}
    st.session_state["_mbti_code"] = mbti_code
    st.session_state["_mbti_stamp_counts"] = mbti_counts

    def sort_key(item):
        master, match = item
        expiry_rank = 0 if (prioritize_expiry and match.get("uses_expiring")) else 1
        urgency = match.get("expiry_urgency", 999) if prioritize_expiry else 0
        fav = -master_favorite_count(master)
        mbti = -int((mbti_counts or {}).get(str(master.get("id") or "")) or 0)
        mins = master_cooking_minutes(master)
        wash = master_wash_up_score(master)
        miss = match.get("missing_count", len(match.get("missing") or []))
        ready_rank = _match_bucket_rank(match)
        if sort_mode == MASTER_SORT_POPULAR:
            primary = (mbti, fav, ready_rank, mins)
        elif sort_mode == MASTER_SORT_TIME:
            primary = (mins, ready_rank, fav)
        elif sort_mode == MASTER_SORT_WASH:
            primary = (wash, mins, fav)
        elif sort_mode == MASTER_SORT_PREF:
            pref = -_kitchen_assist.preference_score(
                master,
                pref_counts,
                profile,
                favorite=is_master_favorited(master.get("id")),
            )
            primary = (pref, mbti, ready_rank, fav)
        else:
            primary = (mbti, ready_rank, miss, fav)
        return (expiry_rank, urgency) + primary

    return sorted(pairs, key=sort_key)


def apply_diet_filter_to_pairs(pairs):
    """アレルギー・除去対象のレシピを一覧から外す。"""
    kept = []
    hidden_n = 0
    for master, match in pairs:
        verdict = evaluate_diet_for_master(master)
        if verdict.get("exclude"):
            hidden_n += 1
            continue
        tagged = dict(match or {})
        tagged["diet"] = verdict
        kept.append((master, tagged))
    return kept, hidden_n


def render_meal_slot_filter():
    """主食・主菜・副菜などのカテゴリ絞り込み。"""
    options = MEAL_SLOT_FILTERS
    if "master_gallery_slot" not in st.session_state:
        st.session_state["master_gallery_slot"] = "主菜"
    if st.session_state.get("master_gallery_slot") not in options:
        st.session_state["master_gallery_slot"] = "主菜"
    if hasattr(st, "pills"):
        try:
            return st.pills("料理カテゴリ", options, key="master_gallery_slot") or "主菜"
        except TypeError:
            pass
    if hasattr(st, "segmented_control"):
        try:
            return st.segmented_control(
                "料理カテゴリ",
                options=options,
                key="master_gallery_slot",
            )
        except TypeError:
            return st.segmented_control("料理カテゴリ", options, key="master_gallery_slot")
    return st.radio("料理カテゴリ", options, key="master_gallery_slot", horizontal=True)


def render_master_gallery_filters():
    """レシピ一覧上部の並び替え・ジャンル・賞味期限フィルター。"""
    with st.container(border=True):
        st.markdown("##### 🔍 並び替え・絞り込み")
        col_sort, col_genre = st.columns(2)
        with col_sort:
            sort_mode = st.selectbox(
                "並び替え",
                MASTER_SORT_OPTIONS,
                key="master_gallery_sort",
            )
        with col_genre:
            ms_kwargs = {"key": "master_gallery_genres"}
            try:
                if "placeholder" in inspect.signature(st.multiselect).parameters:
                    ms_kwargs["placeholder"] = "すべてのジャンル"
            except (TypeError, ValueError):
                pass
            genres = st.multiselect(
                "ジャンル",
                MASTER_GENRE_OPTIONS,
                **ms_kwargs,
            )
        prioritize_expiry = st.checkbox(
            "⚠️ 賞味期限が近い食材を優先して使う",
            key="master_gallery_expiry",
        )
        st.caption("ジャンルを空にするとすべての料理を表示します。賞味期限は在庫の期限（3日以内）と照合します。")
    return sort_mode, list(genres or []), bool(prioritize_expiry)


def render_recipe_stat_badges(master, match=None, sort_mode=""):
    """カード／詳細で使う人気・時間・洗い物・ジャンルのバッジ。"""
    fav = master_favorite_count(master)
    mins = master_cooking_minutes(master)
    wash = master_wash_up_score(master)
    genre = master_genre(master)

    def badge_class(which):
        extra = " is-sort" if sort_mode == which else ""
        return f"recipe-badge{extra}"

    count, show_count = favorite_count_visible(fav)
    heart = f"❤️ {count}" if show_count else "❤️"
    bits = [
        f'<span class="{badge_class(MASTER_SORT_POPULAR)}">{heart}</span>',
        f'<span class="{badge_class(MASTER_SORT_TIME)}">⏱️ {mins}分</span>',
        (
            f'<span class="{badge_class(MASTER_SORT_WASH)}">'
            f"🧼 洗い物: {wash_up_label(wash)}</span>"
        ),
        f'<span class="recipe-badge genre">[{genre}]</span>',
    ]
    if match and match.get("uses_expiring"):
        bits.append('<span class="recipe-badge expiry">⚠️ 期限近</span>')
    if match and match.get("choimuzu"):
        bits.append('<span class="recipe-badge choimuzu">(ちょいムズ)</span>')
    badge = mbti_recommend_badge_text(
        master,
        counts=st.session_state.get("_mbti_stamp_counts"),
        mbti_code=st.session_state.get("_mbti_code"),
    )
    if badge:
        bits.append(f'<span class="recipe-badge genre">{html.escape(badge)}</span>')
    stamp_counts = (st.session_state.get("_public_stamp_counts") or {}).get(
        str(master.get("id") or "")
    ) or {}
    for label in FEEDBACK_STAMP_LABELS:
        try:
            n = int(stamp_counts.get(label) or 0)
        except (TypeError, ValueError):
            n = 0
        if n:
            bits.append(
                f'<span class="recipe-badge stamp">{html.escape(label)} {n}</span>'
            )
    st.markdown(
        f'<div class="recipe-badges">{"".join(bits)}</div>',
        unsafe_allow_html=True,
    )
    if match and match.get("uses_expiring"):
        names = "、".join(
            item["name"] for item in (match.get("expiring_ingredients") or []) if item.get("name")
        )
        if names:
            st.caption(f"⚠️ 期限が近い食材: {names}")


def master_to_recipe(master, inventory_df=None):
    """定番レシピを既存の献立JSON形に変換する。"""
    stock_rows = st.session_state.get("inventory_stock")
    if stock_rows is None:
        stock_rows = sync_inventory_session(inventory_df)
    display_ings = []
    need_ings = []
    for ing in master.get("ingredients") or []:
        names = _master_ingredient_names(ing)
        primary = ing.get("name")
        covered_name = _stock_name_covering(names, stock_rows)
        row = {
            "name": primary,
            "quantity": ing.get("quantity"),
            "unit": ing.get("unit") or "",
            "display_amount": ing.get("amount") or "",
            "aliases": list(ing.get("aliases") or []),
            "substitutes": list(ing.get("substitutes") or []),
        }
        display_ings.append(row)
        need = dict(row)
        if covered_name:
            need["name"] = covered_name
        need_ings.append(need)
    steps = [{"text": str(step)} for step in (master.get("steps") or [])]
    tips = str(master.get("prep_tips") or "").strip()
    slot_fn = getattr(_kitchen_assist, "master_meal_slot", None)
    meal_slot = (
        slot_fn(master)
        if callable(slot_fn)
        else ("副菜" if master_role(master) == "side" else "主菜")
    )
    dish = {
        "slot": meal_slot,
        "recipe_name": master.get("name"),
        "category": master.get("category") or "定番",
        "time": master.get("time"),
        "total_calories": master.get("calories") or 0,
        "used_ingredients": display_ings,
        "missing_ingredients": [],
        "steps": steps,
        "point": master.get("point") or "",
        "prep_tips": tips,
    }
    return {
        "recipe_name": master.get("name"),
        "servings": master.get("servings") or selected_servings(),
        "composition": [meal_slot],
        "category": master.get("category") or "定番",
        "time": master.get("time"),
        "total_calories": master.get("calories") or 0,
        "image_url": master_illustration_path(master),
        "image_prompt": "",
        "source": "master",
        "master_id": master.get("id"),
        "included_nutrients": list(master.get("included_nutrients") or []),
        "missing_nutrients": list(master.get("missing_nutrients") or []),
        "dishes": [dish],
        "used_ingredients": need_ings,
        "missing_ingredients": [],
        "steps": steps,
        "point": master.get("point") or "",
        "prep_tips": tips,
    }


def _add_missing_to_shopping(name):
    if add_shopping_item(name, added_reason="在庫マッチ不足", skip_duplicate=True):
        st.toast(f"「{name}」を買い物リストに追加しました", icon="🛒")
    else:
        st.toast("すでにリストにあるか、追加できませんでした。", icon="ℹ️")


def render_missing_shop_buttons(master_id, missing, key_prefix="match_shop"):
    """不足食材ごとに買い物リスト追加ボタンを出す。"""
    for index, name in enumerate(missing or []):
        left, right = st.columns([2, 1])
        left.write(f"不足: **{name}**")
        if right.button("買い物リストに追加", key=f"{key_prefix}_{master_id}_{index}"):
            _add_missing_to_shopping(name)


def servings_count_from_text(value, fallback=None):
    if fallback is None:
        fallback = MASTER_DEFAULT_SERVINGS
    found = re.search(r"(\d+)", str(value or ""))
    try:
        n = int(found.group(1)) if found else int(fallback)
    except (TypeError, ValueError):
        n = int(fallback or MASTER_DEFAULT_SERVINGS)
    return n if n > 0 else MASTER_DEFAULT_SERVINGS


def remembered_servings():
    n = servings_count_from_text(
        st.session_state.get("last_servings"), fallback=MASTER_DEFAULT_SERVINGS
    )
    return n if n in MASTER_SERVING_CHOICES else MASTER_DEFAULT_SERVINGS


def remember_servings(value, sync_recipe_select=True):
    """何人分スライダーの値をプロフィールに残す。"""
    n = servings_count_from_text(value, fallback=MASTER_DEFAULT_SERVINGS)
    if n not in MASTER_SERVING_CHOICES:
        n = MASTER_DEFAULT_SERVINGS
    prev = st.session_state.get("last_servings")
    st.session_state["last_servings"] = n
    if st.session_state.get("master_people_shared") != n:
        st.session_state["master_people_shared"] = n
    if sync_recipe_select:
        label = f"{n}人分"
        if label in SERVINGS_OPTIONS:
            if st.session_state.get("recipe_servings") != label:
                st.session_state["recipe_servings"] = label
            if st.session_state.get("servings") != label:
                st.session_state["servings"] = label
    if prev != n:
        persist_user_profile()
    return n


def master_base_servings(master):
    return servings_count_from_text((master or {}).get("servings"))


def calories_per_person(total, people):
    """レシピ全体のカロリーを人数で割った、1人あたりの整数 kcal。"""
    n = people
    if not isinstance(n, (int, float)) or isinstance(n, bool):
        n = servings_count_from_text(n)
    try:
        n = int(n)
    except (TypeError, ValueError):
        n = MASTER_DEFAULT_SERVINGS
    n = max(1, n)
    try:
        kcal = float(total or 0)
    except (TypeError, ValueError):
        return 0
    return int(round(kcal / n))


def format_per_person_kcal(total, people):
    return f"{calories_per_person(total, people)} kcal"


def _is_vague_amount(qty):
    return str(qty or "").strip() in {"少々", "適量", "適宜", ""}


def scale_ingredient_qty(qty, factor):
    if _is_vague_amount(qty):
        return qty
    try:
        n = float(qty)
    except (TypeError, ValueError):
        return qty
    scaled = n * float(factor)
    if abs(scaled - round(scaled)) < 1e-6:
        return int(round(scaled))
    return round(scaled + 1e-9, 2)


def _scale_ing_dict(ing, factor):
    if not isinstance(ing, dict):
        return ing
    row = dict(ing)
    row["quantity"] = scale_ingredient_qty(ing.get("quantity"), factor)
    row["display_amount"] = ""
    row["amount"] = _ingredient_amount_label(row)
    return row


def scale_master_recipe_payload(recipe, factor, people):
    """人数に合わせて材料の数値とカロリーをかけ算する。少々・適量はそのまま。"""
    recipe = recipe or {}
    cal = recipe.get("total_calories") or 0
    try:
        calories = int(round(float(cal) * float(factor)))
    except (TypeError, ValueError):
        calories = cal
    dishes = []
    for dish in recipe.get("dishes") or []:
        d = dict(dish)
        d["used_ingredients"] = [
            _scale_ing_dict(x, factor) for x in (dish.get("used_ingredients") or [])
        ]
        d["total_calories"] = calories
        dishes.append(d)
    out = dict(recipe)
    out["servings"] = f"{int(people)}人分"
    out["total_calories"] = calories
    out["dishes"] = dishes
    out["used_ingredients"] = [
        _scale_ing_dict(x, factor) for x in (recipe.get("used_ingredients") or [])
    ]
    return out


def _household_menu_flags():
    custom = [str(x) for x in (st.session_state.get("household_custom") or [])]
    return {
        "kids_mild": any("子供" in x or "マイルド" in x for x in custom),
        "high_protein": any("タンパク" in x for x in custom),
        "low_carb": any("糖質" in x or "ロカボ" in x for x in custom),
        "reduce_salt": any("減塩" in x for x in custom),
    }


def _inventory_rows_for_menu(inventory_df, priority_names=None):
    pri = {str(n).strip() for n in (priority_names or []) if str(n).strip()}
    rows = []
    if inventory_df is None or getattr(inventory_df, "empty", True):
        return rows
    for _, row in inventory_df.iterrows():
        name = str(row.get("name") or "").strip()
        if not name:
            continue
        rows.append(
            {
                "id": row.get("id"),
                "name": name,
                "quantity": row.get("quantity"),
                "unit": row.get("unit") or "",
                "has_stock": True,
                "expiry_date": str(row.get("expiry_date") or ""),
                "category": row.get("category") or "",
                "priority": name in pri,
            }
        )
    return rows


def _registered_catalog_cards(leftover_names=None):
    needles = [str(n).strip() for n in (leftover_names or []) if str(n).strip()]
    scored = []
    by_id = {}
    for master in iter_gallery_masters():
        if evaluate_diet_for_master(master).get("exclude"):
            continue
        card = _ux_friction.catalog_card(master)
        rid = str(card.get("id") or "")
        if not rid:
            continue
        by_id[rid] = master
        score = 0
        blob = _ux_friction.master_search_blob(master)
        for name in needles:
            if name and name in blob:
                score += 3
            elif name and any(names_match_ingredient(name, other) for other in (blob,)):
                score += 2
        scored.append((score, card))
    scored.sort(key=lambda item: -item[0])
    return [card for _score, card in scored], by_id


def compose_registered_menu_recipe(
    inventory_df,
    meal_slots=None,
    leftover=False,
    extra=None,
    leftover_items=None,
):
    """Gemini が創作せず、登録済み定番の ID 組み合わせから献立を組む。"""
    extra = extra if isinstance(extra, dict) else {}
    leftover_names = []
    for item in leftover_items or []:
        if isinstance(item, dict):
            name = str(item.get("name") or "").strip()
        else:
            name = str(item or "").strip()
        if name:
            leftover_names.append(name)
    catalog, by_id = _registered_catalog_cards(leftover_names)
    if leftover:
        slots = list(LEFTOVER_MENU_SLOTS)
    else:
        slots = list(meal_slots or DEFAULT_MEAL_SLOTS)
    payload = {
        "catalog": catalog,
        "leftover_rescue": leftover,
        "meal_slots": slots,
        "ingredients": _inventory_rows_for_menu(inventory_df, leftover_names),
        "servings": selected_servings(),
        "free_request": extra.get("free_request") or "",
        "genre": extra.get("genre") or "",
        "cooking_skill": st.session_state.get("cooking_skill") or "普通",
        "household": _household_menu_flags(),
        "allergies": st.session_state.get("allergies") or "",
    }
    try:
        import ai_v2 as _ai_v2

        raw = _ai_v2.select_registered_menu(payload)
    except Exception:
        raw = _ux_friction.stub_pick_dishes(catalog, slots, leftover=leftover)
    if not isinstance(raw, dict):
        raw = _ux_friction.stub_pick_dishes(catalog, slots, leftover=leftover)
    masters = []
    seen = set()
    for row in raw.get("dishes") or []:
        if not isinstance(row, dict):
            continue
        rid = str(row.get("recipe_id") or row.get("id") or "").strip()
        master = by_id.get(rid)
        if master and rid not in seen:
            seen.add(rid)
            masters.append(master)
    if leftover:
        roles = {master_role(m) for m in masters}
        if "main" not in roles:
            extra_main = next(
                (
                    by_id[str(card.get("id"))]
                    for card in catalog
                    if str(card.get("role") or "") == "main"
                    and str(card.get("id") or "") not in seen
                    and by_id.get(str(card.get("id")))
                ),
                None,
            )
            if extra_main:
                masters.insert(0, extra_main)
                seen.add(str(extra_main.get("id") or ""))
        if "side" not in roles:
            extra_side = next(
                (
                    by_id[str(card.get("id"))]
                    for card in catalog
                    if str(card.get("role") or "") == "side"
                    and str(card.get("id") or "") not in seen
                    and by_id.get(str(card.get("id")))
                ),
                None,
            )
            if extra_side:
                masters.append(extra_side)
    if not masters:
        raise ValueError("組み合わせできる定番レシピがありません。")
    people = servings_count_from_text(selected_servings())
    dishes = []
    used = []
    names = []
    kcal = 0
    for master in masters:
        base = master_base_servings(master) or MASTER_DEFAULT_SERVINGS
        factor = float(people) / float(base)
        rec = scale_master_recipe_payload(
            master_to_recipe(master, inventory_df),
            factor,
            people,
        )
        dishes.extend(rec.get("dishes") or [])
        used.extend(rec.get("used_ingredients") or [])
        names.append(str(master.get("name") or "").strip())
        try:
            kcal += int(rec.get("total_calories") or 0)
        except (TypeError, ValueError):
            pass
    reason = str(raw.get("reason") or "登録済みの定番レシピから選びました").strip()
    advice = [str(x) for x in (raw.get("household_advice") or []) if str(x).strip()]
    recipe = {
        "recipe_name": "・".join(n for n in names if n) or "今日の献立",
        "leftover_rescue": leftover,
        "is_leftover_arrange": leftover,
        "source": "master",
        "composition": [d.get("slot") for d in dishes if d.get("slot")],
        "servings": f"{people}人分",
        "dishes": dishes,
        "used_ingredients": used,
        "household_advice": advice,
        "combination_reason": reason,
        "master_ids": [m.get("id") for m in masters],
        "category": extra.get("genre") if extra.get("genre") not in (None, "", "指定なし") else (
            masters[0].get("category") if masters else "定番"
        ),
        "time": (masters[0].get("time") if masters else "") or "",
        "total_calories": kcal,
        "catchcopy": reason,
    }
    return normalize_meal_recipe(recipe)


def master_included_nutrients(master):
    return _visible_nutrient_labels((master or {}).get("included_nutrients") or [])


def master_missing_nutrients(master):
    return _visible_nutrient_labels((master or {}).get("missing_nutrients") or [])


def _nutrient_key(name):
    return str(name or "").strip().lower().replace(" ", "")


def _normalize_nutrient_token(name):
    """不足栄養と定番レシピの栄養ラベルを突き合わせる短いキー。"""
    text = _nutrient_key(name)
    text = (
        text.replace("ｃ", "c")
        .replace("Ｃ", "c")
        .replace("ａ", "a")
        .replace("Ａ", "a")
        .replace("ｄ", "d")
        .replace("Ｄ", "d")
        .replace("蛋白", "たんぱく")
        .replace("たん白", "たんぱく")
        .replace("プロテイン", "たんぱく")
        .replace("せんい", "繊維")
        .replace("ファイバー", "繊維")
        .replace("鉄分", "鉄")
    )
    if "たんぱく" in text:
        return "たんぱく"
    if "繊維" in text:
        return "食物繊維"
    if "カルシウム" in text:
        return "カルシウム"
    if "鉄" in text:
        return "鉄"
    if "ビタミンc" in text or text in {"vc", "vitaminc"}:
        return "ビタミンc"
    if "ビタミンa" in text or text in {"va", "vitamina"}:
        return "ビタミンa"
    if "ビタミンd" in text:
        return "ビタミンd"
    if "ビタミン" in text:
        return "ビタミン"
    if "脂質" in text or "脂肪" in text:
        return "脂質"
    if "炭水化物" in text or "糖質" in text:
        return "炭水化物"
    return text


def _nutrient_tokens_match(included_label, lack_label):
    included = _normalize_nutrient_token(included_label)
    lack = _normalize_nutrient_token(lack_label)
    if not included or not lack:
        return False
    if included == lack:
        return True
    if included in lack or lack in included:
        return True
    if lack == "ビタミン" and included.startswith("ビタミン"):
        return True
    if included == "ビタミン" and lack.startswith("ビタミン"):
        return True
    return False


def master_missing_shopping_items(master, match=None):
    """定番レシピの不足材料を買い物リスト登録用の dict にする。"""
    match = match or match_master_against_inventory(master)
    items = []
    seen = set()
    for name in match.get("missing") or []:
        name = str(name or "").strip()
        if not name or is_owned_seasoning(name) or name in seen:
            continue
        seen.add(name)
        ing = None
        for row in master.get("ingredients") or []:
            names = _master_ingredient_names(row)
            if name in names or names_match_ingredient(row.get("name"), name):
                ing = row
                break
        qty = (ing or {}).get("quantity")
        unit = str((ing or {}).get("unit") or "").strip()
        if qty in ("少々", "適量", "", None):
            qty = 1
            unit = unit or "個"
        items.append(
            {
                "name": name,
                "quantity": qty,
                "unit": unit or "個",
            }
        )
    return items


def suggest_masters_for_lacking_nutrients(lacking, limit=4):
    """不足栄養を included_nutrients に含む定番レシピを、在庫の近さ順で返す。"""
    lacks = [str(x).strip() for x in (lacking or []) if str(x).strip()]
    if not lacks:
        return []
    scored = []
    for master in iter_gallery_masters():
        if evaluate_diet_for_master(master).get("exclude"):
            continue
        included = master_included_nutrients(master)
        overlap = [n for n in included if any(_nutrient_tokens_match(n, lack) for lack in lacks)]
        if not overlap:
            continue
        match = match_master_against_inventory(master)
        ready_rank = 0 if match.get("ready") else (1 if match.get("almost") else 2)
        scored.append(
            (
                -len(overlap),
                ready_rank,
                match.get("missing_count", 99),
                -master_favorite_count(master),
                master_cooking_minutes(master),
                master,
                overlap,
                match,
            )
        )
    scored.sort(key=lambda row: row[:5])
    return [(row[5], row[6], row[7]) for row in scored[:limit]]


def render_nutrition_master_cards(lacking, key_prefix="nutrition_master"):
    """栄養診断後に出す定番レシピカード。不足食材を買い物リストへ送れる。"""
    suggestions = suggest_masters_for_lacking_nutrients(lacking)
    if not suggestions:
        st.caption("不足栄養に合う定番レシピはまだ見つかりませんでした。")
        return
    for master, overlap, match in suggestions:
        mid = str(master.get("id") or "")
        with st.container(border=True):
            st.markdown(f"**{master.get('name') or '定番レシピ'}**")
            if overlap:
                st.caption("補える栄養: " + "、".join(overlap))
            if match.get("ready"):
                st.success("冷蔵庫の在庫で作れます")
            elif match.get("caption"):
                st.warning(match.get("caption"))
            missing_items = master_missing_shopping_items(master, match)
            if missing_items:
                st.caption(
                    "不足食材: " + "、".join(item["name"] for item in missing_items)
                )
            st.caption(
                f"{master_cooking_minutes(master)}分 ／ "
                f"1人あたり {format_per_person_kcal(master.get('calories'), master_base_servings(master))} ／ "
                f"{master_genre(master)}"
            )
            col_open, col_shop = st.columns(2)
            with col_open:
                if st.button("このレシピを見る", key=f"{key_prefix}_open_{mid}"):
                    st.session_state["selected_master_id"] = mid
                    request_nav(NAV_RECIPE, RECIPE_SUB_MASTER)
                    st.rerun()
            with col_shop:
                if missing_items:
                    if st.button(
                        "このレシピの不足食材を買い物リストに追加する",
                        key=f"{key_prefix}_shop_{mid}",
                    ):
                        added = add_missing_ingredients_to_shopping(
                            missing_items,
                            added_reason="栄養診断レシピ不足",
                        )
                        names = [item["name"] for item in missing_items]
                        if added:
                            prev = list(
                                st.session_state.get("nutrition_shop_just_added") or []
                            )
                            for name in names:
                                if name not in prev:
                                    prev.append(name)
                            st.session_state["nutrition_shop_just_added"] = prev
                            st.session_state["nutrition_shop_flash"] = (
                                f"「{master.get('name')}」の不足食材を {added} 件、"
                                "買い物リストに追加しました。"
                            )
                        else:
                            st.session_state["nutrition_shop_flash"] = (
                                "すでにリストにあるか、追加できる食材がありませんでした。"
                            )
                        st.rerun()
                else:
                    st.caption("不足食材はありません")


CLASSIC_SIDE_PAIRINGS = {
    "ginger-pork": ("cabbage-shred", "miso-soup", "spinach-ohitashi", "kinpira-gobo"),
    "hamburger": ("carrot-glace", "broccoli-salt", "tomato-salad"),
    "nikujaga": ("spinach-ohitashi", "miso-soup", "cabbage-shred"),
    "oyakodon": ("miso-soup", "spinach-ohitashi", "cabbage-shred"),
    "salmon-salt": ("spinach-ohitashi", "miso-soup", "cabbage-shred"),
    "tomato-pasta": ("tomato-salad", "broccoli-salt", "carrot-glace"),
    "curry-rice": ("tomato-salad", "broccoli-salt"),
    "fried-rice": ("broccoli-salt",),
    "mapo-tofu": ("broccoli-salt",),
    "vegetable-stirfry": ("miso-soup", "cabbage-shred"),
}


def classic_side_rank(master, side):
    """定番付け合わせほど小さい値。未登録なら 99。"""
    wanted = CLASSIC_SIDE_PAIRINGS.get(str((master or {}).get("id") or ""), ())
    sid = str((side or {}).get("id") or "")
    if sid in wanted:
        return wanted.index(sid)
    return 99


def iter_recommendable_masters():
    return [m for m in MASTER_RECIPES if not is_calendar_only_master(m)]


def _master_is_staple_or_main(master):
    slot = _kitchen_assist.master_meal_slot(master)
    return slot in ("主食", "主菜")


def suggest_recipes_for_master(master, limit=6):
    """不足栄養を補う登録済みレシピをローカル検索する。AIは使わない。"""
    missing = {_nutrient_key(n) for n in master_missing_nutrients(master)}
    source_is_main = _master_is_staple_or_main(master)
    scored = []
    for other in iter_recommendable_masters():
        if other.get("id") == master.get("id"):
            continue
        if source_is_main and _master_is_staple_or_main(other):
            continue
        verdict = evaluate_diet_for_master(other)
        if verdict.get("exclude"):
            continue
        included = master_included_nutrients(other)
        overlap = [n for n in included if _nutrient_key(n) in missing]
        score = len(overlap)
        match = match_master_against_inventory(other)
        ready_rank = 0 if match.get("ready") else 1
        miss_n = match.get("missing_count", 99)
        classic = classic_side_rank(master, other)
        scored.append(
            (
                -score,
                ready_rank,
                miss_n,
                classic,
                -master_favorite_count(other),
                master_cooking_minutes(other),
                other,
                overlap,
                match,
            )
        )
    scored.sort(key=lambda row: row[:6])
    if missing:
        matched = [row for row in scored if row[7]]
        classic_hits = [row for row in scored if row[3] < 99]
        picked = []
        seen = set()
        for row in matched + classic_hits + scored:
            sid = (row[6] or {}).get("id")
            if sid in seen:
                continue
            seen.add(sid)
            picked.append(row)
        scored = picked
    return [(row[6], row[7], row[8]) for row in scored[:limit]]


def suggest_side_dishes_for_master(master, limit=4):
    """互換用。主食・主菜には副菜・汁物・付け合わせだけを出す。"""
    return suggest_recipes_for_master(master, limit=limit)


def render_nutrient_chips(labels, kind):
    if not labels:
        st.caption("登録がまだありません")
        return
    chips = "".join(
        f'<span class="nutrient-chip {kind}">{_html_esc(name)}</span>' for name in labels
    )
    st.markdown(f'<div class="nutrient-chips">{chips}</div>', unsafe_allow_html=True)


def render_master_nutrition_and_sides(master):
    """充足／不足の可視化と、登録済みレシピからのローカル提案。"""
    included = master_included_nutrients(master)
    missing = master_missing_nutrients(master)
    st.markdown("##### 🥗 栄養バランス")
    st.caption("このレシピに登録されている栄養素です。不足分は登録済みレシピから探します。")
    ok_n, miss_n = len(included), len(missing)
    total = max(ok_n + miss_n, 1)
    ok_w = max(8, round(100 * ok_n / total)) if ok_n else 0
    miss_w = 100 - ok_w if miss_n else (0 if ok_n else 100)
    bar = '<div class="nutrient-bar">'
    if ok_n:
        bar += f'<span class="ok" style="width:{ok_w}%">充足 {ok_n}</span>'
    if miss_n:
        bar += f'<span class="lack" style="width:{miss_w}%">不足 {miss_n}</span>'
    bar += "</div>"
    st.markdown(bar, unsafe_allow_html=True)
    col_ok, col_miss = st.columns(2)
    with col_ok:
        st.success("充足している栄養素")
        render_nutrient_chips(included, "ok")
    with col_miss:
        st.warning("不足している栄養素")
        render_nutrient_chips(missing, "lack")

    st.markdown("##### 🥗 さくっと足せるおすすめ食材")
    st.caption("レシピを開き直さなくても足せます。下処理はこの手順だけです。")
    boost_foods = _ux_friction.boost_foods_for(missing)
    if boost_foods:
        cols = st.columns(min(2, len(boost_foods)))
        for index, food in enumerate(boost_foods):
            with cols[index % len(cols)]:
                fills = "、".join(food.get("fills_nutrients") or [])
                with st.expander(f"{food.get('name')}（{fills}）", expanded=False):
                    st.write(food.get("prep_text") or "")
    else:
        st.caption("いま足せる食材の提案はありません。")

    st.markdown("##### 🥗 不足栄養を補うおすすめレシピ")
    st.caption(
        "不足しやすい栄養は、副菜・汁物・付け合わせから補います。"
        "主食・主菜には主食・主菜を提案しません。"
    )
    suggestions = suggest_recipes_for_master(master)
    if not suggestions:
        st.caption("いま補える登録済みレシピはありません。")
        return
    for other, overlap, match in suggestions:
        with st.container(border=True):
            role = _kitchen_assist.master_meal_slot(other)
            st.markdown(f"**{other.get('name')}**")
            st.caption(role)
            if match.get("ready"):
                st.success("冷蔵庫の在庫で作れます")
            elif match.get("almost"):
                st.warning(match.get("caption") or "あと少しで作れます")
            if classic_side_rank(master, other) < 99:
                st.caption(f"「{master.get('name')}」の定番付け合わせです。")
            elif overlap:
                st.caption("補える栄養: " + "、".join(overlap))
            else:
                st.caption("組み合わせやすい登録済みレシピです。")
            st.caption(
                f"{master_cooking_minutes(other)}分 ／ "
                f"1人あたり {format_per_person_kcal(other.get('calories'), master_base_servings(other))} ／ "
                f"{master_genre(other)}"
            )
            if st.button(
                "このレシピを見る",
                key=f"reco_open_{master.get('id')}_{other.get('id')}",
            ):
                st.session_state["selected_master_id"] = other.get("id")
                stay_on_recipe_screen(RECIPE_SUB_MASTER)
                st.rerun()


def save_personal_cook_evaluation(
    *,
    recipe_name,
    master_id="",
    portion="",
    taste="",
    rating=3,
    comment="",
    used_suggestion=False,
    difficulty="",
    servings=None,
    evaluation_id=None,
    cooking_log_id=None,
    memo="",
):
    """自分用の調理後評価を履歴・味覚・難易度データへ残す。"""
    entry = {
        "recipe_name": recipe_name or "料理",
        "master_id": str(master_id or "").strip(),
        "portion": portion,
        "taste_intensity": taste,
        "rating": int(rating or 3),
        "comment": str(comment or "").strip(),
        "difficulty": str(difficulty or "").strip(),
        "used_suggestion": bool(used_suggestion),
        "memo": str(memo or "").strip(),
    }
    if servings not in (None, ""):
        entry["servings"] = servings
    note = str(memo or "").strip() or str(comment or "").strip()
    entry["comment"] = note
    entry["memo"] = note
    history = list(st.session_state.get("recipe_feedback") or [])
    history.append(entry)
    st.session_state["recipe_feedback"] = history[-20:]
    st.session_state["taste_profile"] = _kitchen_assist.apply_taste_feedback(
        st.session_state.get("taste_profile"),
        taste,
        rating,
        comment=entry["comment"],
        used_suggestion=bool(used_suggestion),
    )
    pending = None
    try:
        if evaluation_id not in (None, ""):
            complete_cook_evaluation(
                evaluation_id,
                portion=portion,
                taste_intensity=taste,
                rating=rating,
                comment=entry["comment"],
                difficulty=entry["difficulty"],
            )
        else:
            pending = find_pending_cook_evaluation(
                master_id=entry["master_id"],
                recipe_name=entry["recipe_name"],
                cooking_log_id=cooking_log_id,
            )
            if pending:
                complete_cook_evaluation(
                    pending["id"],
                    portion=portion,
                    taste_intensity=taste,
                    rating=rating,
                    comment=entry["comment"],
                    difficulty=entry["difficulty"],
                )
                if cooking_log_id in (None, ""):
                    cooking_log_id = pending.get("cooking_log_id")
    except Exception:
        pass
    try:
        update_latest_cook_feedback(
            master_id=entry["master_id"],
            recipe_name=entry["recipe_name"],
            difficulty=entry["difficulty"],
            extra=entry,
            cooking_log_id=cooking_log_id,
        )
    except Exception:
        pass
    if entry["memo"] and cooking_log_id not in (None, ""):
        try:
            update_cooking_log_memo(cooking_log_id, entry["memo"])
        except Exception:
            pass
    persist_user_profile()
    try:
        st.session_state["_difficulty_counts"] = difficulty_counts_by_recipe() or {}
    except Exception:
        pass
    return entry


def _latest_feedback_defaults(master_id="", recipe_name="", cooking_log_id=None):
    latest = None
    try:
        latest = get_latest_cook_log_for_recipe(
            master_id=master_id,
            recipe_name=recipe_name,
            exclude_cooking_log_id=cooking_log_id,
        )
    except Exception:
        latest = None
    if not latest:
        for entry in reversed(list(st.session_state.get("recipe_feedback") or [])):
            if not isinstance(entry, dict):
                continue
            same_id = master_id and str(entry.get("master_id") or "") == str(master_id)
            same_name = recipe_name and str(entry.get("recipe_name") or "") == str(recipe_name)
            if same_id or (not master_id and same_name):
                latest = entry
                break
    return latest if isinstance(latest, dict) else None


def render_cook_feedback_form(
    key_prefix,
    recipe_name,
    master_id="",
    servings=None,
    evaluation_id=None,
    cooking_log_id=None,
):
    """量・味・総合・難易度。スタンプとは別の自分用評価。"""
    latest = _latest_feedback_defaults(master_id, recipe_name, cooking_log_id)
    portion_key = f"{key_prefix}_portion"
    taste_key = f"{key_prefix}_taste"
    rating_key = f"{key_prefix}_rating"
    difficulty_key = f"{key_prefix}_difficulty"
    memo_key = f"{key_prefix}_memo"
    if portion_key not in st.session_state:
        st.session_state[portion_key] = _ux_friction.map_portion_option(
            (latest or {}).get("portion"), COOK_PORTION_OPTIONS
        )
    if taste_key not in st.session_state:
        st.session_state[taste_key] = _ux_friction.map_taste_option(
            (latest or {}).get("taste_intensity"), COOK_TASTE_OPTIONS
        )
    if rating_key not in st.session_state:
        try:
            st.session_state[rating_key] = int((latest or {}).get("rating") or 3)
        except (TypeError, ValueError):
            st.session_state[rating_key] = 3
        if st.session_state[rating_key] not in (1, 2, 3, 4, 5):
            st.session_state[rating_key] = 3
    difficulty_opts = ["指定なし", *DIFFICULTY_CHOICES]
    if difficulty_key not in st.session_state:
        diff = str((latest or {}).get("difficulty") or "").strip()
        st.session_state[difficulty_key] = diff if diff in DIFFICULTY_CHOICES else "指定なし"
    if memo_key not in st.session_state:
        st.session_state[memo_key] = str(
            (latest or {}).get("memo") or (latest or {}).get("comment") or ""
        )
    with st.form(f"{key_prefix}_form"):
        if latest:
            st.caption("前回の星とメモを入れてあります。そのままでよければ保存をタップ。")
        else:
            st.caption("作った直後の感想を残すと、次回の提案とちょいムズ判定の参考になります。")
        portion = st.radio(
            "量の評価",
            COOK_PORTION_OPTIONS,
            horizontal=True,
            key=portion_key,
        )
        taste = st.radio(
            "味の評価",
            COOK_TASTE_OPTIONS,
            horizontal=True,
            key=taste_key,
        )
        rating = st.select_slider(
            "総合評価",
            options=[1, 2, 3, 4, 5],
            format_func=lambda n: "⭐" * int(n),
            key=rating_key,
        )
        difficulty = st.radio(
            "難易度",
            difficulty_opts,
            horizontal=True,
            key=difficulty_key,
        )
        memo = st.text_area(
            "メモ（任意）",
            height=70,
            placeholder="例: 次はしょうゆを少し減らす／子供がよく食べた",
            help="感想も次回用のメモも、この欄にまとめて残せます。履歴からも編集できます。",
            key=memo_key,
        )
        used_suggestion = st.checkbox(
            "提案された分量で作った",
            value=_kitchen_assist.taste_profile_active(
                st.session_state.get("taste_profile")
            ),
        )
        saved = st.form_submit_button("評価を保存", type="primary")
    if not saved:
        return None
    if difficulty == "指定なし":
        difficulty = ""
    return save_personal_cook_evaluation(
        recipe_name=recipe_name,
        master_id=master_id,
        portion=portion,
        taste=taste,
        rating=rating,
        comment=memo,
        used_suggestion=used_suggestion,
        difficulty=difficulty,
        servings=servings,
        evaluation_id=evaluation_id,
        cooking_log_id=cooking_log_id,
        memo=memo,
    )


def _cook_log_id_from_item(item):
    item = item or {}
    for key in ("id", "cooking_log_id"):
        raw = item.get(key)
        if raw in (None, ""):
            continue
        try:
            return int(raw)
        except (TypeError, ValueError):
            continue
    return None


def _latest_cook_log_id(master_id="", recipe_name=""):
    try:
        pending = find_pending_cook_evaluation(
            master_id=master_id,
            recipe_name=recipe_name,
        )
        if pending and pending.get("cooking_log_id") not in (None, ""):
            return pending.get("cooking_log_id")
    except Exception:
        pass
    try:
        logs = list_recipe_cook_logs(master_id=master_id, recipe_name=recipe_name, limit=1)
        if logs:
            return logs[0].get("cooking_log_id") or logs[0].get("id")
    except Exception:
        pass
    return None


def render_cook_memo_editor(item, key_prefix):
    """作った料理のメモを、後から見返して編集する。"""
    log_id = _cook_log_id_from_item(item)
    if not log_id:
        return False
    current = str(item.get("memo") or "").strip()
    with st.form(f"{key_prefix}_memo_{log_id}"):
        text = st.text_area(
            "この料理のメモ",
            value=current,
            height=80,
            placeholder="例: 次はしょうゆを少し減らす／子供がよく食べた",
        )
        saved = st.form_submit_button("メモを保存")
    if not saved:
        return False
    ok = False
    try:
        ok = bool(update_cooking_log_memo(log_id, text))
    except Exception:
        ok = False
    if ok:
        st.toast("メモを保存しました", icon="📝")
        st.rerun()
    else:
        st.warning("メモを保存できませんでした。")
    return ok


def render_recipe_cook_memos(master_id="", recipe_name=""):
    """定番レシピ詳細で、前回までのメモを見たり残したりする。"""
    lister = globals().get("list_recipe_cook_logs") or list_recipe_cook_logs
    try:
        logs = lister(master_id=master_id, recipe_name=recipe_name, limit=6) or []
    except Exception:
        logs = []
    st.markdown("##### 📝 この料理のメモ")
    if not logs:
        st.caption("「この料理を作った！」のあと、次回のためのメモを残せます。")
        return
    latest = logs[0]
    when = str(latest.get("cooked_at") or "").strip()
    if when:
        st.caption(f"いちばん最近作った記録（{when}）")
    render_cook_memo_editor(latest, f"recipe_memo_{master_id or recipe_name}")
    older = [x for x in logs[1:] if str(x.get("memo") or "").strip()]
    if not older:
        return
    with st.expander("以前のメモ"):
        for item in older:
            when_old = str(item.get("cooked_at") or "").strip() or "日時不明"
            st.write(f"- {when_old}  {item.get('memo')}")


def _skip_matching_cook_evaluation(master_id="", recipe_name="", cooking_log_id=None):
    try:
        pending = find_pending_cook_evaluation(
            master_id=master_id,
            recipe_name=recipe_name,
            cooking_log_id=cooking_log_id,
        )
        if pending:
            skip_cook_evaluation(pending["id"])
    except Exception:
        pass


def render_master_cook_feedback_form(master):
    """調理完了後の量・味・総合・難易度。"""
    mid = master.get("id")
    if st.session_state.get("pending_master_feedback") != mid:
        return
    st.divider()
    st.success("調理完了！よかったら下の評価を残してください。")
    pending_log_id = _latest_cook_log_id(mid, master.get("name") or "")
    with st.expander("📝 調理後の評価", expanded=True):
        saved = render_cook_feedback_form(
            f"master_cook_fb_{mid}",
            master.get("name") or "定番レシピ",
            master_id=mid,
            servings=st.session_state.get("master_people_shared")
            or remembered_servings(),
            cooking_log_id=pending_log_id,
        )
        if saved:
            st.session_state.pop("pending_master_feedback", None)
            st.success("評価を保存しました。")
            stay_on_recipe_screen(RECIPE_SUB_MASTER)
            st.rerun()
        if st.button("今は評価しない", key=f"master_fb_skip_{mid}"):
            st.session_state.pop("pending_master_feedback", None)
            _skip_matching_cook_evaluation(master_id=mid, recipe_name=master.get("name") or "")
            stay_on_recipe_screen(RECIPE_SUB_MASTER)
            st.rerun()


def render_master_recipe_card(master, match, shop_buttons=False, sort_mode=""):
    with st.container(border=True):
        show_recipe_picture(master_illustration_path(master), caption="")
        st.markdown(f"**{master['name']}**")
        render_recipe_stat_badges(master, match, sort_mode=sort_mode)
        st.caption(
            f"1人あたり {format_per_person_kcal(master.get('calories'), master_base_servings(master))}"
            f" ／ {master.get('servings') or ''}"
        )
        if match.get("choimuzu"):
            st.caption(
                "**(ちょいムズ)** 調理後の難易度評価や工程から、いつもより一手間と判定しています。"
            )
        if match.get("ready"):
            st.success(match.get("caption") or "✅ 今すぐ作れます！")
        else:
            st.warning(match.get("caption") or _missing_caption(match.get("missing") or []))
            if shop_buttons or match.get("almost"):
                render_missing_shop_buttons(master["id"], match.get("missing") or [])
        fav_col, open_col = st.columns(2)
        with fav_col:
            render_master_favorite_button(master, "master_heart_card")
        open_kwargs = {
            "key": f"master_open_{master['id']}",
            "use_container_width": True,
        }
        if match.get("ready"):
            open_kwargs["type"] = "primary"
        if open_col.button("詳細を見る", **open_kwargs):
            st.session_state["selected_master_id"] = master["id"]
            stay_on_recipe_screen(RECIPE_SUB_MASTER)
            st.rerun()


def _render_recipe_card_grid(pairs, shop_buttons=False, sort_mode=""):
    if not pairs:
        return
    cols = st.columns(2)
    for index, (master, match) in enumerate(pairs):
        with cols[index % 2]:
            render_master_recipe_card(
                master,
                match,
                shop_buttons=shop_buttons,
                sort_mode=sort_mode,
            )


def render_inventory_match_preview(inventory_df):
    """在庫登録直後でも、AI待ちなしで A/B の件数が見えるようにする。"""
    sync_inventory_session(inventory_df)
    ready, almost, _more = classify_master_recipes(inventory_df)
    stock = st.session_state.get("inventory_stock") or []
    if not stock:
        st.info("食材を登録すると、定番レシピのうち「今すぐ作れる」「あと1〜2品」がすぐに表示されます。")
        return
    st.markdown("##### 🍳 いまの在庫で作れる定番")
    if ready:
        st.success("今すぐ作れる: " + "、".join(m["name"] for m, _ in ready))
    else:
        st.caption("今すぐ作れるレシピはまだありません。")
    if almost:
        bits = [f"{m['name']}（{match['caption']}）" for m, match in almost]
        st.warning("あと少し: " + " ／ ".join(bits))
    st.button(
        "レシピ一覧を開く",
        key="inv_open_recipes",
        on_click=go_to_recipe_gallery,
    )


def render_master_recipe_gallery(inventory_df):
    """在庫照合つきの定番レシピを、AI待ちなしでカード表示する。"""
    sync_inventory_session(inventory_df)
    ensure_master_favorite_ids()
    show_master_favorite_flash()
    selected_id = st.session_state.get("selected_master_id")
    if selected_id:
        selected = find_master_by_id(selected_id)
        if selected and evaluate_diet_for_master(selected).get("exclude"):
            st.session_state.pop("selected_master_id", None)
            st.warning("世帯の絶対NG食材を含むため、このレシピは非表示にしました。")
            selected = None
        if selected:
            if st.button("← 一覧に戻る", key="master_back"):
                st.session_state.pop("selected_master_id", None)
                stay_on_recipe_screen(RECIPE_SUB_MASTER)
                st.rerun()
            render_master_recipe_detail(selected, inventory_df)
            return

    render_monthly_featured_banner(key_suffix="gallery")
    st.header("📖 在庫で探せる定番レシピ")
    st.caption(
        "AIを待たずに、登録済みの在庫と定番レシピを照合しています。"
        "納豆ご飯やトーストとヨーグルトなどの軽い朝食は、献立カレンダーでのみ提案します。"
    )
    query = st.text_input(
        "レシピ名・材料で検索",
        key="master_gallery_q",
        placeholder="例: しょうがやき、マーボー、とまと",
        help="ひらがな・カタカナ・漢字の表記ゆれでも探せます。",
    )
    slot = render_meal_slot_filter()
    stock = st.session_state.get("inventory_stock") or []
    if stock:
        names = [row["name"] for row in stock if row.get("name")]
        shown = "、".join(names[:12])
        tail = " など" if len(names) > 12 else ""
        st.caption(f"照合中の在庫: {shown}{tail}" if shown else "照合中の在庫: （名前なし）")
    else:
        st.info("在庫を登録すると、「今すぐ作れる」「あと1〜2品」がすぐに表示されます。")

    sort_mode, genres, prioritize_expiry = render_master_gallery_filters()
    search_q = str(query or "").strip()
    if search_q:
        source_pairs = collect_master_recipe_pairs(inventory_df, slot="すべて")
        source_pairs = [
            (master, match)
            for master, match in source_pairs
            if _ux_friction.master_matches_query(master, search_q)
        ]
    else:
        source_pairs = collect_master_recipe_pairs(inventory_df, slot=slot)
    pairs = filter_and_sort_master_pairs(
        source_pairs,
        sort_mode,
        genres,
        prioritize_expiry,
    )
    pairs, diet_hidden = apply_diet_filter_to_pairs(pairs)
    skill = st.session_state.get("cooking_skill") or "普通"
    refresh_recipe_social_caches()
    pairs = _kitchen_assist.mix_beginner_pairs(
        pairs,
        skill,
        difficulty_map=st.session_state.get("_difficulty_counts") or {},
        personal_map=personal_difficulty_map(),
    )
    if diet_hidden:
        st.caption(
            f"世帯の絶対NG設定により {diet_hidden} 件を非表示にしています。"
        )
    if not pairs:
        if search_q:
            st.info("検索に合うレシピがありません。表記を変えるか、カテゴリを「すべて」にしてみてください。")
        else:
            st.info("このカテゴリに合うレシピがありません。カテゴリやジャンル、食事の配慮設定を変えてみてください。")
        return

    if prioritize_expiry:
        n_exp = sum(1 for _, match in pairs if match.get("uses_expiring"))
        if n_exp:
            st.info(f"⚠️ 賞味期限が近い食材を使うレシピ {n_exp}件を上位に表示しています。")
        else:
            st.caption("賞味期限が近い在庫と重なるレシピは、いまはありません。")

    grouped = sort_mode == MASTER_SORT_READY and not prioritize_expiry
    if grouped:
        ready = [item for item in pairs if item[1].get("bucket") == "ready"]
        almost = [item for item in pairs if item[1].get("bucket") == "almost"]
        more = [item for item in pairs if item[1].get("bucket") == "more"]
        st.subheader("✅ 今すぐ作れるレシピ")
        if ready:
            _render_recipe_card_grid(ready, shop_buttons=False, sort_mode=sort_mode)
        else:
            st.caption("不足食材ゼロのレシピはまだありません。在庫を足すとここに出ます。")
        st.subheader("🛒 あと1〜2品あれば作れるレシピ")
        if almost:
            _render_recipe_card_grid(almost, shop_buttons=True, sort_mode=sort_mode)
        else:
            st.caption("あと少しで作れるレシピは今はありません。")
        if more:
            with st.expander(f"材料がもう少し必要なレシピ（{len(more)}件）", expanded=not stock):
                _render_recipe_card_grid(more, shop_buttons=False, sort_mode=sort_mode)
        return

    st.caption(f"{len(pairs)}件を表示")
    _render_recipe_card_grid(pairs, shop_buttons=True, sort_mode=sort_mode)


def render_master_recipe_detail(master, inventory_df):
    people_key = "master_people_shared"
    if people_key not in st.session_state:
        st.session_state[people_key] = remembered_servings()
    match = match_master_against_inventory(master, inventory_df)
    match = dict(match)
    mid_key = str(master.get("id") or "")
    if not st.session_state.get("_difficulty_counts"):
        refresh_recipe_social_caches()
    resolve = getattr(_kitchen_assist, "resolve_choimuzu", None)
    if callable(resolve):
        match["choimuzu"] = resolve(
            master,
            skill=st.session_state.get("cooking_skill") or "普通",
            stats=(st.session_state.get("_difficulty_counts") or {}).get(mid_key) or {},
            personal_difficulty=personal_difficulty_map().get(mid_key) or "",
        )
    elif (st.session_state.get("cooking_skill") or "普通") == "苦手":
        match["choimuzu"] = _kitchen_assist.is_choimuzu_master(master)
    head_l, head_r = st.columns([4, 1.4])
    with head_l:
        st.subheader(f"🍳 {master['name']}")
    with head_r:
        render_master_favorite_button(master, "master_heart_detail")
    if is_calendar_only_master(master):
        st.caption("献立カレンダー専用の朝食・軽食です。レシピ一覧には表示しません。")
    with st.container(border=True):
        show_recipe_picture(master_illustration_path(master), caption="")
    render_recipe_stat_badges(master, match)
    if match.get("choimuzu"):
        st.caption(
            "**(ちょいムズ)** 調理後の難易度評価や工程から、いつもより一手間と判定しています。"
        )
    render_public_recipe_stamps(master)
    for line in household_recipe_advice_lines(master):
        st.info(line)
    people = st.select_slider(
        "人数",
        options=MASTER_SERVING_CHOICES,
        key=people_key,
        format_func=lambda n: f"{n}人分",
        help="前回選んだ人数を覚えています。人数を変えると材料の数値が自動でかけ算されます。",
    )
    remember_servings(people, sync_recipe_select=True)
    base = master_base_servings(master)
    factor = float(people) / float(base or MASTER_DEFAULT_SERVINGS)
    recipe = scale_master_recipe_payload(
        master_to_recipe(master, inventory_df),
        factor,
        people,
    )
    m1, m2, m3 = st.columns(3)
    m1.info(f"⏱️ {master_cooking_minutes(master)}分")
    m2.success(f"🍽️ {master_genre(master)}")
    total_kcal = recipe.get("total_calories") or 0
    m3.metric("1人あたり", format_per_person_kcal(total_kcal, people))
    st.caption(
        f"材料の分量は {people}人分です（基準 {base}人分 × {format_qty(factor)}）。"
        f" 合計 {int(round(float(total_kcal or 0)))} kcal。"
    )
    if match["ready"]:
        st.success("✅ 今すぐ作れます！在庫の材料で足りています。")
    else:
        st.warning(match.get("caption") or ("不足: " + "、".join(match.get("missing") or [])))
        render_missing_shop_buttons(
            master["id"], match.get("missing") or [], key_prefix="detail_shop"
        )
    slot_label = "副菜" if master_role(master) == "side" else "主菜"
    render_dish_card(recipe["dishes"][0], slot_label, servings=people)
    render_current_shortage_panel(recipe, f"master_shop_{master['id']}")
    master_id = master.get("id") or "unknown"
    render_save_prepared_meal_controls(
        recipe,
        key_prefix=f"master_prep_{master_id}",
        master_id=master_id,
        default_servings=4,
    )
    render_cooking_timer_question_panel(
        recipe,
        state_prefix=f"master_{master_id}_",
        q_input_key=f"cook_master_q_text_{master_id}",
        q_btn_key=f"cook_master_q_btn_{master_id}",
    )
    render_master_nutrition_and_sides(master)
    if st.session_state.get("pending_master_feedback") != master.get("id"):
        render_recipe_cook_memos(
            master_id=master.get("id") or "",
            recipe_name=master.get("name") or "",
        )
    share_key = f"master_{master.get('id')}"
    render_meal_share_picker(share_key)
    if st.button(
        "🍽️ この料理を作った！（在庫を更新）",
        type="primary",
        key=f"master_cook_{master['id']}",
    ):
        recipe["mbti_type"] = current_food_mbti_code()
        depleted = _cook_complete_with_group(
            recipe,
            share_key=share_key,
            mbti_type=recipe["mbti_type"],
        )
        st.session_state["pending_master_feedback"] = master["id"]
        st.balloons()
        if depleted:
            names = "、".join(x["name"] for x in depleted)
            st.success(
                f"調理完了！在庫を減算更新しました。在庫切れ（{names}）を買い物リストに追加しました。"
            )
        else:
            st.success("調理完了！在庫を減算更新しました！")
        if not st.session_state.get(FEATURED_PAGE_KEY):
            stay_on_recipe_screen(RECIPE_SUB_MASTER)
        st.rerun()
    render_master_cook_feedback_form(master)


def _coerce_calendar_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return datetime.strptime(value[:10], "%Y-%m-%d").date()
        except Exception:
            return None
    return None


def ensure_calendar_date_state():
    """開始日・終了日の初期値。旧い期間タプルがあれば引き継ぐ。"""
    if "cal_start_date" in st.session_state and "cal_end_date" in st.session_state:
        return
    today = date.today()
    start, end = today, today + timedelta(days=2)
    raw = st.session_state.get("cal_date_range")
    if isinstance(raw, (list, tuple)) and len(raw) >= 2:
        start = _coerce_calendar_date(raw[0]) or start
        end = _coerce_calendar_date(raw[1]) or end
    elif isinstance(raw, (date, datetime, str)):
        one = _coerce_calendar_date(raw)
        if one:
            start = end = one
    if "cal_start_date" not in st.session_state:
        st.session_state["cal_start_date"] = start
    if "cal_end_date" not in st.session_state:
        st.session_state["cal_end_date"] = end


def read_calendar_date_selection():
    """ユーザーが選んだ開始日と終了日（日数の上限はかけない）"""
    ensure_calendar_date_state()
    today = date.today()
    start = _coerce_calendar_date(st.session_state.get("cal_start_date")) or today
    end = _coerce_calendar_date(st.session_state.get("cal_end_date")) or start
    if start > end:
        start, end = end, start
    return start, end


def resolve_calendar_date_range():
    """献立に使う開始日〜終了日（最大5日）"""
    start, end = read_calendar_date_selection()
    if (end - start).days > 4:
        end = start + timedelta(days=4)
    return start, end


def iter_calendar_dates(start, end):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def get_calendar_schedule(start=None, end=None):
    """選択日付ごとの必要な食事枠（チェックONのものだけ）"""
    if start is None or end is None:
        start, end = resolve_calendar_date_range()
    schedule = []
    for i, d in enumerate(iter_calendar_dates(start, end)):
        iso = d.strftime("%Y-%m-%d")
        meals = []
        slot_prefs = {}
        for key, _label in MEAL_CALENDAR_SLOTS:
            if st.session_state.get(f"cal_slot_{iso}_{key}", True):
                meals.append(key)
                slot_prefs[key] = _calendar_slot_pref_text(iso, key)
        schedule.append(
            {
                "date": iso,
                "weekday": WEEKDAY_JA[d.weekday()],
                "day_index": i,
                "meals": meals,
                "request": str(st.session_state.get(f"cal_day_req_{iso}") or "").strip(),
                "slot_prefs": slot_prefs,
            }
        )
    return schedule


CALENDAR_SLOT_PREFER = {
    "breakfast": (
        "quick-natto-rice",
        "quick-natto-egg",
        "quick-toast-yogurt",
        "quick-tamago-kake",
        "quick-egg-toast",
        "quick-fried-egg-rice",
        "quick-yogurt",
        "quick-toast",
        "quick-scrambled-egg",
        "quick-milk-toast",
    ),
    "lunch": (
        "fried-rice",
        "oyakodon",
        "mapo-tofu",
        "ginger-pork",
        "vegetable-stirfry",
        "tomato-pasta",
        "hamburger",
    ),
    "dinner": (
        "curry-rice",
        "nikujaga",
        "hamburger",
        "ginger-pork",
        "mapo-tofu",
        "salmon-salt",
        "oyakodon",
    ),
}


def _calendar_request_text(*parts):
    return " ".join(str(p or "").strip() for p in parts if str(p or "").strip())


def _calendar_keyword_penalty(master, request_text):
    req = str(request_text or "")
    if not req:
        return 0
    mid = master.get("id")
    genre = master_genre(master)
    penalty = 0
    if "和食" in req:
        penalty += 0 if genre == "和食" else 3
    if "洋食" in req:
        penalty += 0 if genre == "洋食" else 3
    if "中華" in req:
        penalty += 0 if genre == "中華" else 3
    if "エスニック" in req:
        penalty += 0 if genre == "エスニック" else 3
    if "パスタ" in req or "スパゲッティ" in req:
        penalty += -6 if mid == "tomato-pasta" else 2
    if "カレー" in req:
        penalty += -6 if mid == "curry-rice" else 1
    if "魚" in req or "鮭" in req:
        penalty += -6 if mid == "salmon-salt" else 1
    if "肉じゃが" in req:
        penalty += -8 if mid == "nikujaga" else 0
    if "チャーハン" in req:
        penalty += -8 if mid == "fried-rice" else 0
    if "時短" in req or "簡単" in req:
        penalty += 0 if master_cooking_minutes(master) <= 20 else 2
    if "ハンバーグ" in req:
        penalty += -8 if mid == "hamburger" else 0
    if "生姜" in req or "しょうが焼" in req:
        penalty += -8 if mid == "ginger-pork" else 0
    if "親子" in req:
        penalty += -8 if mid == "oyakodon" else 0
    if "麻婆" in req or "マーボー" in req:
        penalty += -8 if mid == "mapo-tofu" else 0
    if "炒め" in req:
        penalty += -4 if mid == "vegetable-stirfry" else 0
    if "納豆" in req:
        penalty += -4 if str(mid or "").startswith("quick-natto") else 0
    blob = " ".join(
        [
            str(master.get("name") or ""),
            str(master.get("category") or ""),
            str(mid or ""),
        ]
    )
    hearty = ("カレー", "ハンバーグ", "肉じゃが", "麻婆", "親子", "豚", "揚げ")
    light = ("鮭", "サラダ", "おひたし", "野菜", "きのこ")
    if "ガッツリ" in req:
        penalty += -4 if any(token in blob for token in hearty) else 1
    if "さっぱり" in req:
        penalty += -4 if any(token in blob for token in light) else 1
    if "ヘルシー" in req:
        penalty += -4 if any(token in blob for token in light) else 0
        penalty += 2 if any(token in blob for token in ("カレー", "ハンバーグ", "揚げ")) else 0
    if "こってり" in req:
        penalty += -4 if any(token in blob for token in hearty) else 1
    return penalty


def _calendar_allergy_tokens():
    raw = str(st.session_state.get("allergies") or "")
    return [p for p in re.split(r"[,、/／\s]+", raw) if p]


def _master_hits_allergy(master, tokens):
    if not tokens:
        return False
    names = [str(master.get("name") or "")]
    for ing in master.get("ingredients") or []:
        names.extend(_master_ingredient_names(ing))
    for tok in tokens:
        for name in names:
            if names_match_ingredient(tok, name):
                return True
    return False


def _calendar_style_penalty(master):
    styles = st.session_state.get("meal_styles") or []
    if not styles:
        return 0
    mid = master.get("id")
    cal = int(master.get("calories") or 0)
    penalty = 0
    if "低カロリー" in styles:
        penalty += 0 if cal <= 450 else (1 if cal <= 550 else 3)
    if "低糖質" in styles:
        penalty += 3 if mid in ("curry-rice", "tomato-pasta", "fried-rice", "oyakodon") else 0
        penalty += -2 if mid in ("salmon-salt", "vegetable-stirfry", "ginger-pork") else 0
    if "高タンパク" in styles:
        penalty += -2 if mid in (
            "ginger-pork",
            "oyakodon",
            "hamburger",
            "salmon-salt",
            "mapo-tofu",
        ) else 1
    if "低脂質" in styles:
        penalty += 2 if mid in ("hamburger", "fried-rice", "ginger-pork") else 0
        penalty += -2 if mid in ("salmon-salt", "vegetable-stirfry") else 0
    if "減塩" in styles:
        penalty += 2 if mid in ("mapo-tofu", "curry-rice") else 0
        penalty += -1 if mid in ("salmon-salt", "vegetable-stirfry") else 0
    return penalty


def _master_blob_for_calendar(master):
    parts = [str(master.get("name") or ""), str(master.get("id") or "")]
    for ing in master.get("ingredients") or []:
        parts.extend(_master_ingredient_names(ing))
    return " ".join(parts)


def _master_protein_group(master):
    text = _master_blob_for_calendar(master)
    if any(k in text for k in ("豚", "ベーコン", "ハム", "ソーセージ")):
        return "pork"
    if any(k in text for k in ("牛",)):
        return "beef"
    if any(k in text for k in ("鶏", "親子")):
        return "chicken"
    if any(k in text for k in ("鮭", "サケ", "魚", "さば", "いわし")):
        return "fish"
    if any(k in text for k in ("豆腐", "納豆", "大豆")):
        return "soy"
    if any(k in text for k in ("卵", "たまご", "目玉焼き")):
        return "egg"
    if any(k in text for k in ("ヨーグルト", "牛乳", "ミルク")):
        return "dairy"
    return "other"


def _master_staple_group(master):
    text = _master_blob_for_calendar(master)
    mid = str(master.get("id") or "")
    if mid == "tomato-pasta" or any(k in text for k in ("パスタ", "麺", "うどん", "そば", "ラーメン")):
        return "noodle"
    if any(k in text for k in ("パン", "トースト")):
        return "bread"
    if mid in ("curry-rice", "fried-rice", "oyakodon", "nikujaga") or any(
        k in text for k in ("ご飯", "ごはん", "米", "カレー", "丼", "チャーハン")
    ):
        return "rice"
    if any(k in text for k in ("ヨーグルト", "牛乳", "ミルク")):
        return "dairy"
    return "other"


def _calendar_history_context():
    """直近の調理履歴から、直前のたんぱく源・主食を取る。"""
    proteins, staples = [], []
    try:
        history = get_recent_cooking_history(days=3, limit=8)
    except Exception:
        history = []
    for item in history or []:
        master = _master_by_recipe_name((item or {}).get("recipe_name"))
        blob = str((item or {}).get("recipe_name") or "")
        ings = (item or {}).get("ingredients") or []
        if isinstance(ings, (list, tuple)):
            blob += " " + " ".join(str(x) for x in ings)
        if master:
            proteins.append(_master_protein_group(master))
            staples.append(_master_staple_group(master))
        else:
            fake = {"name": blob, "id": "", "ingredients": []}
            proteins.append(_master_protein_group(fake))
            staples.append(_master_staple_group(fake))
    return (
        [p for p in proteins if p and p != "other"][:2],
        [s for s in staples if s][:2],
    )


def _calendar_variety_penalty(master, prev_proteins, prev_staples):
    pen = 0
    protein = _master_protein_group(master)
    staple = _master_staple_group(master)
    if protein in (prev_proteins or []) and protein in ("beef", "pork", "chicken"):
        pen += 8
    if staple in (prev_staples or []) and staple in ("noodle", "rice", "bread"):
        pen += 6
    return pen


def _calendar_breakfast_penalty(master, slot, request_text):
    req = str(request_text or "")
    morning = slot == "breakfast" or any(w in req for w in ("朝食", "朝ごはん", "あさ"))
    if not morning:
        return 0
    if any(w in req for w in ("ガッツリ", "しっかり", "ボリューム")):
        return 0
    mid = str(master.get("id") or "")
    heavy = {
        "hamburger",
        "curry-rice",
        "mapo-tofu",
        "nikujaga",
        "fried-rice",
        "ginger-pork",
    }
    light = {
        "salmon-salt",
        "vegetable-stirfry",
        "oyakodon",
        "tomato-salad",
        "spinach-ohitashi",
    }
    pen = 0
    if is_calendar_only_master(master):
        return -8
    if mid in heavy:
        pen += 8
    if mid in light:
        pen -= 4
    try:
        cal = int(master.get("calories") or 0)
    except (TypeError, ValueError):
        cal = 0
    if cal >= 500:
        pen += 4
    return pen


def _is_breakfast_calendar_slot(slot, request_text):
    if slot == "breakfast":
        return True
    req = str(request_text or "")
    return any(w in req for w in ("朝食", "朝ごはん", "あさごはん"))


def _wants_hearty_breakfast(request_text):
    req = str(request_text or "")
    return any(w in req for w in ("ガッツリ", "しっかり", "ボリューム"))


def _breakfast_staple_use_count(master, match):
    """卵・納豆・ヨーグルト・食パンなど、朝の常備食材をいくつ使うか。"""
    keys = (
        "卵",
        "たまご",
        "納豆",
        "ヨーグルト",
        "食パン",
        "パン",
        "牛乳",
        "ミルク",
        "米",
        "ご飯",
        "ごはん",
        "ソーセージ",
        "トマト",
    )
    n = 0
    for name in _calendar_uses_inventory(master, match):
        text = str(name or "")
        if any(k in text for k in keys):
            n += 1
    return n


def _inventory_coverage_ratio(match):
    try:
        ratio = float((match or {}).get("coverage"))
    except (TypeError, ValueError):
        ratio = None
    if ratio is not None:
        return max(0.0, min(1.0, ratio))
    needed = int((match or {}).get("needed_count") or 0)
    missing = int((match or {}).get("missing_count") or 0)
    if needed <= 0:
        return 1.0 if missing <= 0 else 0.0
    return max(0.0, min(1.0, (needed - missing) / needed))


def _coverage_band(ratio):
    """0=積極提案（70%以上）/ 1=次点 / 2=在庫不足。"""
    if ratio >= CALENDAR_COVERAGE_MIN:
        return 0
    if ratio >= 0.5:
        return 1
    return 2


def _remember_calendar_set(master):
    mid = str((master or {}).get("id") or "")
    if not mid:
        return master
    store = dict(st.session_state.get("calendar_set_recipes") or {})
    store[mid] = master
    st.session_state["calendar_set_recipes"] = store
    return master


def _merge_component_matches(parts):
    """部品ごとの照合結果を、セット全体の match にまとめる。"""
    missing = []
    uses = []
    expiring = []
    needed = 0
    covered = 0
    best_urgency = 999
    for _plan, match in parts:
        match = match or {}
        needed += int(match.get("needed_count") or 0)
        covered += int(match.get("covered_count") or 0)
        for name in match.get("missing") or []:
            if name and name not in missing:
                missing.append(name)
        for name in _calendar_uses_inventory(_plan, match):
            if name and name not in uses:
                uses.append(name)
        for row in match.get("expiring_ingredients") or []:
            expiring.append(row)
        urg = match.get("expiry_urgency")
        if urg is not None and urg < best_urgency:
            best_urgency = urg
    n_miss = len(missing)
    coverage = 1.0 if needed <= 0 else max(0.0, min(1.0, covered / needed))
    if n_miss == 0:
        bucket = "ready"
        caption = "✅ 今すぐ作れます！"
    else:
        bucket = "almost" if coverage >= CALENDAR_COVERAGE_MIN else "more"
        caption = _missing_caption(missing)
    return {
        "ready": n_miss == 0,
        "almost": n_miss > 0 and coverage >= CALENDAR_COVERAGE_MIN,
        "missing": missing,
        "missing_count": n_miss,
        "needed_count": needed,
        "covered_count": covered,
        "coverage": coverage,
        "caption": caption,
        "bucket": bucket,
        "ingredients": [],
        "expiring_ingredients": expiring,
        "uses_expiring": bool(expiring),
        "expiry_urgency": best_urgency,
        "uses_inventory": uses,
    }


def _breakfast_component_short_name(plan):
    name = str((plan or {}).get("name") or "").strip()
    mapping = {
        "quick-rice": "ご飯",
        "quick-toast": "トースト",
        "quick-fried-egg": "目玉焼き",
        "quick-scrambled-egg": "スクランブルエッグ",
        "quick-natto": "納豆",
        "quick-sausage": "ソーセージ",
        "quick-yogurt": "ヨーグルト",
        "quick-salad": "サラダ",
        "quick-milk": "牛乳",
    }
    return mapping.get((plan or {}).get("id"), name)


def _breakfast_set_display_name(parts):
    """『目玉焼きソーセージとご飯（ヨーグルト付き）』形式のセット名。"""
    staples = []
    mains = []
    sides = []
    for plan in parts:
        slot = quick_meal_set_slot(plan)
        short = _breakfast_component_short_name(plan)
        if slot == "staple":
            staples.append(short)
        elif slot == "main":
            mains.append(short)
        else:
            sides.append(short)
    main_bit = "".join(mains)
    staple_bit = "と".join(staples)
    side_bit = "と".join(sides)
    if main_bit and staple_bit and side_bit:
        return f"{main_bit}と{staple_bit}（{side_bit}付き）"
    if main_bit and staple_bit:
        return f"{main_bit}と{staple_bit}"
    if staple_bit and side_bit:
        return f"{staple_bit}（{side_bit}付き）"
    if main_bit and side_bit:
        return f"{main_bit}（{side_bit}付き）"
    return main_bit or staple_bit or side_bit or "朝食セット"


def _breakfast_side_shop_rank(plan, match):
    """在庫が足りない副菜は、野菜サラダを買い物提案として優先する。"""
    if quick_meal_set_slot(plan) != "side":
        return 0
    if _inventory_coverage_ratio(match) >= CALENDAR_COVERAGE_MIN:
        return 0
    if str(plan.get("id") or "") == "quick-salad":
        return -1
    return 0


def _score_breakfast_component(plan, match, used_ids, prev_proteins, prev_staples):
    coverage = _inventory_coverage_ratio(match)
    band = _coverage_band(coverage)
    recent = 0
    if plan.get("id") in (used_ids or []):
        last = len(used_ids) - 1 - list(reversed(used_ids)).index(plan["id"])
        gap = len(used_ids) - last
        recent = max(0, 6 - gap)
    variety = _calendar_variety_penalty(plan, prev_proteins, prev_staples)
    uses = -len(_calendar_uses_inventory(plan, match))
    return (
        band,
        -coverage,
        recent,
        variety,
        uses,
        _breakfast_side_shop_rank(plan, match),
        master_cooking_minutes(plan),
        match.get("missing_count", 99),
    )


def _pick_breakfast_component(
    slot,
    used_ids,
    used_today,
    exclude_ids,
    prev_proteins,
    prev_staples,
    inventory_df,
    taken_proteins=None,
    require_band=None,
):
    taken_proteins = set(taken_proteins or [])
    exclude = {x for x in (exclude_ids or []) if x}
    exclude.update(x for x in (used_today or []) if x)
    scored = []
    for plan in iter_quick_meal_components(slot):
        if plan.get("id") in exclude:
            continue
        if evaluate_diet_for_master(plan).get("exclude"):
            continue
        protein = _master_protein_group(plan)
        if taken_proteins and protein in taken_proteins and protein not in ("other",):
            continue
        match = match_master_against_inventory(plan, inventory_df)
        score = _score_breakfast_component(
            plan, match, used_ids, prev_proteins, prev_staples
        )
        if require_band is not None and score[0] > require_band:
            continue
        scored.append((score, plan, match))
    scored.sort(key=lambda row: row[0])
    if not scored:
        return None, None
    return scored[0][1], scored[0][2]


def _compose_breakfast_master(parts_with_match):
    parts = [plan for plan, _match in parts_with_match if plan]
    if not parts:
        return None, None
    merged = _merge_component_matches(parts_with_match)
    name = _breakfast_set_display_name(parts)
    ingredients = []
    steps = []
    calories = 0
    minutes = 0
    seen_ing = set()
    for plan, _match in parts_with_match:
        calories += int(plan.get("calories") or 0)
        minutes = max(minutes, master_cooking_minutes(plan))
        for ing in plan.get("ingredients") or []:
            key = str(ing.get("name") or "").strip()
            if not key or key in seen_ing:
                continue
            seen_ing.add(key)
            ingredients.append(dict(ing))
        slot_label = {"staple": "主食", "main": "主菜", "side": "副菜"}.get(
            quick_meal_set_slot(plan), "一品"
        )
        for step in plan.get("steps") or []:
            text = str(step or "").strip()
            if text:
                steps.append(f"【{slot_label}】{text}")
    part_ids = [p.get("id") for p in parts if p.get("id")]
    master = {
        "id": "set-" + "+".join(part_ids),
        "name": name,
        "is_calendar_only": True,
        "calendar_only": True,
        "category": "quick_meal",
        "set_slot": "set",
        "role": "breakfast",
        "time": f"{minutes}分",
        "calories": calories,
        "cooking_time": minutes,
        "wash_up_score": 1,
        "tool_count": min(3, max(1, len(parts))),
        "servings": "1人分",
        "image_url": "",
        "point": "在庫の主食・主菜・副菜を組み合わせた朝食セットです。",
        "prep_tips": "品目ごとに手早く盛り付けると、冷める前に食べられます。",
        "ingredients": ingredients,
        "steps": steps,
        "set_part_ids": part_ids,
        "set_parts": [
            {
                "id": p.get("id"),
                "name": _breakfast_component_short_name(p),
                "slot": quick_meal_set_slot(p),
            }
            for p in parts
        ],
        "included_nutrients": [],
        "missing_nutrients": [],
    }
    _remember_calendar_set(master)
    return master, merged


def build_breakfast_set_meal(
    inventory_df,
    used_ids=None,
    used_today=None,
    prev_proteins=None,
    prev_staples=None,
    request_text="",
    exclude_ids=None,
):
    """主食・主菜・副菜を在庫に合わせてガッチャンコし、1つの朝食セットを返す。"""
    del request_text
    staple, staple_match = _pick_breakfast_component(
        "staple",
        used_ids,
        used_today,
        exclude_ids,
        prev_proteins,
        prev_staples,
        inventory_df,
    )
    taken_proteins = set()
    if staple:
        taken_proteins.add(_master_protein_group(staple))
    main, main_match = _pick_breakfast_component(
        "main",
        used_ids,
        used_today,
        exclude_ids,
        prev_proteins,
        prev_staples,
        inventory_df,
        taken_proteins=taken_proteins,
    )
    extra_main = None
    extra_match = None
    if main:
        taken_proteins.add(_master_protein_group(main))
        extra_main, extra_match = _pick_breakfast_component(
            "main",
            used_ids,
            used_today,
            list(exclude_ids or []) + [main.get("id")],
            prev_proteins,
            prev_staples,
            inventory_df,
            taken_proteins=taken_proteins,
            require_band=0,
        )
        if extra_main and _inventory_coverage_ratio(extra_match) < CALENDAR_COVERAGE_MIN:
            extra_main, extra_match = None, None
    side, side_match = _pick_breakfast_component(
        "side",
        used_ids,
        used_today,
        exclude_ids,
        prev_proteins,
        prev_staples,
        inventory_df,
    )
    core = []
    if staple:
        core.append((staple, staple_match))
    if main:
        core.append((main, main_match))
    if extra_main:
        core.append((extra_main, extra_match))
    if len(core) < 2 and side:
        core.append((side, side_match))
        side, side_match = None, None
    if side:
        trial = core + [(side, side_match)]
        trial_match = _merge_component_matches(trial)
        side_miss = int((side_match or {}).get("missing_count") or 0)
        if (
            _inventory_coverage_ratio(trial_match) >= CALENDAR_COVERAGE_MIN
            or _inventory_coverage_ratio(side_match) >= CALENDAR_COVERAGE_MIN
            or (len(core) >= 2 and side_miss <= 1)
        ):
            core = trial
    if len(core) < 2:
        return None, None
    return _compose_breakfast_master(core)


def _calendar_slot_candidates(slot, request_text, exclude_ids=None):
    """朝はカレンダー専用の軽食を優先し、それ以外は通常の定番主菜。"""
    exclude = {x for x in (exclude_ids or []) if x}
    breakfast = _is_breakfast_calendar_slot(slot, request_text) and not _wants_hearty_breakfast(
        request_text
    )
    if breakfast:
        candidates = [
            m
            for m in iter_quick_meal_plans()
            if m.get("id") not in exclude and quick_meal_set_slot(m) == "combo"
        ]
        candidates = [m for m in candidates if not evaluate_diet_for_master(m).get("exclude")]
        if candidates:
            return candidates
    candidates = [m for m in iter_main_masters() if m.get("id") not in exclude]
    candidates = [m for m in candidates if not evaluate_diet_for_master(m).get("exclude")]
    return candidates


def _calendar_pick_master(
    slot,
    used_ids,
    used_today,
    request_text,
    inventory_df,
    exclude_ids=None,
    prev_proteins=None,
    prev_staples=None,
):
    """定番レシピから、在庫と時間帯・リクエストに合う1件を選ぶ。"""
    breakfast = _is_breakfast_calendar_slot(slot, request_text)
    if breakfast and not _wants_hearty_breakfast(request_text):
        assembled, assembled_match = build_breakfast_set_meal(
            inventory_df,
            used_ids=used_ids,
            used_today=used_today,
            prev_proteins=prev_proteins,
            prev_staples=prev_staples,
            request_text=request_text,
            exclude_ids=exclude_ids,
        )
        if assembled:
            return assembled, assembled_match
    candidates = _calendar_slot_candidates(slot, request_text, exclude_ids=exclude_ids)
    if not candidates:
        return None, None
    scored = []
    for master in candidates:
        match = match_master_against_inventory(master, inventory_df)
        coverage = _inventory_coverage_ratio(match)
        band = _coverage_band(coverage)
        prefer = CALENDAR_SLOT_PREFER.get(slot) or ()
        slot_pen = 0 if master["id"] in prefer else 1
        same_day = 12 if master["id"] in used_today else 0
        recent = 0
        if master["id"] in used_ids:
            last = len(used_ids) - 1 - list(reversed(used_ids)).index(master["id"])
            gap = len(used_ids) - last
            recent = max(0, 6 - gap)
        expiry = 0 if match.get("uses_expiring") else 1
        kw = _calendar_keyword_penalty(master, request_text) + _calendar_style_penalty(master)
        variety = _calendar_variety_penalty(master, prev_proteins, prev_staples)
        morning = _calendar_breakfast_penalty(master, slot, request_text)
        staple_uses = -_breakfast_staple_use_count(master, match) if breakfast else 0
        scored.append(
            (
                (
                    band,
                    -coverage,
                    same_day,
                    recent,
                    variety,
                    morning,
                    staple_uses,
                    kw,
                    slot_pen,
                    expiry,
                    master_cooking_minutes(master),
                    -master_favorite_count(master),
                ),
                master,
                match,
            )
        )
    scored.sort(key=lambda row: row[0])
    if not scored:
        return None, None
    return scored[0][1], scored[0][2]


def _calendar_uses_inventory(master, match):
    missing = set(match.get("missing") or [])
    uses = []
    for ing in master.get("ingredients") or []:
        name = str(ing.get("name") or "").strip()
        if not name or name in missing:
            continue
        if any(is_owned_seasoning(n) for n in _master_ingredient_names(ing)):
            continue
        uses.append(name)
    return uses


def _calendar_append_extra(extras, seen, master, missing_name):
    name = str(missing_name or "").strip()
    if not name or is_owned_seasoning(name):
        return
    key = name
    if key in seen:
        return
    seen.add(key)
    ing = None
    for row in master.get("ingredients") or []:
        if name in _master_ingredient_names(row) or names_match_ingredient(row.get("name"), name):
            ing = row
            break
    qty = (ing or {}).get("quantity")
    unit = str((ing or {}).get("unit") or "").strip()
    if qty in ("少々", "適量", "", None):
        qty = 1
        unit = unit or "個"
    extras.append(
        {
            "name": name,
            "quantity": qty,
            "unit": unit or "個",
            "category": "",
            "estimated_price": int(
                estimate_ingredient_price(name, qty, unit or "個") or 0
            ),
        }
    )


def _is_grocery_cost_ingredient(ing):
    name = str((ing or {}).get("name") or "").strip()
    if not name:
        return False
    if is_owned_seasoning(name):
        return False
    qty = (ing or {}).get("quantity")
    if qty in ("少々", "適量", "", None):
        return False
    return True


def _master_ing_for_cost_name(master, name):
    target = str(name or "").strip()
    if not target or not master:
        return None
    for ing in (master or {}).get("ingredients") or []:
        names = _master_ingredient_names(ing)
        if any(names_match_ingredient(target, n) for n in names):
            return ing
        if names_match_ingredient(target, ing.get("name")):
            return ing
    return None


def _price_missing_ingredient(name, master=None, raw=None):
    """買い足し1件の概算。定番レシピがあればその分量で積む。"""
    qty = 1
    unit = "個"
    category = ""
    if isinstance(raw, dict):
        name = str(raw.get("name") or name or "").strip()
        if raw.get("quantity") not in (None, "", "少々", "適量"):
            qty = raw.get("quantity")
        unit = str(raw.get("unit") or unit).strip() or unit
        category = raw.get("category") or ""
    ing = _master_ing_for_cost_name(master, name) if master else None
    if ing:
        if ing.get("quantity") not in (None, "", "少々", "適量"):
            qty = ing.get("quantity")
        unit = str(ing.get("unit") or unit).strip() or unit
    if not name or is_owned_seasoning(name):
        return 0
    return int(estimate_ingredient_price(name, qty, unit, category) or 0)


def _iter_meal_missing(meal):
    for raw in meal.get("missing") or []:
        if isinstance(raw, dict):
            name = str(raw.get("name") or "").strip()
            if name:
                yield name, raw
            continue
        name = str(raw or "").strip()
        if name:
            yield name, None


def _master_grocery_cost(master, missing_names=None):
    """定番レシピの買い足し概算。missing_names がなければ全材料（調味料除く）。"""
    if missing_names is not None:
        total = 0
        seen = set()
        for name in missing_names:
            text = str(name or "").strip()
            if not text or text in seen:
                continue
            seen.add(text)
            total += _price_missing_ingredient(text, master)
        return total
    total = 0
    seen = set()
    for ing in (master or {}).get("ingredients") or []:
        name = str(ing.get("name") or "").strip()
        if not _is_grocery_cost_ingredient(ing) or name in seen:
            continue
        seen.add(name)
        qty = ing.get("quantity")
        unit = str(ing.get("unit") or "").strip() or "個"
        total += int(estimate_ingredient_price(name, qty, unit) or 0)
    return total


def _meal_grocery_cost(meal):
    """1食の買い足し目安。在庫にある食材は含めない。"""
    if not isinstance(meal, dict) or meal.get("skipped"):
        return 0
    mid = _meal_master_id(meal)
    master = find_master_by_id(mid) if mid else None
    if master:
        if "missing" in meal:
            missing = list(meal.get("missing") or [])
        else:
            match = match_master_against_inventory(master)
            missing = list(match.get("missing") or [])
        return _master_grocery_cost(master, missing_names=missing)
    total = 0
    seen = set()
    for name, raw in _iter_meal_missing(meal):
        if name in seen or is_owned_seasoning(name):
            continue
        seen.add(name)
        total += _price_missing_ingredient(name, None, raw)
    return total


def _calendar_recipe_cost_key(meal):
    if not isinstance(meal, dict):
        return ""
    mid = str(_meal_master_id(meal) or "").strip()
    if mid:
        return "id:" + mid
    name = str(meal.get("name") or meal.get("recipe_name") or "").strip()
    return ("name:" + name) if name else ""


def _attach_calendar_costs(plan):
    """献立カレンダーに、在庫不足分だけの買い足し目安を載せる。同一メニューは1セットだけ数える。"""
    if not isinstance(plan, dict):
        return plan
    extras = []
    seen_extra = set()
    counted_recipes = set()
    meal_missing_total = 0
    for day in plan.get("days") or []:
        if not isinstance(day, dict):
            continue
        day_total = 0
        for key, _ in MEAL_CALENDAR_SLOTS:
            meal = day.get(key)
            if not isinstance(meal, dict):
                continue
            if meal.get("skipped"):
                meal["estimated_cost"] = 0
                continue
            rkey = _calendar_recipe_cost_key(meal)
            duplicate = bool(rkey and rkey in counted_recipes)
            if rkey:
                counted_recipes.add(rkey)
            mid = _meal_master_id(meal)
            master = find_master_by_id(mid) if mid else None
            if master:
                match = match_master_against_inventory(master)
                meal["missing"] = list(match.get("missing") or [])
                if match.get("coverage") not in (None, ""):
                    meal["coverage"] = match.get("coverage")
            if duplicate:
                meal["estimated_cost"] = 0
                continue
            cost = _meal_grocery_cost(meal)
            meal["estimated_cost"] = cost
            day_total += cost
            for name, raw in _iter_meal_missing(meal):
                if master:
                    _calendar_append_extra(extras, seen_extra, master, name)
                elif name not in seen_extra:
                    seen_extra.add(name)
                    extras.append(
                        {
                            "name": name,
                            "quantity": (raw or {}).get("quantity") or 1 if isinstance(raw, dict) else 1,
                            "unit": (raw or {}).get("unit") or "個" if isinstance(raw, dict) else "個",
                            "category": "",
                            "estimated_price": _price_missing_ingredient(name, None, raw),
                        }
                    )
        day["estimated_cost"] = day_total
        meal_missing_total += day_total
    extra_total = 0
    for item in extras:
        if not isinstance(item, dict):
            continue
        price = int(
            estimate_ingredient_price(
                item.get("name"),
                item.get("quantity") or 1,
                item.get("unit") or "個",
                item.get("category") or "",
            )
            or 0
        )
        item["estimated_price"] = price
        extra_total += price
    plan["extra_ingredients"] = extras
    plan["extra_total"] = extra_total
    plan["estimated_cost"] = extra_total
    plan["meal_missing_total"] = extra_total
    return plan


def format_meal_cost_label(cost, prefix="買い足し目安"):
    try:
        yen = max(0, int(cost or 0))
    except (TypeError, ValueError):
        yen = 0
    if yen <= 0:
        return f"{prefix}: なし"
    return f"{prefix}: 約{yen:,}円"


def build_meal_calendar_from_masters(schedule, extra_budget, inventory_df, free_request=""):
    """登録済み定番レシピと在庫照合だけで献立カレンダーを組む。"""
    sync_inventory_session(inventory_df)
    days_raw = []
    extras = []
    seen_extra = set()
    used_ids = []
    ready_n = 0
    slot_n = 0
    overall = str(free_request or "").strip()
    hist_proteins, hist_staples = _calendar_history_context()
    prev_proteins = list(hist_proteins)
    prev_staples = list(hist_staples)
    for day in schedule:
        entry = {"date": day.get("date"), "weekday": day.get("weekday")}
        used_today = []
        day_req = _calendar_request_text(overall, day.get("request"))
        slot_prefs = day.get("slot_prefs") if isinstance(day.get("slot_prefs"), dict) else {}
        for key, _label in MEAL_CALENDAR_SLOTS:
            if key not in (day.get("meals") or []):
                continue
            slot_n += 1
            slot_req = _calendar_request_text(day_req, slot_prefs.get(key))
            master, match = _calendar_pick_master(
                key,
                used_ids,
                used_today,
                slot_req,
                inventory_df,
                prev_proteins=prev_proteins,
                prev_staples=prev_staples,
            )
            if not master:
                entry[key] = {
                    "name": "（条件に合う定番なし）",
                    "uses_inventory": [],
                    "note": "世帯の絶対NGに合う定番レシピがありません。",
                    "master_id": "",
                    "source": "master",
                }
                continue
            part_ids = list(master.get("set_part_ids") or [master["id"]])
            used_ids.extend(part_ids)
            used_today.extend(part_ids)
            if match.get("ready") or _inventory_coverage_ratio(match) >= 0.999:
                ready_n += 1
            note_bits = [
                match.get("caption") or master.get("point") or "",
            ]
            quick = is_calendar_only_master(master) or bool(master.get("set_part_ids"))
            uses = match.get("uses_inventory") or _calendar_uses_inventory(master, match)
            entry[key] = {
                "name": master["name"],
                "uses_inventory": uses,
                "note": " ／ ".join(bit for bit in note_bits if bit),
                "master_id": master["id"],
                "source": (
                    "breakfast_set"
                    if master.get("set_part_ids")
                    else ("quick_meal" if quick else "master")
                ),
                "calendar_only": quick,
                "missing": list(match.get("missing") or []),
                "coverage": _inventory_coverage_ratio(match),
                "set_parts": list(master.get("set_parts") or []),
            }
            for miss in match.get("missing") or []:
                _calendar_append_extra(extras, seen_extra, master, miss)
        day_proteins = []
        day_staples = []
        for mid in used_today:
            found = find_master_by_id(mid)
            if not found:
                continue
            day_proteins.append(_master_protein_group(found))
            day_staples.append(_master_staple_group(found))
        if day_proteins:
            prev_proteins = day_proteins
        if day_staples:
            prev_staples = day_staples
        days_raw.append(entry)
    if slot_n:
        summary = (
            f"登録済みの定番レシピ {len(iter_main_masters())} 件から献立を組みました。"
            f"今すぐ作れる枠は {ready_n} / {slot_n} 件です。"
            "新しい料理は作りません。主食材と主食は前日と重ならないようずらし、"
            "朝食は主食・主菜・副菜を在庫から組み合わせたセットにしています。"
            "在庫カバー率が70%以上の献立は、不足食材つきでも提案します。"
        )
    else:
        summary = "食事枠が選ばれていないため、献立は空です。"
    return _attach_calendar_costs(
        _attach_master_ids(
            normalize_meal_calendar(
                {
                    "summary": summary,
                    "combination_reason": "登録済みの定番レシピから朝昼晩を組み合わせました。",
                    "days": days_raw,
                    "extra_ingredients": extras,
                    "free_request": overall,
                },
                schedule,
                extra_budget,
            )
        )
    )


def _calendar_slot_from_text(text):
    t = str(text or "")
    if any(w in t for w in ("朝食", "朝ごはん", "あさ")) or ("朝" in t and "昼" not in t):
        return "breakfast"
    if any(w in t for w in ("昼食", "昼ごはん", "ひる")) or "昼" in t:
        return "lunch"
    if any(w in t for w in ("夕食", "晩ごはん", "夕ごはん", "ばん")) or "晩" in t or "夕" in t:
        return "dinner"
    return None


def _meal_master_id(meal):
    if not isinstance(meal, dict):
        return None
    mid = meal.get("master_id")
    if mid:
        return mid
    name = str(meal.get("name") or "").strip()
    found = find_recipe_in_catalog(name=name)
    return found["id"] if found else None


def _calendar_meal_to_recipe(meal, slot_key=""):
    """カレンダー1枠を調理ログ／栄養ログ用のレシピ形にする（1人分）。"""
    meal = meal if isinstance(meal, dict) else {}
    mid = _meal_master_id(meal)
    master = find_master_by_id(mid) if mid else None
    slot_ja = dict(MEAL_CALENDAR_SLOTS).get(slot_key, slot_key)
    if master:
        recipe = master_to_recipe(master)
        people = master_base_servings(master)
        per = calories_per_person(master.get("calories"), people)
        recipe["total_calories"] = per
        recipe["calories"] = per
        recipe["servings"] = "1人分"
        recipe["_intake_people"] = 1
        recipe["cooking_time"] = master_cooking_minutes(master)
        recipe["time"] = master.get("time") or recipe.get("time")
        recipe["category"] = master_genre(master) or recipe.get("category")
        recipe["source"] = meal.get("source") or recipe.get("source") or "calendar"
        recipe["slot"] = slot_ja
        recipe["master_id"] = master.get("id") or mid
        if meal.get("set_parts"):
            recipe["set_parts"] = list(meal.get("set_parts") or [])
        if not recipe.get("used_ingredients"):
            recipe["used_ingredients"] = [
                {"name": n} for n in (meal.get("uses_inventory") or []) if n
            ]
        return recipe
    kcal = meal.get("calories")
    if kcal in (None, ""):
        kcal = meal.get("estimated_calories") or 0
    try:
        kcal = int(round(float(kcal or 0)))
    except (TypeError, ValueError):
        kcal = 0
    return {
        "recipe_name": meal.get("name") or "献立",
        "used_ingredients": [
            {"name": n} for n in (meal.get("uses_inventory") or []) if n
        ],
        "total_calories": kcal,
        "calories": kcal,
        "servings": "1人分",
        "_intake_people": 1,
        "category": meal.get("category") or "",
        "source": meal.get("source") or "calendar",
        "time": meal.get("time") or "",
        "cooking_time": meal.get("cooking_time"),
        "slot": slot_ja,
        "master_id": mid or "",
        "included_nutrients": list(meal.get("included_nutrients") or []),
        "composition": list(meal.get("composition") or []),
        "dishes": list(meal.get("dishes") or []),
        "set_parts": list(meal.get("set_parts") or []),
        "set_part_ids": list(meal.get("set_part_ids") or []),
    }


def current_food_mbti_code():
    try:
        result = diagnose_food_mbti_from_session()
    except Exception:
        result = {}
    return str((result or {}).get("code") or "").strip().upper()


def render_public_recipe_stamps(master):
    """他ユーザーにも見える公開スタンプ。調理後の自分用評価とは別。"""
    mid = str((master or {}).get("id") or "")
    if not mid:
        return
    st.markdown("**みんなのスタンプ**")
    st.caption("他のユーザーにも見えます。共感したら押してください（調理後の評価とは別です）。")
    try:
        counts = recipe_public_stamp_counts(mid) or {}
    except Exception:
        counts = {}
    try:
        mine = set(user_recipe_stamps(mid) or [])
    except Exception:
        mine = set()
    cols = st.columns(len(FEEDBACK_STAMP_LABELS))
    changed = False
    for col, label in zip(cols, FEEDBACK_STAMP_LABELS):
        try:
            n = int(counts.get(label) or 0)
        except (TypeError, ValueError):
            n = 0
        pressed = label in mine
        btn_label = f"{label} {n}" if n else label
        with col:
            if st.button(
                btn_label,
                key=f"pub_stamp_{mid}_{label}",
                type="primary" if pressed else "secondary",
                use_container_width=True,
            ):
                try:
                    toggle_recipe_public_stamp(
                        mid, label, mbti_type=current_food_mbti_code()
                    )
                except Exception:
                    pass
                changed = True
    if changed:
        refresh_recipe_social_caches()
        stay_on_recipe_screen(RECIPE_SUB_MASTER)
        st.rerun()


def household_recipe_advice_lines(recipe=None):
    """材料・工程に寄せた代替。一般論のコピーは出さない。"""
    custom = [str(x) for x in (st.session_state.get("household_custom") or [])]
    flags = {
        "kids_mild": any("子供" in x or "マイルド" in x for x in custom),
        "high_protein": any("タンパク" in x for x in custom),
        "low_carb": any("糖質" in x or "ロカボ" in x for x in custom),
        "reduce_salt": any("減塩" in x for x in custom),
    }
    if not any(flags.values()):
        return []
    recipe = recipe or {}
    names = []
    for ing in recipe.get("ingredients") or []:
        if isinstance(ing, dict):
            names.append(str(ing.get("display_name") or ing.get("name") or ""))
        else:
            names.append(str(ing or ""))
    for dish in recipe.get("dishes") or []:
        if not isinstance(dish, dict):
            continue
        for ing in dish.get("used_ingredients") or dish.get("ingredients") or []:
            if isinstance(ing, dict):
                names.append(str(ing.get("name") or ""))
            else:
                names.append(str(ing or ""))
    steps = []
    for step in recipe.get("steps") or []:
        if isinstance(step, dict):
            steps.append(str(step.get("instruction") or step.get("text") or ""))
        else:
            steps.append(str(step or ""))
    blob = " ".join(
        [
            str(recipe.get("name") or recipe.get("recipe_name") or ""),
            " ".join(names),
            " ".join(steps),
        ]
    )
    advice = []
    if flags.get("kids_mild"):
        if "豆板醤" in blob:
            advice.append(
                "子供向け：このレシピの豆板醤は半分（または小さじ1）にし、甜面醤や味噌でまろやかにしてください。"
            )
        elif any(token in blob for token in ("唐辛子", "一味", "七味", "ラー油", "花椒")):
            advice.append(
                "子供向け：唐辛子・ラー油は抜き、大人用だけ別皿で足すと刺激を分けられます。"
            )
        else:
            advice.append(
                "子供向け：この料理の辛み・刺激の調味料は工程の最後に分け、子供用はだしと塩胡椒だけで整えてください。"
            )
    if flags.get("high_protein"):
        if "卵" in blob:
            advice.append("高タンパク：このレシピの卵を1個増やし、とじ工程でたんぱく質を足してください。")
        if "鶏もも" in blob:
            advice.append(
                "高タンパク：鶏もも肉を同じ分量の鶏むね肉に替えると、脂質を抑えてたんぱく質が上がります。"
            )
        if "豆腐" in blob and not any("卵を1個" in line for line in advice):
            advice.append("高タンパク：木綿豆腐を1/2丁追加するか、絹ごしを木綿に替えるとたんぱく質が増えます。")
        if not any("高タンパク" in line for line in advice):
            advice.append("高タンパク：仕上げに卵を1個落とすか、鶏むねの細切れを50g足してください。")
    if flags.get("low_carb"):
        if any(token in blob for token in ("ご飯", "白米", "米", "じゃがいも")):
            if "じゃがいも" in blob:
                advice.append("糖質オフ：じゃがいもは1個減らし、こんにゃくや野菜を足してください。")
            if any(token in blob for token in ("ご飯", "白米", "米")):
                advice.append("糖質オフ：ご飯は茶碗半分（約75g）にし、野菜のおかずを増量してください。")
            if not any("糖質オフ" in line for line in advice):
                advice.append("糖質オフ：主食は半分にし、この献立の野菜量を増やしてください。")
        elif any(token in blob for token in ("麺", "パスタ", "うどん", "そば")):
            advice.append("糖質オフ：麺は表示分量の半分にし、野菜とたんぱく質のおかずを主にしてください。")
        else:
            advice.append("糖質オフ：砂糖の甘みは減らし、野菜を増量して主食は控えめにしてください。")
    if flags.get("reduce_salt"):
        if any(token in blob for token in ("醤油", "しょうゆ")):
            advice.append("減塩：このレシピの醤油は分量の半分にし、酢か柑橘で味を立ててください。")
        else:
            advice.append("減塩：塩・めんつゆは半分にし、だしと酸味で味を補ってください。")
    return advice


def _calendar_chip_select(label, options, key):
    """ジャンル／気分をワンタップで複数選択する。"""
    pills = getattr(st, "pills", None)
    if callable(pills):
        selected = pills(label, list(options), selection_mode="multi", key=key)
        return [str(x) for x in (selected or [])]
    chosen = st.multiselect(label, list(options), key=key)
    return [str(x) for x in (chosen or [])]


def _calendar_slot_pref_choice(value):
    text = str(value or "").strip()
    if text in ("", "指定なし"):
        return ""
    return text


def _calendar_slot_pref_text(iso, key):
    genre = _calendar_slot_pref_choice(
        st.session_state.get(f"cal_slot_genre_{iso}_{key}")
    )
    mood = _calendar_slot_pref_choice(
        st.session_state.get(f"cal_slot_mood_{iso}_{key}")
    )
    req = str(st.session_state.get(f"cal_slot_req_{iso}_{key}") or "").strip()
    return _calendar_request_text(genre, mood, req)


def render_calendar_slot_pref_controls(iso, key):
    gcol, mcol = st.columns(2)
    with gcol:
        st.selectbox(
            "ジャンル",
            ["指定なし", *CALENDAR_GENRE_TAGS],
            key=f"cal_slot_genre_{iso}_{key}",
        )
    with mcol:
        st.selectbox(
            "気分",
            ["指定なし", *CALENDAR_MOOD_TAGS],
            key=f"cal_slot_mood_{iso}_{key}",
        )
    st.text_input(
        "この枠へのリクエスト",
        key=f"cal_slot_req_{iso}_{key}",
        placeholder="例: 野菜多め / 魚料理",
    )


def render_save_prepared_meal_controls(recipe, key_prefix, master_id="", default_servings=4):
    """レシピ詳細から作り置きへ保存する。"""
    if not recipe:
        return
    cols = st.columns([2, 3])
    with cols[0]:
        n = st.number_input(
            "作り置きの食数",
            min_value=1,
            max_value=12,
            value=int(default_servings or 4),
            step=1,
            key=f"{key_prefix}_n",
        )
    with cols[1]:
        st.caption("保存すると材料在庫を減らし、在庫一覧の「料理在庫」に出ます。")
        if st.button("🍱 作り置きとして保存", key=f"{key_prefix}_save"):
            payload = dict(recipe)
            payload["master_id"] = master_id or payload.get("master_id") or ""
            result, err = save_prepared_meal(
                payload,
                servings_total=int(n),
                master_id=payload["master_id"],
            )
            if err:
                st.error(err)
            else:
                depleted = (result or {}).get("depleted") or []
                names = "、".join(
                    str(x.get("name") or "") for x in depleted if x.get("name")
                )
                if names:
                    st.success(
                        f"作り置きを {int(n)} 食分保存しました。"
                        f"在庫切れ（{names}）を買い物リストへ入れました。"
                    )
                else:
                    st.success(f"作り置きを {int(n)} 食分保存しました。")
                st.rerun()


def render_prepared_meals_section():
    """在庫一覧の先頭。0件なら出さない。"""
    meals = list_prepared_meals() if callable(list_prepared_meals) else []
    if not meals:
        return
    st.subheader("🍱 料理在庫（作り置き）")
    for meal in meals:
        left = meal.get("servings_left") or 0
        try:
            left_txt = format_qty(left)
        except Exception:
            left_txt = str(left)
        kcal = meal.get("calories_per_serving") or 0
        with st.container(border=True):
            st.markdown(f"**{meal.get('recipe_name') or '作り置き'}**　残り {left_txt} 食分")
            if kcal:
                st.caption(f"1食あたり 約{int(kcal)} kcal")
            if st.button("1食分食べる", key=f"eat_prep_{meal.get('id')}"):
                result, err = eat_prepared_meal(meal.get("id"))
                if err:
                    st.error(err)
                else:
                    st.success("1食分食べました。栄養ログに反映しました。")
                    st.rerun()
    st.divider()


def favorite_count_visible(count):
    try:
        n = max(0, int(count or 0))
    except (TypeError, ValueError):
        n = 0
    return n, n >= FAVORITE_COUNT_VISIBLE_MIN


def mbti_recommend_badge_text(master, counts=None, mbti_code=""):
    code = str(mbti_code or current_food_mbti_code() or "").strip().upper()
    if not code:
        return ""
    mid = str((master or {}).get("id") or "")
    n = 0
    mapping = counts
    if mapping is None:
        try:
            mapping = mbti_stamp_counts_by_recipe(code) or {}
        except Exception:
            mapping = {}
    try:
        n = int((mapping or {}).get(mid) or 0)
    except (TypeError, ValueError):
        n = 0
    if n < 1:
        return ""
    return f"あなたと同じ【{code}】のユーザーから人気！"


def apply_eat_to_taste_profile(stamp="", quick_comment="", difficulty=""):
    helper = getattr(_kitchen_assist, "apply_quick_eat_feedback", None)
    if not callable(helper):
        return
    st.session_state["taste_profile"] = helper(
        st.session_state.get("taste_profile"),
        stamp=stamp,
        quick_comment=quick_comment,
        difficulty=difficulty,
    )


def suggested_daily_calorie_limit():
    ref = get_nutrition_reference(
        st.session_state.get("user_gender") or DEFAULT_PROFILE_GENDER,
        st.session_state.get("user_age_group") or DEFAULT_PROFILE_AGE_GROUP,
        st.session_state.get("user_activity_level") or DEFAULT_PROFILE_ACTIVITY,
    )
    try:
        return int(ref.get("energy_kcal") or 2000)
    except (TypeError, ValueError):
        return 2000


def _nutrition_ratio_score(actual, target):
    if target <= 0:
        return 100.0 if actual <= 0 else 0.0
    ratio = actual / target
    if 0.9 <= ratio <= 1.1:
        return 100.0
    if ratio < 0.9:
        return max(0.0, 100.0 * (ratio / 0.9))
    return max(0.0, 100.0 * (1.1 / ratio))


def compute_comprehensive_nutrition_score(ref):
    targets = _nutrition_target_macros(ref)
    try:
        totals = get_nutrition_range_totals(days=7)
    except Exception:
        totals = {}
    days_with = max(1, int(totals.get("days_with_intake") or 0))
    cal = float(totals.get("calories") or 0)
    protein = float(totals.get("protein_g") or 0)
    fat = float(totals.get("fat_g") or 0)
    carb = float(totals.get("carbohydrate_g") or 0)
    calorie_score = _nutrition_ratio_score(cal / days_with, float(targets.get("calories") or 2000))
    if cal > 0:
        protein_score = _nutrition_ratio_score((protein * 4.0) / cal, 0.15)
        fat_score = _nutrition_ratio_score((fat * 9.0) / cal, 0.25)
        carb_score = _nutrition_ratio_score((carb * 4.0) / cal, 0.60)
    else:
        protein_score = fat_score = carb_score = 0.0
    score = int(round((calorie_score + protein_score + fat_score + carb_score) / 4.0))
    return max(0, min(100, score))


def _mark_calendar_meal_eaten(plan, day, slot_key, extra=None):
    date_key = str((day or {}).get("date") or "")[:10]
    extra = extra if isinstance(extra, dict) else {}
    for entry in (plan or {}).get("days") or []:
        if str(entry.get("date") or "")[:10] != date_key:
            continue
        meal = entry.get(slot_key)
        if isinstance(meal, dict):
            meal["eaten"] = True
            meal["eaten_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            if extra.get("cook_feedback"):
                meal["cook_feedback"] = extra["cook_feedback"]
        return plan
    return plan


def group_member_choice_map():
    """グループメンバーの id と表示名。"""
    try:
        info = get_current_group_info()
    except Exception:
        info = {"members": []}
    members = list(info.get("members") or [])
    uid = st.session_state.get("auth_user_id")
    member_ids = []
    labels = {}
    for member in members:
        try:
            mid = int(member["user_id"])
        except (TypeError, ValueError, KeyError):
            continue
        member_ids.append(mid)
        name = member.get("display_name") or f"ユーザー{mid}"
        if member.get("is_self"):
            name += "（あなた）"
        labels[mid] = name
    if uid not in (None, "") and int(uid) not in member_ids:
        member_ids = [int(uid)] + member_ids
        labels.setdefault(int(uid), "あなた")
    return member_ids, labels


def render_meal_share_picker(key_prefix):
    """レシピごとに作った人・食べた人を選ぶ。1人グループでは出さない。"""
    member_ids, labels = group_member_choice_map()
    uid = st.session_state.get("auth_user_id")
    cook_key = f"share_{key_prefix}_cook"
    eat_key = f"share_{key_prefix}_eaters"
    default_uid = int(uid) if uid not in (None, "") else (member_ids[0] if member_ids else None)
    if len(member_ids) <= 1:
        if default_uid is not None:
            st.session_state[cook_key] = default_uid
            st.session_state[eat_key] = [default_uid]
        return
    if cook_key not in st.session_state or st.session_state.get(cook_key) not in member_ids:
        st.session_state[cook_key] = (
            default_uid if default_uid in member_ids else member_ids[0]
        )
    current_eaters = [
        int(x) for x in (st.session_state.get(eat_key) or []) if x in member_ids
    ]
    if not current_eaters and default_uid in member_ids:
        current_eaters = [default_uid]
    st.session_state[eat_key] = current_eaters
    st.markdown("**作った人 / 食べた人**")
    st.selectbox(
        "作った人",
        options=member_ids,
        format_func=lambda value: labels.get(value, str(value)),
        key=cook_key,
        help="調理の実績データは作った人のアカウントに残します。",
    )
    st.multiselect(
        "食べた人",
        options=member_ids,
        format_func=lambda value: labels.get(value, str(value)),
        key=eat_key,
        help="栄養と調理後の評価は、食べた人それぞれのアカウントに届きます。",
    )


def meal_share_from_prefix(key_prefix=""):
    """レシピ画面のピッカー結果。未表示（1人）なら自分のみ。"""
    uid = st.session_state.get("auth_user_id")
    member_ids, _labels = group_member_choice_map()
    default_uid = int(uid) if uid not in (None, "") else None
    if not key_prefix or len(member_ids) <= 1:
        eaters = [default_uid] if default_uid is not None else []
        return default_uid, eaters
    cook = st.session_state.get(f"share_{key_prefix}_cook") or default_uid
    eaters = list(st.session_state.get(f"share_{key_prefix}_eaters") or [])
    try:
        cook_id = int(cook)
    except (TypeError, ValueError):
        cook_id = default_uid
    clean = []
    for raw in eaters:
        try:
            eater_id = int(raw)
        except (TypeError, ValueError):
            continue
        if eater_id not in clean:
            clean.append(eater_id)
    if not clean and default_uid is not None:
        clean = [default_uid]
    return cook_id, clean


def current_meal_share():
    """互換用。レシピ指定が無いときのフォールバック。"""
    return meal_share_from_prefix("")


def _cook_complete_with_group(recipe, share_key="", **kwargs):
    cook_id, eater_ids = meal_share_from_prefix(share_key)
    kwargs.setdefault("cooked_by_user_id", cook_id)
    kwargs.setdefault("eater_user_ids", eater_ids)
    return apply_cook_complete(recipe, **kwargs)


def public_app_base_url():
    """招待リンク用の公開URL。"""
    try:
        headers = getattr(st.context, "headers", None)
    except Exception:
        headers = None

    def _header(name):
        if headers is None:
            return ""
        getter = getattr(headers, "get", None)
        if callable(getter):
            return str(getter(name) or getter(name.lower()) or "").strip()
        try:
            return str(headers[name]).strip()
        except Exception:
            return ""

    origin = _header("Origin") or _header("origin")
    if origin:
        return origin.rstrip("/")
    proto = _header("X-Forwarded-Proto") or "http"
    host = _header("X-Forwarded-Host") or _header("Host") or "localhost:8502"
    return f"{proto}://{host}".rstrip("/")


def _clear_group_invite_token():
    st.session_state.pop("pending_group_invite_token", None)
    _qp_delete("group_invite")


def render_group_invite_gate():
    """共有リンクを開いた相手が、自分で参加を許可する。"""
    token = str(_qp_get("group_invite") or "").strip()
    if token:
        st.session_state["pending_group_invite_token"] = token
    else:
        token = str(st.session_state.get("pending_group_invite_token") or "").strip()
    if not token:
        return
    dismissed = st.session_state.get("dismissed_group_invite_tokens") or []
    if token in set(dismissed):
        return
    try:
        info = peek_group_invite(token)
    except Exception:
        info = {"ok": False}
    if not info.get("ok"):
        st.warning("招待リンクが見つかりません。新しいリンクを送ってもらってください。")
        return
    if info.get("own_invite"):
        st.info("これは自分が作った招待リンクです。相手にLINEなどで送ってください。")
        return
    if info.get("already_member"):
        st.success("すでにこのグループに参加しています。")
        _clear_group_invite_token()
        return
    if info.get("expired"):
        st.error("この招待リンクの期限が切れています。新しいリンクを送ってもらってください。")
        return
    group_name = info.get("group_name") or "グループ"
    inviter = info.get("inviter_name") or "家族"
    st.info(
        f"{inviter} から「{group_name}」への招待です。"
        "参加すると冷蔵庫と買い物リストを共有します。自分で許可するまで入りません。"
    )
    c1, c2 = st.columns(2)
    if c1.button("参加する", type="primary", key="group_invite_accept"):
        ok, msg = accept_group_invite(token)
        if ok:
            _clear_group_invite_token()
            st.success(msg)
            st.rerun()
        else:
            st.error(msg or "参加できませんでした。")
    if c2.button("参加しない", key="group_invite_decline"):
        seen = list(dismissed)
        if token not in seen:
            seen.append(token)
        st.session_state["dismissed_group_invite_tokens"] = seen
        _clear_group_invite_token()
        st.rerun()


def _open_calendar_feedback_keys():
    """カレンダー上で今まさに評価フォームが出ている料理。"""
    keys = set()
    plan = st.session_state.get("meal_calendar_plan") or {}
    for day in plan.get("days") or []:
        for slot, _label in MEAL_CALENDAR_SLOTS:
            meal = day.get(slot) or {}
            if not meal.get("eaten"):
                continue
            cook_fb = meal.get("cook_feedback") or {}
            if cook_fb.get("skipped") or cook_fb.get("portion") or cook_fb.get("difficulty"):
                continue
            mid = str(_meal_master_id(meal) or "").strip()
            name = str(meal.get("name") or "").strip()
            if mid:
                keys.add(("id", mid))
            if name:
                keys.add(("name", name))
    return keys


def render_pending_eater_evaluations():
    """他の人が作って、自分が食べた料理の調理後評価。"""
    skip_mid = str(st.session_state.get("pending_master_feedback") or "")
    showing_master_form = False
    if skip_mid:
        if st.session_state.get(FEATURED_PAGE_KEY):
            showing_master_form = True
        elif st.session_state.get("main_nav") == NAV_RECIPE:
            showing_master_form = str(st.session_state.get("selected_master_id") or "") == skip_mid
    calendar_open = set()
    if st.session_state.get("main_nav") == NAV_CALENDAR:
        calendar_open = _open_calendar_feedback_keys()
    try:
        pending = list_pending_cook_evaluations()
    except Exception:
        pending = []
    visible = []
    for row in pending:
        mid = str(row.get("master_id") or "")
        name = str(row.get("recipe_name") or "")
        if showing_master_form and mid == skip_mid:
            continue
        if ("id", mid) in calendar_open or ("name", name) in calendar_open:
            continue
        visible.append(row)
    if not visible:
        return
    st.markdown("### 📝 食べた料理の評価")
    st.caption("家族が作った料理の感想です。あなたのアカウントにだけ残ります。")
    for row in visible:
        cook_name = row.get("cooked_by_name") or "家族"
        title = row.get("recipe_name") or "料理"
        with st.expander(f"{title}（作った人: {cook_name}）", expanded=True):
            saved = render_cook_feedback_form(
                f"eater_eval_{row['id']}",
                title,
                master_id=row.get("master_id") or "",
                evaluation_id=row["id"],
                cooking_log_id=row.get("cooking_log_id"),
            )
            if saved:
                st.success("評価を保存しました。")
                st.rerun()
            if st.button("今は評価しない", key=f"eater_eval_skip_{row['id']}"):
                skip_cook_evaluation(row["id"])
                st.rerun()


def render_family_group_sidebar():
    """グループ名とメンバー、招待リンクの共有。"""
    try:
        info = get_current_group_info()
    except Exception:
        info = {
            "group_id": None,
            "group_name": "",
            "role": "",
            "members": [],
            "is_admin": False,
        }
    members = list(info.get("members") or [])
    st.sidebar.markdown("**👨‍👩‍👧‍👦 ファミリーグループ**")
    group_name = info.get("group_name") or "未作成"
    st.sidebar.caption(f"{group_name}（{info.get('role') or 'admin'}）")
    if len(members) <= 1:
        st.sidebar.caption(
            "新規ユーザーには自動で1人グループが作られます。"
            "招待リンクを送り、相手がリンクを開いて「参加する」を押したときだけ家族グループになります。"
        )
    for member in members:
        mark = "あなた" if member.get("is_self") else (member.get("role") or "member")
        st.sidebar.write(f"- {member.get('display_name') or 'メンバー'}（{mark}）")
    if info.get("is_admin"):
        st.sidebar.caption(
            "名前では入れません。招待リンクを共有し、相手が開いて「参加する」を許可したときだけ入ります。"
        )
        if st.sidebar.button("招待リンクを作る", key="group_invite_create"):
            result = create_group_invite()
            if result.get("ok"):
                st.session_state["group_invite_token"] = result.get("token") or ""
                st.session_state["group_invite_expires"] = result.get("expires_at") or ""
                st.session_state["group_invite_name"] = result.get("group_name") or group_name
                st.rerun()
            else:
                st.sidebar.error(result.get("message") or "招待リンクを作れませんでした。")
        token = st.session_state.get("group_invite_token") or ""
        if token:
            invite_url = f"{public_app_base_url()}/?group_invite={quote(token, safe='')}"
            st.sidebar.code(invite_url, language=None)
            share_name = st.session_state.get("group_invite_name") or group_name
            line_text = (
                f"Smart Kitchen AIのグループ「{share_name}」に招待します。"
                "リンクを開いて「参加する」を押してください。\n"
                f"{invite_url}"
            )
            line_url = "https://line.me/R/msg/text/?" + quote(line_text)
            if hasattr(st, "link_button"):
                st.sidebar.link_button("LINEで送る", line_url)
            else:
                st.sidebar.markdown(f"[LINEで送る]({line_url})")
            expires = st.session_state.get("group_invite_expires") or ""
            if expires:
                st.sidebar.caption(f"有効期限: {expires}（7日間）")


def _commit_calendar_meal_eaten(plan, day, slot_key, meal, feedback=None, share_key=""):
    """調理完了（食べた！）: 栄養ログと味覚プロファイルを一連で更新する。"""
    meal = meal if isinstance(meal, dict) else {}
    feedback = feedback if isinstance(feedback, dict) else {}
    if meal.get("eaten"):
        st.info("この献立はすでに食べた記録があります。")
        return
    fail_msg = "記録に失敗しました。もう一度お試しください。"
    try:
        recipe = _calendar_meal_to_recipe(meal, slot_key)
        classify = getattr(_food_mbti, "classify_cooking_log_flags", None)
        if callable(classify):
            recipe.update(classify(recipe))
        facts = estimate_recipe_nutrition_facts(recipe, people=1)
        recipe["nutrition_facts"] = facts
        recipe["mbti_type"] = current_food_mbti_code()
        depleted = _cook_complete_with_group(
            recipe,
            share_key=share_key,
            nutrition=facts,
            slot=recipe.get("slot") or "",
            source="calendar",
            mbti_type=recipe["mbti_type"],
        )
        plan = _mark_calendar_meal_eaten(plan, day, slot_key, feedback)
        persist_meal_calendar_plan(plan)
        st.session_state.pop("nutrition_result", None)
        st.session_state.pop("nutrition_result__sig", None)
        st.toast("栄養に反映しました！よかったら下の調理後の評価を残してください。")
        if depleted:
            names = "、".join(x.get("name") or "" for x in depleted if x.get("name"))
            if names:
                st.toast(f"在庫を更新しました（切れ: {names}）", icon="🥬")
    except Exception:
        st.error(fail_msg)
        return
    st.rerun()


def _attach_master_ids(plan):
    """正規化後も定番IDを残し、名前だけでも突き合わせる。"""
    for day in plan.get("days") or []:
        for key, _ in MEAL_CALENDAR_SLOTS:
            meal = day.get(key)
            if not isinstance(meal, dict) or meal.get("skipped"):
                continue
            mid = _meal_master_id(meal)
            if not mid:
                continue
            meal["master_id"] = mid
            found = find_master_by_id(mid)
            if found and found.get("set_part_ids"):
                meal["source"] = "breakfast_set"
                meal["calendar_only"] = True
                meal["set_parts"] = list(found.get("set_parts") or meal.get("set_parts") or [])
            elif found and is_calendar_only_master(found):
                meal["source"] = meal.get("source") or "quick_meal"
                meal["calendar_only"] = True
            else:
                meal["source"] = meal.get("source") or "master"
    return plan


def _calendar_day_index_from_text(text, days):
    req = str(text or "")
    match = re.search(r"(\d+)\s*日目", req)
    if match:
        return int(match.group(1)) - 1
    match = re.search(r"(20\d{2}-\d{2}-\d{2})", req)
    if match:
        target = match.group(1)
        for i, day in enumerate(days or []):
            if str(day.get("date") or "")[:10] == target:
                return i
    for i, day in enumerate(days or []):
        weekday = str(day.get("weekday") or "").strip()
        if weekday and f"{weekday}曜" in req:
            return i
    return None


def _looks_like_slot_revision(text):
    req = str(text or "")
    keys = (
        "変え",
        "変更",
        "別の",
        "他の",
        "替えて",
        "具材",
        "レシピ",
        "メニュー",
        "作り方",
        "味付け",
    )
    return any(key in req for key in keys)


def _calendar_plan_fingerprint(plan):
    rows = []
    for day in (plan or {}).get("days") or []:
        for key, _ in MEAL_CALENDAR_SLOTS:
            meal = day.get(key) or {}
            rows.append(
                (
                    str(day.get("date") or ""),
                    key,
                    str(meal.get("name") or "").strip(),
                    str(meal.get("note") or "").strip(),
                    tuple(
                        str(x).strip()
                        for x in (meal.get("uses_inventory") or [])
                        if str(x).strip()
                    ),
                    tuple(
                        str(x).strip()
                        for x in (meal.get("missing") or [])
                        if str(x).strip()
                    ),
                )
            )
    return rows


def revise_meal_calendar_from_masters(plan, request, extra_budget, inventory_df, schedule):
    """修正リクエストに合わせて、定番レシピの中から差し替える。"""
    req = str(request or "").strip()
    days = list((plan or {}).get("days") or [])
    slot = _calendar_slot_from_text(req)
    idx = _calendar_day_index_from_text(req, days)
    targeted = bool(days) and (idx is not None or slot or _looks_like_slot_revision(req))
    if targeted:
        if idx is None:
            search_slot = slot or "dinner"
            for i in range(len(days) - 1, -1, -1):
                meal = days[i].get(search_slot) or {}
                if not meal.get("skipped"):
                    idx = i
                    slot = search_slot
                    break
        if slot is None:
            slot = "dinner"
        if idx is None:
            idx = len(days) - 1 if days else -1
        if 0 <= idx < len(days):
            current = _meal_master_id(days[idx].get(slot) or {})
            used = [
                _meal_master_id(day.get(key) or {})
                for day in days
                for key, _ in MEAL_CALENDAR_SLOTS
                if _meal_master_id(day.get(key) or {})
            ]
            used_today = [
                _meal_master_id(days[idx].get(key) or {})
                for key, _ in MEAL_CALENDAR_SLOTS
                if _meal_master_id(days[idx].get(key) or {})
            ]
            used_today = [x for x in used_today if x and x != current]
            hist_proteins, hist_staples = _calendar_history_context()
            prev_proteins = list(hist_proteins)
            prev_staples = list(hist_staples)
            if idx > 0:
                day_proteins = []
                day_staples = []
                for key, _ in MEAL_CALENDAR_SLOTS:
                    mid_prev = _meal_master_id(days[idx - 1].get(key) or {})
                    found = find_master_by_id(mid_prev)
                    if not found:
                        continue
                    day_proteins.append(_master_protein_group(found))
                    day_staples.append(_master_staple_group(found))
                if day_proteins:
                    prev_proteins = day_proteins
                if day_staples:
                    prev_staples = day_staples
            exclude = [current] if current else None
            master, match = _calendar_pick_master(
                slot,
                [x for x in used if x != current],
                used_today,
                req,
                inventory_df,
                exclude_ids=exclude,
                prev_proteins=prev_proteins,
                prev_staples=prev_staples,
            )
            if not master:
                master, match = _calendar_pick_master(
                    slot,
                    [x for x in used if x != current],
                    used_today,
                    "",
                    inventory_df,
                    exclude_ids=exclude,
                    prev_proteins=prev_proteins,
                    prev_staples=prev_staples,
                )
            if master:
                days[idx][slot] = {
                    "name": master["name"],
                    "uses_inventory": match.get("uses_inventory")
                    or _calendar_uses_inventory(master, match),
                    "note": match.get("caption") or master.get("point") or req,
                    "master_id": master["id"],
                    "source": (
                        "breakfast_set"
                        if master.get("set_part_ids")
                        else (
                            "quick_meal"
                            if is_calendar_only_master(master)
                            else "master"
                        )
                    ),
                    "calendar_only": is_calendar_only_master(master)
                    or bool(master.get("set_part_ids")),
                    "missing": list(match.get("missing") or []),
                    "coverage": _inventory_coverage_ratio(match),
                    "set_parts": list(master.get("set_parts") or []),
                    "skipped": False,
                }
                extras = []
                seen = set()
                for day in days:
                    for key, _ in MEAL_CALENDAR_SLOTS:
                        meal = day.get(key) or {}
                        if meal.get("skipped"):
                            continue
                        mid = meal.get("master_id")
                        master_row = find_master_by_id(mid)
                        if not master_row:
                            continue
                        match_row = match_master_against_inventory(
                            master_row, inventory_df
                        )
                        for miss in match_row.get("missing") or []:
                            _calendar_append_extra(extras, seen, master_row, miss)
                plan = dict(plan)
                plan["days"] = days
                plan["extra_ingredients"] = extras
                plan["summary"] = (
                    f"{idx + 1}日目の{dict(MEAL_CALENDAR_SLOTS).get(slot, slot)}を"
                    f"「{master['name']}」に差し替えました。"
                )
                return _attach_calendar_costs(
                    _attach_master_ids(
                        normalize_meal_calendar(plan, schedule, extra_budget)
                    )
                )
    return build_meal_calendar_from_masters(
        schedule, extra_budget, inventory_df, free_request=req
    )


def _finalize_revised_calendar(original, revised, schedule, extra_budget, request=""):
    updated = dict(revised or {})
    extras = list(updated.get("extra_ingredients") or [])
    seen = set()
    for item in extras:
        name = item.get("name") if isinstance(item, dict) else str(item or "")
        key = str(name or "").strip()
        if key:
            seen.add(key)
    for day in updated.get("days") or []:
        for slot, _ in MEAL_CALENDAR_SLOTS:
            meal = day.get(slot) or {}
            if meal.get("skipped"):
                continue
            mid = meal.get("master_id")
            master_row = find_master_by_id(mid) if mid else None
            for miss in meal.get("missing") or []:
                name = str(miss or "").strip()
                if not name or name in seen:
                    continue
                if master_row:
                    _calendar_append_extra(extras, seen, master_row, name)
                else:
                    seen.add(name)
                    extras.append(
                        {
                            "name": name,
                            "quantity": 1,
                            "unit": "個",
                            "category": "",
                            "estimated_price": int(
                                estimate_ingredient_price(name, 1, "個") or 0
                            ),
                        }
                    )
    updated["extra_ingredients"] = extras
    if request and not updated.get("free_request"):
        updated["free_request"] = request
    budget = extra_budget if extra_budget is not None else updated.get("budget") or 0
    return _attach_calendar_costs(
        _attach_master_ids(normalize_meal_calendar(updated, schedule, budget))
    )


def _commit_calendar_revision(plan, request, extra_budget, start, end):
    """変更リクエストをGemini（なければ定番差し替え）で反映し、画面を再描画する。"""
    req = str(request or "").strip()
    if not req:
        st.warning("修正リクエストを入力してください。")
        return
    fail_msg = CALENDAR_REVISION_FAIL_MSG
    schedule = get_calendar_schedule(start, end)
    inventory_df = get_inventory()
    budget = (plan or {}).get("budget") or extra_budget
    api_key = get_gemini_api_key(st.session_state.get("gemini_key") or "")
    before = _calendar_plan_fingerprint(plan)
    updated = None
    try:
        if api_key:
            updated = revise_meal_calendar_with_ai(
                plan,
                req,
                api_key,
                extra_budget=budget,
                inventory_df=inventory_df,
                schedule=schedule,
            )
            updated = _finalize_revised_calendar(
                plan, updated, schedule, budget, req
            )
            if _calendar_plan_fingerprint(updated) == before:
                master_try = revise_meal_calendar_from_masters(
                    plan, req, budget, inventory_df, schedule
                )
                if _calendar_plan_fingerprint(master_try) != before:
                    updated = master_try
        else:
            updated = revise_meal_calendar_from_masters(
                plan, req, budget, inventory_df, schedule
            )
            if _calendar_plan_fingerprint(updated) == before:
                st.error(GEMINI_KEY_MISSING_MSG)
                return
        if not updated or not (updated.get("days") or []):
            st.error(fail_msg)
            return
        if _calendar_plan_fingerprint(updated) == before:
            st.error(fail_msg)
            return
        persist_meal_calendar_plan(updated)
        st.session_state["cal_revision_flash"] = "ok"
        st.toast("献立を更新しました！")
    except ApiQuotaExceeded:
        return
    except Exception:
        st.error(fail_msg)
        return
    st.rerun()


def render_meal_calendar_panel():
    """在庫照合つき定番レシピで組む自動献立カレンダー"""
    st.header("📅 自動献立カレンダー")
    st.caption(
        "開始日と終了日を選び、登録済みの定番レシピから朝・昼・晩の献立を組み立てます。"
        "在庫で作れる料理を優先し、足りない食材だけ買い足しリストに出します。"
        "前日と主食材・主食が重ならないようずらし、"
        "朝食は主食・主菜・副菜を在庫から組み合わせたセットにし、"
        "在庫カバー率が70%以上なら不足食材つきでも提案します。"
        "各献立の金額は、いまの在庫で足りない食材（買い足し）だけの概算です。"
    )
    try:
        share_status = group_calendar_share_status()
    except Exception:
        share_status = {
            "allowed": False,
            "member_count": 0,
            "reason": "",
        }
    can_share = bool(share_status.get("allowed"))
    if can_share:
        if "meal_calendar_shared" not in st.session_state:
            st.session_state["meal_calendar_shared"] = bool(
                st.session_state.get("_cal_saved_shared")
            )
        shared_now = st.checkbox(
            "この献立をグループで共有する",
            key="meal_calendar_shared",
            help="家族みんなの画面に同じカレンダーが出ます。共有中の献立は栄養診断と食のMBTIにも使います。",
        )
        st.caption(
            "任意の共有です。のちの有料プランでは、グループ全員が有料のときだけ共有できます。"
            "共有すると家族の栄養診断・食のMBTIの判定にも使います。"
        )
        if bool(shared_now) != bool(st.session_state.get("_cal_saved_shared")):
            persist_meal_calendar_plan(
                st.session_state.get("meal_calendar_plan"),
                shared=bool(shared_now),
            )
    else:
        if st.session_state.get("meal_calendar_shared") or st.session_state.get(
            "_cal_saved_shared"
        ):
            persist_meal_calendar_plan(
                st.session_state.get("meal_calendar_plan"),
                shared=False,
            )
        st.session_state["meal_calendar_shared"] = False
        if share_status.get("reason"):
            st.caption(share_status["reason"])
        else:
            st.caption("家族をグループに招待すると、献立カレンダーを任意で共有できます。")

    ensure_calendar_date_state()
    c1, c2, c3 = st.columns(3)
    with c1:
        st.date_input(
            "開始日",
            key="cal_start_date",
            help="献立の最初の日です。",
        )
    with c2:
        st.date_input(
            "終了日",
            key="cal_end_date",
            help="献立の最後の日です。開始日より前を選ぶと、自動で入れ替えます。",
        )
    with c3:
        extra_budget = st.number_input(
            "使える追加予算（円）",
            min_value=0,
            value=2000,
            step=100,
            key="cal_extra_budget",
        )
    raw_start, raw_end = read_calendar_date_selection()
    start, end = resolve_calendar_date_range()
    span = (end - start).days + 1
    if raw_end != end or raw_start != start:
        st.warning(
            f"対象期間は最大5日です。"
            f"{start.strftime('%Y/%m/%d')} から {end.strftime('%Y/%m/%d')} までを対象にします。"
        )
    st.caption(
        f"選択中: {start.strftime('%Y/%m/%d')} 〜 {end.strftime('%Y/%m/%d')}（{span}日間）"
    )

    st.subheader("日ごとの食事枠")
    st.caption(
        "朝・昼・晩のチェックと、枠ごとのジャンル・気分・リクエストで献立を組みます。"
        "カレンダー全体へのジャンル指定はありません。"
    )
    for i, d in enumerate(iter_calendar_dates(start, end)):
        iso = d.strftime("%Y-%m-%d")
        with st.container(border=True):
            st.markdown(
                f"**{i + 1}日目　{d.strftime('%Y/%m/%d')}（{WEEKDAY_JA[d.weekday()]}）**"
            )
            dc1, dc2, dc3 = st.columns(3)
            breakfast_on = dc1.checkbox("朝", value=True, key=f"cal_slot_{iso}_breakfast")
            lunch_on = dc2.checkbox("昼", value=True, key=f"cal_slot_{iso}_lunch")
            dinner_on = dc3.checkbox("晩", value=True, key=f"cal_slot_{iso}_dinner")
            st.text_input(
                "この日全体のリクエスト（任意）",
                key=f"cal_day_req_{iso}",
                placeholder="例: 昼は外食 / 夜は早めに",
            )
            slot_on = {
                "breakfast": breakfast_on,
                "lunch": lunch_on,
                "dinner": dinner_on,
            }
            for key, label in MEAL_CALENDAR_SLOTS:
                if not slot_on.get(key):
                    continue
                with st.expander(f"{label}のジャンル・気分", expanded=False):
                    render_calendar_slot_pref_controls(iso, key)

    if st.button("献立を自動生成", type="primary", key="cal_generate"):
        schedule = get_calendar_schedule(start, end)
        if not any(day.get("meals") for day in schedule):
            st.warning("少なくとも1つの食事枠（朝食・昼食・夕食）を選んでください。")
        else:
            df_inv = get_inventory()
            plan = build_meal_calendar_from_masters(
                schedule, extra_budget, df_inv, free_request=""
            )
            persist_meal_calendar_plan(plan)
            st.rerun()

    plan = st.session_state.get("meal_calendar_plan")
    if not plan:
        st.info("期間と追加予算を決めて「献立を自動生成」を押してください。")
        return

    if st.session_state.pop("cal_revision_flash", None) == "ok":
        st.success("献立を更新しました！")
    if plan.get("summary"):
        st.info(plan["summary"])
    if plan.get("combination_reason"):
        st.caption("組み合わせ: " + str(plan.get("combination_reason")))
    if plan.get("free_request"):
        st.caption("反映したリクエスト: " + plan["free_request"])
    plan = _attach_calendar_costs(plan)
    extra_total = int(plan.get("extra_total") or 0)
    budget = int(plan.get("budget") or extra_budget)
    period_cost = int(plan.get("estimated_cost") or extra_total or 0)
    t1, t2 = st.columns(2)
    t1.metric("この期間の買い足し目安", f"約{period_cost:,}円" if period_cost else "なし")
    t2.metric("指定した追加予算", f"¥{budget:,}")
    st.caption(
        "表示している金額は、いまの在庫で足りない食材だけの概算です。"
        "すでに冷蔵庫にあるものは含みません。"
    )
    if extra_total > budget:
        st.warning("買い足し合計が指定予算を超えています。期間やリクエストを変えて再生成してください。")

    day_cards = plan.get("days") or []
    if day_cards:
        st.subheader("献立カレンダー")
        for i in range(0, len(day_cards), 3):
            cols = st.columns(min(3, len(day_cards) - i))
            for col, day in zip(cols, day_cards[i : i + 3]):
                with col:
                    with st.container(border=True):
                        label = day.get("day_label") or ""
                        head = f"{label} " if label else ""
                        st.markdown(f"**{head}{day.get('date')}（{day.get('weekday')}）**")
                        day_cost = day.get("estimated_cost")
                        if day_cost in (None, ""):
                            day_cost = sum(
                                int((day.get(k) or {}).get("estimated_cost") or 0)
                                for k, _ in MEAL_CALENDAR_SLOTS
                                if not (day.get(k) or {}).get("skipped")
                            )
                        st.markdown(format_meal_cost_label(day_cost, "この日の買い足し"))
                        for key, label in MEAL_CALENDAR_SLOTS:
                            meal = day.get(key) or {}
                            if meal.get("skipped"):
                                st.caption(f"{label}: 予定なし")
                                continue
                            st.markdown(f"**{label}** {meal.get('name') or '未設定'}")
                            st.markdown(
                                format_meal_cost_label(
                                    meal.get("estimated_cost")
                                    if meal.get("estimated_cost") not in (None, "")
                                    else _meal_grocery_cost(meal)
                                )
                            )
                            eaten_key = f"cal_eaten_{day.get('date')}_{key}"
                            if meal.get("eaten"):
                                st.success("食べた記録済み（栄養に反映済み）")
                                cook_fb = meal.get("cook_feedback") or {}
                                if cook_fb.get("skipped"):
                                    st.caption("調理後の評価はスキップ済み")
                                elif cook_fb.get("portion") or cook_fb.get("difficulty"):
                                    bits = [
                                        x
                                        for x in (
                                            cook_fb.get("difficulty"),
                                            cook_fb.get("portion"),
                                            cook_fb.get("taste_intensity"),
                                        )
                                        if x
                                    ]
                                    extra = f"（{' / '.join(bits)}）" if bits else ""
                                    st.caption(f"調理後の評価を保存済み{extra}")
                                else:
                                    with st.expander("📝 調理後の評価", expanded=True):
                                        saved = render_cook_feedback_form(
                                            f"cal_fb_{day.get('date')}_{key}",
                                            meal.get("name") or "献立",
                                            master_id=_meal_master_id(meal),
                                            cooking_log_id=_latest_cook_log_id(
                                                _meal_master_id(meal),
                                                meal.get("name") or "",
                                            ),
                                        )
                                        if saved:
                                            meal["cook_feedback"] = saved
                                            persist_meal_calendar_plan(plan)
                                            st.success("評価を保存しました。")
                                            st.rerun()
                                        if st.button(
                                            "今は評価しない",
                                            key=f"cal_fb_skip_{day.get('date')}_{key}",
                                        ):
                                            meal["cook_feedback"] = {"skipped": True}
                                            persist_meal_calendar_plan(plan)
                                            _skip_matching_cook_evaluation(
                                                master_id=_meal_master_id(meal),
                                                recipe_name=meal.get("name") or "",
                                            )
                                            st.rerun()
                            else:
                                share_key = f"cal_{day.get('date')}_{key}"
                                render_meal_share_picker(share_key)
                                if st.button(
                                    "🍳 調理完了（食べた！）",
                                    type="primary",
                                    key=eaten_key,
                                ):
                                    _commit_calendar_meal_eaten(
                                        plan, day, key, meal, share_key=share_key
                                    )
                            if meal.get("source") == "breakfast_set" or meal.get("set_parts"):
                                st.caption("朝食セット（主食・主菜・副菜）")
                                parts = meal.get("set_parts") or []
                                if parts:
                                    labels = {
                                        "staple": "主食",
                                        "main": "主菜",
                                        "side": "副菜",
                                    }
                                    bits = [
                                        f"{labels.get(p.get('slot'), '')} {p.get('name')}"
                                        for p in parts
                                        if p.get("name")
                                    ]
                                    if bits:
                                        st.caption(" ／ ".join(bits))
                            elif meal.get("calendar_only") or meal.get("source") == "quick_meal":
                                st.caption("朝食・軽食（カレンダー専用）")
                            elif meal.get("source") == "ai":
                                st.caption("AIが更新した献立")
                            elif meal.get("source") == "master" or meal.get("master_id"):
                                st.caption("📖 定番レシピ")
                            uses = meal.get("uses_inventory") or []
                            if uses:
                                st.caption("在庫: " + "、".join(uses))
                            coverage = meal.get("coverage")
                            try:
                                coverage = float(coverage)
                            except (TypeError, ValueError):
                                coverage = None
                            if coverage is not None:
                                st.caption(f"在庫カバー率 {int(round(coverage * 100))}%")
                            missing = [
                                str(x).strip()
                                for x in (meal.get("missing") or [])
                                if str(x).strip()
                            ]
                            if missing:
                                st.warning(
                                    "あと " + " と ".join(missing) + " があれば作れます"
                                )
                                if st.button(
                                    "買い物リストに追加する",
                                    key=f"cal_shop_{day.get('date')}_{key}",
                                ):
                                    added = add_missing_ingredients_to_shopping(
                                        missing,
                                        added_reason="献立カレンダー",
                                    )
                                    if added:
                                        st.success(
                                            f"{added}件を買い物リストに追加しました。"
                                        )
                                    else:
                                        st.info(
                                            "すでにリストにあるか、追加できる食材がありませんでした。"
                                        )
                            elif meal.get("note"):
                                st.caption(meal["note"])
                            mid = _meal_master_id(meal)
                            if mid and st.button(
                                "レシピを見る",
                                key=f"cal_open_{day.get('date')}_{key}",
                            ):
                                st.session_state["selected_master_id"] = mid
                                stay_on_recipe_screen(RECIPE_SUB_MASTER)
                                st.rerun()
                            pref = _calendar_slot_pref_text(day.get("date"), key)
                            if pref:
                                st.caption("この枠の希望: " + pref)
                            change_key = f"cal_req_{day.get('date')}_{key}"
                            st.text_input(
                                "この献立へのリクエスト",
                                key=change_key,
                                placeholder="例: 他のメニューに変えて / 具材をきのこ多めに",
                                label_visibility="collapsed",
                            )
                            req_cols = st.columns(2)
                            with req_cols[0]:
                                menu_clicked = st.button(
                                    "メニュー変更",
                                    key=f"cal_menu_{day.get('date')}_{key}",
                                )
                            with req_cols[1]:
                                recipe_clicked = st.button(
                                    "レシピ変更",
                                    key=f"cal_recipe_{day.get('date')}_{key}",
                                )
                            if menu_clicked or recipe_clicked:
                                typed = (
                                    st.session_state.get(change_key) or ""
                                ).strip()
                                if menu_clicked:
                                    intent = typed or pref or "他のメニューに変えて"
                                    kind = "メニュー"
                                else:
                                    intent = typed or pref or "具材や作り方・味付けを変えて"
                                    kind = "レシピ内容"
                                if pref and pref not in intent:
                                    intent = f"{intent} / {pref}"
                                request = (
                                    f"{day.get('day_label') or ''}（{day.get('date')}）の"
                                    f"{label}（現在の献立: {meal.get('name')}）の"
                                    f"{kind}を変更してください。リクエスト: {intent}"
                                )
                                _commit_calendar_revision(
                                    plan, request, extra_budget, start, end
                                )

    st.divider()
    st.subheader("献立の修正リクエスト")
    st.caption(
        "メニューの変更や具材・作り方の変更を書いて送信すると、AIが該当枠の献立を更新します。"
    )
    st.text_area(
        "直したい点を書いてください",
        key="cal_revision_text",
        height=80,
        placeholder="例: 2日目の夕食を魚料理に変えて / 他のメニューに変えて / 具材をきのこ多めに",
    )
    if st.button("この内容で献立を組み直す", key="cal_revise_btn"):
        req = (st.session_state.get("cal_revision_text") or "").strip()
        _commit_calendar_revision(plan, req, extra_budget, start, end)

    extras = plan.get("extra_ingredients") or []
    st.subheader("不足している買い足し食材")
    if not extras:
        st.success("追加の買い足しは不要です。在庫だけで組めました。")
        return
    for item in extras:
        st.write(
            f"- **{item['name']}** {format_qty(item.get('quantity'))} {item.get('unit') or ''} "
            f"（カテゴリ: {item.get('category') or '未分類'}／概算 ¥{int(item.get('estimated_price') or 0):,}）"
        )
    if st.button("🛒 買い足し食材を買い物リストへ一括追加", type="primary", key="cal_add_shop"):
        added = 0
        for item in extras:
            if add_shopping_item(
                item["name"],
                category=item.get("category") or "加工食品・その他",
                added_reason="献立カレンダー",
                quantity=item.get("quantity") or 1,
                unit=item.get("unit") or "個",
            ):
                added += 1
        if added:
            st.success(f"{added}件を買い物リストに追加しました。")
        else:
            st.info("すでにリストにあるか、追加できる食材がありませんでした。")


def format_duration_label(sec):
    sec = max(0, int(round(float(sec))))
    minutes, seconds = divmod(sec, 60)
    if minutes and seconds:
        return f"{minutes}分{seconds}秒"
    if minutes:
        return f"{minutes}分"
    return f"{seconds}秒"


def parse_jp_duration_seconds(text):
    """『3分タイマー』『1分30秒測って』などから秒数を取り出す"""
    t = re.sub(r"[\s　]", "", str(text or ""))
    t = t.replace("分間", "分")
    m = re.search(r"(\d+(?:\.\d+)?)分(\d+(?:\.\d+)?)秒", t)
    if m:
        return int(round(float(m.group(1)) * 60 + float(m.group(2))))
    m = re.search(r"(\d+(?:\.\d+)?)分", t)
    if m:
        return int(round(float(m.group(1)) * 60))
    m = re.search(r"(\d+(?:\.\d+)?)秒", t)
    if m:
        return int(round(float(m.group(1))))
    return None


def _step_texts(steps):
    out = []
    for item in steps or []:
        if isinstance(item, dict):
            text = str(item.get("text") or "").strip()
        else:
            text = str(item).strip()
        if text:
            out.append(text)
    return out or ["手順が登録されていません"]


_COMPONENT_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "st_components")
cooking_assistant_component = components.declare_component(
    "cooking_assistant",
    path=os.path.join(_COMPONENT_ROOT, "cooking_assistant"),
)


def consume_component_event(event, ts_key):
    """コンポーネントからの新規イベントだけを取り出す（同じ ts の再処理を防ぐ）"""
    if not event:
        return None
    if isinstance(event, str):
        event = {"text": event, "ts": None}
    if not isinstance(event, dict):
        return None
    ts = event.get("ts")
    if ts is not None and ts == st.session_state.get(ts_key):
        return None
    if ts is not None:
        st.session_state[ts_key] = ts
    return event

def apply_cooking_ai_question(question, recipe, step=None, scale=None, state_prefix=""):
    step_key = f"{state_prefix}cook_step"
    scale_key = f"{state_prefix}cook_scale"
    q_key = f"{state_prefix}cook_ai_question"
    a_key = f"{state_prefix}cook_ai_answer"
    speak_key = f"{state_prefix}cook_ai_speak_id"
    err_key = f"{state_prefix}cook_ai_error"
    if step is not None:
        try:
            st.session_state[step_key] = int(step)
        except Exception:
            pass
    if scale is not None:
        try:
            st.session_state[scale_key] = float(scale)
        except Exception:
            pass
    question = (question or "").strip()
    if not question:
        return
    q_sig = _ai_signature("cook_q", question, recipe.get("recipe_name"), step, scale)
    q_sig_key = f"{state_prefix}cook_ai_q_sig"
    if st.session_state.get(q_sig_key) == q_sig and st.session_state.get(a_key):
        return
    st.session_state[q_key] = question
    if not st.session_state.get("gemini_key"):
        st.session_state[a_key] = GEMINI_KEY_MISSING_MSG
        st.session_state[speak_key] = str(uuid.uuid4())
        return
    try:
        with ai_spinner("調理中の質問にAIが回答中..."):
            st.session_state[a_key] = ask_cooking_question_with_ai(
                question, recipe, st.session_state["gemini_key"]
            )
        st.session_state[speak_key] = str(uuid.uuid4())
        st.session_state[q_sig_key] = q_sig
        st.session_state.pop(err_key, None)
    except ApiQuotaExceeded as e:
        st.session_state[a_key] = str(e)
        st.session_state[speak_key] = str(uuid.uuid4())
        st.session_state.pop(err_key, None)
    except Exception:
        st.error(AI_GENERIC_ERROR)
        st.session_state[a_key] = "すみません、今は質問に答えられませんでした。"
        st.session_state[speak_key] = str(uuid.uuid4())
        st.session_state.pop(err_key, None)


def collect_recipe_steps(recipe):
    """タイマー検出用の手順。定番は recipe.steps と dishes[].steps の両方を持つ。"""
    if not isinstance(recipe, dict):
        return []
    steps = list(recipe.get("steps") or [])
    if steps:
        return steps
    collected = []
    for dish in recipe.get("dishes") or []:
        if isinstance(dish, dict):
            collected.extend(dish.get("steps") or [])
    return collected


def render_cooking_timer_question_panel(
    recipe,
    *,
    state_prefix="",
    q_input_key="cook_q_text",
    q_btn_key="cook_q_btn",
    timer_btn_key_prefix="step_timer_btn",
    expanded=False,
):
    """作り方のAI質問。タイマーUIは置かない。"""
    del timer_btn_key_prefix
    q_sess = f"{state_prefix}cook_ai_question"
    a_sess = f"{state_prefix}cook_ai_answer"
    with st.expander("❓ 作り方の質問", expanded=expanded):
        if st.session_state.get(q_sess) and st.session_state.get(a_sess):
            st.info(
                f"❓ {st.session_state[q_sess]}\n\n"
                f"**AI:** {st.session_state[a_sess]}"
            )
        fallback_q = st.text_input(
            "❓ AIに質問",
            placeholder="例: しょうゆの量は？ / 代用できる食材は？",
            key=q_input_key,
        )
        if st.button("質問する", key=q_btn_key):
            if not (fallback_q or "").strip():
                st.warning("質問を入力してください。")
            else:
                apply_cooking_ai_question(
                    fallback_q, recipe, state_prefix=state_prefix
                )
                st.rerun()


_USER_SCOPED_SESSION_KEYS = (
    "recipe_result",
    "nutrition_result",
    "meal_calendar_plan",
    "meal_calendar_shared",
    "calendar_loaded_for",
    "_cal_sync_token",
    "_cal_saved_shared",
    "_cal_local_dirty",
    "_household_db_sig",
    "cal_revision_flash",
    "recipe_revision_flash",
    "parsed_items",
    "nutrition_priority_ingredients",
    "nutrition_handoff",
    "nutrition_shop_just_added",
    "nutrition_shop_flash",
    "rescue_recipe_ready",
    "nutrient_boost_recipe",
    "recipe_opened_from_history",
    "editing_inventory_key",
    "shop_edit_id",
    "detected_cat",
    "cook_step",
    "cook_scale",
    "cook_ai_question",
    "cook_ai_answer",
    "cook_ai_error",
    "boost_cook_step",
    "boost_cook_scale",
    "boost_cook_ai_question",
    "boost_cook_ai_answer",
    "boost_cook_ai_error",
    "pending_recipe_free_request",
    "recipe_free_request",
    "profile_loaded_for",
    "bulk_voice_text",
    "inv_price_hint",
    "inv_audio_digest",
    "recipe_feedback",
    "last_servings",
    "master_gallery_q",
    "taste_profile",
    "priority_consume_names",
    "diet_restrictions",
    "health_styles",
    "life_stage_needs",
    "pet_share",
    "household_ng",
    "household_custom",
    "extra_owned_seasonings",
    "selected_master_id",
    "user_identity",
    "auth_is_anonymous",
    FEATURED_PAGE_KEY,
    "master_favorite_ids",
    "master_favorite_flash",
    "pending_master_feedback",
    "group_invite_token",
    "group_invite_expires",
    "group_invite_name",
    "recipe_sub_nav",
    "recipe_illustration",
    "recipe_illustration__sig",
    "recipe_illustration__err",
    "_unit_price_samples",
    "boost_illustration",
    "boost_illustration__sig",
    "boost_illustration__err",
    "recipe_result__sig",
    "nutrition_result__sig",
    "meal_calendar_plan__sig",
    "parsed_items__sig",
    "nutrient_boost_recipe__sig",
    "cook_ai_q_sig",
    "boost_cook_ai_q_sig",
)


def _reset_user_scoped_session():
    for key in _USER_SCOPED_SESSION_KEYS:
        st.session_state.pop(key, None)
    for key in list(st.session_state.keys()):
        text = str(key)
        if (
            text.startswith("master_people_")
            or text.startswith("master_heart_")
            or text.startswith("cook_master_")
            or text.startswith("share_")
            or (text.startswith("master_") and "_cook_" in text)
        ):
            st.session_state.pop(key, None)
    st.session_state["allergies"] = ""
    st.session_state["meal_styles"] = []
    st.session_state["diet_restrictions"] = []
    st.session_state["health_styles"] = []
    st.session_state["life_stage_needs"] = []
    st.session_state["pet_share"] = []
    st.session_state["household_ng"] = []
    st.session_state["household_custom"] = []
    st.session_state.pop("_hh_custom_keys_migrated", None)
    st.session_state.pop("_hh_custom_keys_migrated_v3", None)
    st.session_state.pop("_hh_ng_keys_migrated_v4", None)
    for key in list(st.session_state.keys()):
        text = str(key)
        if text.startswith("hh_ng_") or text.startswith("hh_custom_"):
            st.session_state.pop(key, None)
    st.session_state["owned_seasonings"] = list(DEFAULT_OWNED_SEASONINGS)
    st.session_state["monthly_food_budget"] = DEFAULT_MONTHLY_FOOD_BUDGET
    st.session_state["meal_calendar_shared"] = False
    st.session_state.pop("calendar_loaded_for", None)
    st.session_state.pop("_cal_sync_token", None)
    st.session_state.pop("_cal_saved_shared", None)
    st.session_state.pop("_cal_local_dirty", None)
    st.session_state.pop("_household_db_sig", None)
    st.session_state["user_gender"] = DEFAULT_PROFILE_GENDER
    st.session_state["user_age_group"] = DEFAULT_PROFILE_AGE_GROUP
    st.session_state["user_activity_level"] = DEFAULT_PROFILE_ACTIVITY
    st.session_state["cooking_skill"] = "普通"
    st.session_state["daily_calorie_limit"] = 0
    st.session_state["recipe_feedback"] = []
    st.session_state["taste_profile"] = _kitchen_assist.empty_taste_profile()
    st.session_state["priority_consume_names"] = []
    for name in STAPLE_SEASONING_KEYS + OPTIONAL_SEASONING_KEYS:
        st.session_state.pop(f"seasoning_flag_{name}", None)
    st.session_state.pop("extra_owned_seasonings", None)
    st.session_state.pop("_migrated_sauce_extras", None)


def render_admin_control_panel():
    """管理者だけに出すホスト用コントロール。一般ユーザーの描画経路には置かない。"""
    st.subheader("👑 管理者コントロールパネル")
    if "admin_maintenance_toggle" not in st.session_state:
        st.session_state["admin_maintenance_toggle"] = is_maintenance_mode()
    new_maint = st.checkbox(
        "緊急メンテナンスモード",
        key="admin_maintenance_toggle",
        help="オンにすると、管理者以外はアプリを使えなくなります。",
    )
    if new_maint != is_maintenance_mode():
        set_maintenance_mode(new_maint)
        st.rerun()
    st.caption("現在: " + ("メンテナンス中" if is_maintenance_mode() else "公開中"))

    expire_at = get_demo_expiration_datetime()
    if "admin_demo_expire_date" not in st.session_state:
        st.session_state["admin_demo_expire_date"] = expire_at.date()
    new_expire = st.date_input(
        "デモ利用期限",
        key="admin_demo_expire_date",
        help="指定日の 23:59:59 まで利用できます。",
    )
    if st.button("デモ利用期限を保存", key="admin_save_expire"):
        set_demo_expiration_date(new_expire)
        st.success(f"デモ利用期限を {new_expire.isoformat()} 23:59:59 に更新しました。")
        st.rerun()
    st.caption(f"既定値: {DEMO_EXPIRATION_DATE} ／ 現在の期限: {get_demo_expiration_datetime()}")

    st.markdown("##### ユーザー＆データ管理")
    users = list_all_users()
    if not users:
        st.info("登録ユーザーはいません。")
    else:
        st.dataframe(
            pd.DataFrame(users).rename(
                columns={
                    "id": "ID",
                    "username": "ユーザー名",
                    "created_at": "登録日時",
                    "is_anonymous": "ゲスト",
                    "inventory_count": "在庫",
                    "recipe_count": "レシピ",
                    "shopping_count": "買い物",
                }
            ),
            use_container_width=True,
            hide_index=True,
        )
        options = {f"{u['id']}: {u['username']}": u["id"] for u in users}
        selected_label = st.selectbox(
            "削除するユーザー",
            list(options.keys()),
            key="admin_delete_user_select",
        )
        current_uid = st.session_state.get("auth_user_id")
        confirm = st.checkbox(
            "このユーザーの在庫・レシピ・買い物・履歴をすべて削除することを確認しました。この操作は取り消せません。",
            key="admin_delete_user_confirm",
        )
        if st.button("このユーザーのデータを削除する", type="primary", key="admin_delete_user_btn"):
            target_uid = options[selected_label]
            if current_uid is not None and int(target_uid) == int(current_uid):
                st.error("ログイン中の自分自身は削除できません。")
            elif not confirm:
                st.error("先に確認チェックを入れてください。")
            else:
                delete_user_and_data(target_uid)
                st.success("ユーザーと関連データを削除しました。")
                st.rerun()

    st.markdown("##### DBバックアップ")
    db_path = get_db_path()
    if os.path.isfile(db_path):
        st.download_button(
            "inventory.db をダウンロード",
            data=export_sqlite_bytes(),
            file_name="inventory.db",
            mime="application/x-sqlite3",
            key="admin_db_download",
        )
        st.caption(db_path)
    else:
        st.warning("inventory.db が見つかりません。")


def _apply_logged_in_profile():
    uid = st.session_state.get("auth_user_id")
    if not uid:
        return
    if st.session_state.get("profile_loaded_for") == uid:
        return
    profile = load_user_profile()
    gender = profile.get("gender") or ""
    age_group = profile.get("age_group") or ""
    activity = profile.get("activity_level") or ""
    st.session_state["user_gender"] = gender if gender in GENDER_OPTIONS else DEFAULT_PROFILE_GENDER
    st.session_state["user_age_group"] = (
        age_group if age_group in AGE_GROUP_OPTIONS else DEFAULT_PROFILE_AGE_GROUP
    )
    st.session_state["user_activity_level"] = (
        activity if activity in ACTIVITY_LEVEL_OPTIONS else DEFAULT_PROFILE_ACTIVITY
    )
    skill = profile.get("cooking_skill") or "普通"
    st.session_state["cooking_skill"] = skill if skill in COOKING_SKILL_OPTIONS else "普通"
    limit = profile.get("daily_calorie_limit")
    try:
        st.session_state["daily_calorie_limit"] = int(limit) if limit else 0
    except (TypeError, ValueError):
        st.session_state["daily_calorie_limit"] = 0
    st.session_state["calorie_target_is_manual"] = bool(
        profile.get("calorie_target_is_manual")
    )
    st.session_state["recipe_feedback"] = list(profile.get("recipe_feedback") or [])
    people_n = profile.get("last_servings")
    try:
        people_n = int(people_n)
    except (TypeError, ValueError):
        people_n = MASTER_DEFAULT_SERVINGS
    if people_n not in MASTER_SERVING_CHOICES:
        people_n = MASTER_DEFAULT_SERVINGS
    st.session_state["last_servings"] = people_n
    people_label = f"{people_n}人分"
    if people_label in SERVINGS_OPTIONS:
        st.session_state["recipe_servings"] = people_label
        st.session_state["servings"] = people_label
    diet_early = profile.get("diet_prefs") or {}
    if not isinstance(diet_early, dict):
        diet_early = {}
    st.session_state["taste_profile"] = _kitchen_assist.normalize_taste_profile(
        diet_early.get("taste_profile")
    )
    st.session_state["priority_consume_names"] = [
        str(x) for x in (diet_early.get("priority_consume_names") or []) if str(x).strip()
    ]
    owned = profile.get("owned_seasonings")
    if owned is None:
        owned = list(DEFAULT_OWNED_SEASONINGS)
    owned = normalize_owned_seasonings(owned)
    st.session_state["owned_seasonings"] = owned
    owned_set = set(owned)
    for name in STAPLE_SEASONING_KEYS:
        st.session_state[f"seasoning_flag_{name}"] = name in owned_set
    st.session_state.pop("extra_owned_seasonings", None)
    diet = profile.get("diet_prefs") or {}
    if isinstance(diet, dict) and diet:
        st.session_state["allergies"] = diet.get("allergies") or ""
        st.session_state["diet_restrictions"] = [
            x for x in (diet.get("diet_restrictions") or []) if x in DIET_RESTRICTION_OPTIONS
        ]
        health = []
        for item in diet.get("health_styles") or diet.get("meal_styles") or []:
            mapped = MEAL_STYLE_TO_HEALTH_STYLE.get(item, item)
            if mapped in HEALTH_STYLE_OPTIONS and mapped not in health:
                health.append(mapped)
        st.session_state["health_styles"] = health
        st.session_state["life_stage_needs"] = []
        st.session_state["pet_share"] = []
        saved_ng = normalize_household_ng_labels(diet.get("household_ng") or [])
        saved_custom = normalize_household_custom_labels(diet.get("household_custom") or [])
        st.session_state["household_ng"] = saved_ng or migrate_household_ng_from_legacy()
        st.session_state["household_custom"] = saved_custom or migrate_household_custom_from_legacy()
        for item in HOUSEHOLD_NG_OPTIONS:
            st.session_state[household_flag_key("ng", item)] = item in st.session_state["household_ng"]
        for item in HOUSEHOLD_CUSTOM_OPTIONS:
            st.session_state[household_flag_key("custom", item)] = (
                item in st.session_state["household_custom"]
            )
        try:
            st.session_state["monthly_food_budget"] = int(
                diet.get("monthly_food_budget") or DEFAULT_MONTHLY_FOOD_BUDGET
            )
        except (TypeError, ValueError):
            st.session_state["monthly_food_budget"] = DEFAULT_MONTHLY_FOOD_BUDGET
        sync_household_prefs()
    try:
        apply_household_prefs_to_session(load_household_prefs())
        sync_household_prefs()
    except Exception:
        pass
    st.session_state["profile_loaded_for"] = uid
    hydrate_meal_calendar_from_db()


# --------------------------------------------------
# 4. サイドバー
# --------------------------------------------------
_configured_key, _configured_source = get_configured_gemini_key()
if _configured_key:
    st.session_state["gemini_key"] = _configured_key
    st.session_state["gemini_key_source"] = _configured_source
else:
    st.sidebar.title("⚙️ 設定")
    api_key_input = st.sidebar.text_input(
        "Gemini API Key",
        type="password",
        key="gemini_key_manual_input",
    )
    st.session_state["gemini_key"] = get_gemini_api_key(api_key_input)
    st.session_state["gemini_key_source"] = "manual" if st.session_state["gemini_key"] else "none"
    st.sidebar.divider()
st.sidebar.header("👤 ユーザー認証")
_identity = st.session_state.get("user_identity") or {}
_is_guest = bool(st.session_state.get("auth_is_anonymous")) and not st.session_state.get("is_admin")
if st.session_state.get("is_admin"):
    st.sidebar.success(
        f"ログイン中: {st.session_state.get('auth_username') or ''}（管理者）"
    )
elif _is_guest:
    st.sidebar.info("ゲストとして利用中（登録なし）")
    st.sidebar.caption(
        "在庫・履歴・MBTI はこの端末の内部IDに保存されます。"
        "あとからアカウントを作ると、同じデータを引き継げます。"
    )
    if _identity.get("internal_id"):
        st.sidebar.caption("内部ID: `" + str(_identity.get("internal_id")) + "`")
else:
    st.sidebar.success(f"ログイン中: {st.session_state.get('auth_username') or ''}")

if not _is_guest:
    if st.sidebar.button("ログアウト", use_container_width=True):
        st.session_state["is_admin"] = False
        st.session_state["admin_username"] = ""
        _reset_user_scoped_session()
        identity = create_anonymous_user()
        _apply_user_identity(identity)
        _persist_identity_browser(identity.get("internal_id"))
        st.rerun()

with st.sidebar.expander("アカウントを作る / ログイン", expanded=False):
    with st.form("auth_login_form", clear_on_submit=True):
        login_name = st.text_input(
            "表示名",
            placeholder="例: ひろと",
            help="ログインと画面上の名前は同じ表示名です。不適切な言葉は使えません。",
        )
        login_pin = st.text_input(
            "暗証キー",
            type="password",
            help="初めての表示名は、この暗証キーで自動登録されます。他人には教えないでください。",
        )
        login_email = st.text_input(
            "メールアドレス（任意）",
            placeholder="example@example.com",
            help="本登録の控え用です。今は暗証キーでログインします。",
        )
        login_submit = st.form_submit_button("保存 / ログイン", use_container_width=True)
    if login_submit:
        name = str(login_name or "").strip()
        if is_admin_credentials(name, login_pin):
            _reset_user_scoped_session()
            st.session_state["is_admin"] = True
            st.session_state["admin_username"] = name
            st.session_state["auth_user_id"] = get_or_create_user_id(name)
            st.session_state["auth_username"] = name
            st.session_state["auth_is_anonymous"] = False
            _apply_logged_in_profile()
            _persist_identity_browser(name)
            st.rerun()
        elif is_admin_username(name):
            st.sidebar.error("暗証キーが違います。")
        elif _is_guest and st.session_state.get("auth_user_id"):
            existing = get_user_identity(internal_id=name)
            switching = (
                existing
                and not existing.get("is_anonymous")
                and int(existing["user_id"]) != int(st.session_state["auth_user_id"])
            )
            if switching:
                uid, err = login_or_register_user(name, login_pin, nickname=name)
                if err:
                    st.sidebar.error(err)
                else:
                    identity = get_user_identity(user_id=uid)
                    _apply_user_identity(identity, reset_scoped=True)
                    st.session_state["is_admin"] = False
                    _apply_logged_in_profile()
                    _persist_identity_browser(identity.get("internal_id") if identity else name)
                    st.rerun()
            else:
                identity, err = upgrade_anonymous_user(
                    st.session_state["auth_user_id"],
                    name,
                    login_pin,
                    login_email,
                    nickname=name,
                )
                if err:
                    st.sidebar.error(err)
                else:
                    _apply_user_identity(identity)
                    st.session_state["is_admin"] = False
                    _apply_logged_in_profile()
                    _persist_identity_browser(identity.get("internal_id") if identity else name)
                    st.rerun()
        else:
            st.session_state["is_admin"] = False
            uid, err = login_or_register_user(login_name, login_pin, nickname=name)
            if err:
                st.sidebar.error(err)
            else:
                identity = get_user_identity(user_id=uid)
                _apply_user_identity(identity, reset_scoped=True)
                _apply_logged_in_profile()
                _persist_identity_browser(identity.get("internal_id") if identity else name)
                st.rerun()

if not st.session_state.get("auth_user_id"):
    identity = create_anonymous_user()
    _apply_user_identity(identity)
    _persist_identity_browser(identity.get("internal_id"))

_apply_logged_in_profile()
hydrate_household_prefs_from_db()
hydrate_meal_calendar_from_db()

st.sidebar.divider()
render_family_group_sidebar()
st.sidebar.divider()
st.sidebar.header("👤 パーソナライズ設定")
st.sidebar.selectbox(
    "性別",
    GENDER_OPTIONS,
    key="user_gender",
    help="栄養診断の推定エネルギー・鉄分・塩分などの基準に使います。",
)
st.sidebar.selectbox(
    "年代",
    AGE_GROUP_OPTIONS,
    key="user_age_group",
    help="食事摂取基準の年齢区分に対応する目安です。",
)
st.sidebar.selectbox(
    "身体活動レベル",
    ACTIVITY_LEVEL_OPTIONS,
    key="user_activity_level",
    help="低い＝デスクワーク中心、普通＝立ち仕事・通勤移動あり、高い＝運動習慣・力仕事。",
)
st.sidebar.selectbox(
    "調理スキル",
    COOKING_SKILL_OPTIONS,
    key="cooking_skill",
    help="苦手を選ぶと、火加減や切り方の用語解説が手順に付きます。",
)
_tdee = suggested_daily_calorie_limit()
_tdee_sig = (
    st.session_state.get("user_gender"),
    st.session_state.get("user_age_group"),
    st.session_state.get("user_activity_level"),
)
if "calorie_target_is_manual" not in st.session_state:
    st.session_state["calorie_target_is_manual"] = False
if not st.session_state.get("calorie_target_is_manual"):
    if st.session_state.get("_tdee_profile_sig") != _tdee_sig:
        st.session_state["daily_calorie_limit"] = _tdee
        st.session_state["_tdee_profile_sig"] = _tdee_sig
st.sidebar.number_input(
    "1日のカロリー上限（kcal）",
    min_value=0,
    max_value=8000,
    step=50,
    key="daily_calorie_limit",
    help="性別・年代・活動量からTDEEを自動入力します。手で変えると手動設定になります。0 は制限なし。",
)
if int(st.session_state.get("daily_calorie_limit") or 0) != int(_tdee):
    st.session_state["calorie_target_is_manual"] = True
if st.session_state.get("calorie_target_is_manual"):
    st.sidebar.caption(f"手動設定中（目安 {_tdee} kcal）")
    if st.sidebar.button("目安kcalに戻す", key="reset_tdee_auto"):
        st.session_state["calorie_target_is_manual"] = False
        st.session_state.pop("_tdee_profile_sig", None)
        st.rerun()
else:
    st.sidebar.caption(f"TDEE目安 {_tdee} kcal を自動入力しています。")
ensure_household_flag_state()
st.sidebar.markdown("**👨‍👩‍👧‍👦 世帯・家族の配慮ルール**")
st.sidebar.caption(
    "グループで共通です。誰かが変えると家族全員のレシピ検索に適用されます。"
    "絶対NGの食材を含むレシピは一覧から除外します。"
)
st.sidebar.markdown("**絶対NG（除外フィルター）**")
st.sidebar.caption("食品表示法の特定原材料に準拠しています。")
ng_cols = st.sidebar.columns(2)
for index, item in enumerate(HOUSEHOLD_NG_OPTIONS):
    with ng_cols[index % 2]:
        st.checkbox(item, key=household_flag_key("ng", item))
st.sidebar.markdown("**世帯カスタマイズ**")
st.sidebar.caption(
    "グループで共通です。減塩・高タンパク・糖質オフ（ロカボ）・子供向け（マイルド）から選べます。"
)
for item in HOUSEHOLD_CUSTOM_OPTIONS:
    st.sidebar.checkbox(item, key=household_flag_key("custom", item))
st.sidebar.text_input(
    "その他のNG食材",
    placeholder="例: 辛いもの、キウイ",
    key="allergies",
    help="上のリストに無い食材をカンマ区切りで追加できます。レシピには一切使いません。",
)
sync_household_prefs()
st.sidebar.markdown("**常備調味料（基本調味料）**")
st.sidebar.caption(
    "グループで共通です。塩・しょうゆ・みりん・サラダ油・オリーブオイルなど。"
    "コンソメやオイスターソースなどは在庫として登録してください。"
    "オンの調味料は買い足しリストに出しません。"
)
for name in STAPLE_SEASONING_KEYS:
    flag_key = f"seasoning_flag_{name}"
    if flag_key not in st.session_state:
        st.session_state[flag_key] = name in normalize_owned_seasonings(
            st.session_state.get("owned_seasonings") or DEFAULT_OWNED_SEASONINGS
        )
    st.sidebar.checkbox(name, key=flag_key)
st.session_state.pop("extra_owned_seasonings", None)
owned_now = [
    name
    for name in STAPLE_SEASONING_KEYS
    if st.session_state.get(f"seasoning_flag_{name}")
]
st.session_state["owned_seasonings"] = normalize_owned_seasonings(owned_now)
st.sidebar.number_input(
    "今月の食費予算（円）",
    min_value=0,
    step=500,
    key="monthly_food_budget",
    help="グループで共通です。家計の今月支出や、献立カレンダーの食費目安と比べる基準です。",
)
persist_household_prefs_from_session()
persist_user_profile()
st.sidebar.divider()
if st.session_state.get("is_admin"):
    st.sidebar.markdown("**👑 管理者コントロールパネル**")
    st.sidebar.caption("専用タブ「👑 管理者」から操作できます。一般ユーザーには表示されません。")
    st.sidebar.divider()
render_disclaimer_and_feedback()

st.title("Smart Kitchen AI")
st.caption("〜冷蔵庫の在庫からつくる、予算と健康に優しいスマート食生活アシスタント〜")
render_group_invite_gate()
render_pending_eater_evaluations()
consume_featured_open_request()
if st.session_state.get(FEATURED_PAGE_KEY):
    render_featured_recipe_page()
    st.stop()
_nav_now = st.session_state.get(PENDING_MAIN_NAV_KEY) or st.session_state.get("main_nav")
if _nav_now in (None, NAV_INVENTORY):
    render_monthly_featured_banner(key_suffix="home")

if st.session_state.get("rescue_recipe_ready"):
    st.success(
        "残り物レスキュー献立を作成しました。"
        "「🍳 レシピ」の「🪄 残り物でAI提案」で品目ごとのレシピが使えます。"
    )

_expired_home, _soon_home = get_expiry_alert_items()
if _expired_home or _soon_home:
    st.warning(
        f"賞味期限の確認が必要な食材が {len(_expired_home) + len(_soon_home)} 件あります。"
        "詳細とレスキューは「📦 在庫管理」タブを開いてください。"
    )

_shop_n = count_unbought_shopping_items()
if _shop_n:
    st.info(f"🛒 買い物リストに未購入が {_shop_n} 件あります。「🛒 買い物リスト」タブで確認できます。")

if st.session_state.get("nutrition_shop_just_added"):
    added_foods = st.session_state.get("nutrition_shop_just_added") or []
    st.success(
        "栄養診断から買い物リストへ追加済み: " + "、".join(added_foods)
    )

# --------------------------------------------------
# 5. メイン画面（ナビは session_state で保持。st.tabs だと rerun で在庫に戻る）
# --------------------------------------------------
render_main_nav()

# ==========================================
# 画面: 在庫管理
# ==========================================
if st.session_state.get("main_nav") == NAV_INVENTORY:
    st.header("在庫の登録・一覧")
    render_expiry_alert_panel("inventory")
    render_inventory_match_preview(get_inventory())

    voice_bulk = _qp_get("voice_bulk")
    if voice_bulk:
        st.session_state["bulk_voice_text"] = voice_bulk
        _qp_delete("voice_bulk")

    inv_add_tab, inv_list_tab = st.tabs(["➕ 食材を追加", "📋 在庫一覧"])

    with inv_add_tab:
        _ensure_quick_register_no_expiry()
        render_quick_staple_add()
        render_easy_bulk_ingredient_add()
        st.divider()
        top1, top2 = st.columns(2)
        with top1:
            with st.expander("✨ テキストでまとめて登録", expanded=True):
                bulk_input = st.text_input(
                    "食材をまとめて入力（例: にんじん 2本 128円, 玉ねぎ 3個 98円）"
                )
                bulk_now, bulk_ai = st.columns(2)
                with bulk_now:
                    if st.button("区切りで今すぐ登録", key="bulk_split_register"):
                        names = split_bulk_ingredient_names(bulk_input)
                        if not names:
                            st.warning("食材名を入力してください。カンマまたはスペースで区切れます。")
                        else:
                            result = register_simple_ingredients(names)
                            _toast_simple_register_result(result)
                            if result.get("added"):
                                st.success("、".join(result["added"]) + " を追加しました。")
                                st.rerun()
                with bulk_ai:
                    if st.button("🪄 AIで一括解析する", type="primary"):
                        if not st.session_state["gemini_key"]:
                            st.error(GEMINI_KEY_MISSING_MSG)
                        elif not bulk_input.strip():
                            st.warning("食材テキストを入力してください。")
                        else:
                            try:
                                sig = _ai_signature("bulk", bulk_input.strip())
                                _ai_run_cached(
                                    "parsed_items",
                                    sig,
                                    lambda: parse_bulk_input_with_ai(
                                        bulk_input, st.session_state["gemini_key"]
                                    ),
                                )
                            except Exception as e:
                                _ai_exc(e)

        with top2:
            with st.expander("📷 レシートから登録", expanded=True):
                uploaded_file = st.file_uploader(
                    "レシート画像をアップロードしてください",
                    type=["jpg", "jpeg", "png"],
                    key="receipt_upload_inventory",
                )
                if uploaded_file is not None:
                    image = prepare_image_for_ai(Image.open(uploaded_file))
                    st.image(
                        image,
                        caption="アップロードされたレシート（長辺1024px以下に自動調整）",
                        use_container_width=True,
                    )
                    if st.button("🔍 レシートを解析して在庫登録へ", key="receipt_parse_inventory"):
                        if not st.session_state["gemini_key"]:
                            st.error(GEMINI_KEY_MISSING_MSG)
                        else:
                            with ai_spinner("レシート画像から食材を解析中..."):
                                try:
                                    sig = _ai_signature(
                                        "receipt",
                                        hashlib.sha256(image.tobytes()).hexdigest(),
                                    )
                                    _ai_run_cached(
                                        "parsed_items",
                                        sig,
                                        lambda: parse_receipt_with_ai(
                                            image, st.session_state["gemini_key"]
                                        ),
                                    )
                                    st.success("解析完了！下の確認画面から在庫一覧へ登録できます。")
                                    st.rerun()
                                except Exception as e:
                                    _ai_exc(e)
                else:
                    st.caption("写真を選ぶと、解析結果が下の確認画面に入り、在庫へ一括登録できます。")

        with st.expander("📝 AI解析結果の確認・編集", expanded=True):
            render_receipt_confirmation_panel()

        bot1, bot2 = st.columns(2)
        with bot1:
            with st.expander("📝 テキストでまとめて登録（音声入力は廃止）", expanded=False):
                st.caption("音声認識は仕様から削除しました。食材はテキストで入力してください。")
                st.text_area(
                    "テキストで入力（編集してから解析できます）",
                    key="bulk_voice_text",
                    height=80,
                    placeholder="例: 牛肉300グラムと玉ねぎ2個と人参1本を買ったよ",
                )
                if st.button("🪄 テキストをAIで一括解析する"):
                    voice_text = (st.session_state.get("bulk_voice_text") or "").strip()
                    if not st.session_state["gemini_key"]:
                        st.error(GEMINI_KEY_MISSING_MSG)
                    elif not voice_text:
                        st.warning("食材テキストを入力してください。")
                    else:
                        try:
                            sig = _ai_signature("voice_text", voice_text)
                            _ai_run_cached(
                                "parsed_items",
                                sig,
                                lambda: parse_bulk_input_with_ai(
                                    voice_text, st.session_state["gemini_key"]
                                ),
                            )
                        except Exception as e:
                            _ai_exc(e)

        with bot2:
            with st.expander("➕ 1件ずつ手動追加", expanded=False):
                col_a, col_b = st.columns([3, 1])
                with col_a:
                    name_input = st.text_input("食材名（例: にんじん, しょうゆ）", key="manual_name_preview")
                with col_b:
                    st.write(" ")
                    st.write(" ")
                    ai_cat_btn = st.button("🪄 AIでカテゴリ自動判定")

                if "detected_cat" not in st.session_state:
                    st.session_state["detected_cat"] = CATEGORY_LIST[0]

                if ai_cat_btn and name_input:
                    if st.session_state["gemini_key"]:
                        try:
                            with ai_spinner("AIが処理中です..."):
                                st.session_state["detected_cat"] = categorize_item_with_ai(
                                    name_input, st.session_state["gemini_key"]
                                )
                            st.success(f"AI判定結果: **{st.session_state['detected_cat']}**")
                        except Exception as e:
                            _ai_exc(e)
                    else:
                        st.warning("APIキーを設定するとAI分類が使えます。")

                col1, col2, col3, col4 = st.columns([2, 1, 1, 2])
                with col1:
                    item_name = st.text_input("確定用 食材名", value=name_input, key="manual_item_name")
                with col2:
                    quantity = st.text_input(
                        "数量（空なら有無のみ）",
                        value="",
                        key="manual_item_qty",
                    )
                with col3:
                    unit = st.selectbox(
                        "単位",
                        ["（指定なし）"] + list(INVENTORY_UNIT_OPTIONS),
                        key="manual_item_unit",
                    )
                with col4:
                    cat_idx = (
                        CATEGORY_LIST.index(st.session_state["detected_cat"])
                        if st.session_state["detected_cat"] in CATEGORY_LIST
                        else 0
                    )
                    category = st.selectbox("カテゴリ", CATEGORY_LIST, index=cat_idx, key="manual_item_cat")
                col5, col6, col7 = st.columns(3)
                with col5:
                    expiry_date = st.date_input("賞味期限", value=date.today(), key="manual_item_exp")
                with col6:
                    if "manual_item_price" not in st.session_state:
                        st.session_state["manual_item_price"] = 0
                    price = st.number_input(
                        "購入金額（円）",
                        min_value=0,
                        step=1,
                        key="manual_item_price",
                    )
                with col7:
                    origin_choice = st.selectbox(
                        "産地",
                        ORIGIN_FORM_CHOICES,
                        key="manual_item_origin",
                    )
                if st.button("在庫に追加する", key="manual_add_submit"):
                    split_names = split_bulk_ingredient_names(item_name)
                    if len(split_names) > 1:
                        result = register_simple_ingredients(split_names)
                        _toast_simple_register_result(result)
                        if result.get("added"):
                            st.success("、".join(result["added"]) + " を追加しました。")
                            st.rerun()
                    elif split_names:
                        unit_val = "" if unit == "（指定なし）" else unit
                        add_item(
                            split_names[0],
                            quantity,
                            unit_val,
                            category,
                            expiry_date,
                            price,
                            has_stock=True,
                            origin=origin_from_form_choice(origin_choice),
                        )
                        if parse_price(price) <= 0:
                            st.session_state["inv_price_hint"] = int(
                                st.session_state.get("inv_price_hint") or 0
                            ) + 1
                        st.success(f"「{split_names[0]}」を追加しました！")
                        st.rerun()
                    else:
                        st.error("食材名を入力してください。カンマまたはスペースで複数登録できます。")

    with inv_list_tab:
        _ensure_quick_register_no_expiry()
        render_prepared_meals_section()
        df = get_inventory()
        if df.empty:
            st.info("現在、在庫はありません。")
        else:
            st.session_state["_unit_price_samples"] = collect_unit_price_samples()
            st.caption(
                "金額と数量がある食材は、1個または100gあたりの単価を過去平均と比べて"
                " 🟢底値 / 🟡標準 / 🔴高値中 で表示します。"
                " 同じ産地同士だけ比べるので、国産と外国産の単価差は高値判定しません。"
                " 同じ産地の履歴が無いときは ⚪判定なし です。"
                " 期限が近い・1週間以上未消費・以前も急いだ同種の食材には ⚠️ 優先消費 が付きます。"
            )
            unset_n = int(
                sum(
                    1
                    for _, r in df.iterrows()
                    if bool(r.get("has_stock", 1)) and _inventory_qty_is_blank(r)
                )
            )
            if unset_n:
                st.caption(
                    f"数量未登録の食材が {unset_n} 件あります。"
                    "「✏️ 編集（詳細を追加）」から数量を足せます。賞味期限は任意です。"
                )
            cat_tabs = st.tabs(["全件表示"] + CATEGORY_LIST)
            with cat_tabs[0]:
                for _, row in df.iterrows():
                    render_inventory_item_editor(row, "all", compact=False)
            for idx, cat_name in enumerate(CATEGORY_LIST):
                with cat_tabs[idx + 1]:
                    sub_df = df[df["category"] == cat_name]
                    if sub_df.empty:
                        st.caption(f"「{cat_name}」の在庫はありません。")
                    else:
                        for _, row in sub_df.iterrows():
                            render_inventory_item_editor(row, cat_name, compact=True)

def render_ai_recipe_result_panel():
    """AIレシピ提案直後と同じ献立結果（お気に入り・不足・評価・調理完了）"""
    if "recipe_result" not in st.session_state:
        return
    recipe = sanitize_recipe_amounts(normalize_meal_recipe(st.session_state["recipe_result"]))
    st.session_state["recipe_result"] = recipe
    st.divider()

    col_head1, col_head2 = st.columns([4, 1])
    recipe_title = str(recipe.get("recipe_name") or "今日の献立")
    if _looks_like_image_prompt(recipe_title):
        recipe_title = "今日の献立"
    col_head1.subheader(f"📖 {recipe_title}")
    if col_head2.button("⭐ お気に入りに保存", key="fav_new_recipe"):
        save_recipe(recipe, is_favorite=1)
        st.toast("お気に入りに保存しました！", icon="⭐")

    calories = recipe.get("total_calories")
    people = servings_count_from_text(recipe.get("servings") or selected_servings())
    col_m1, col_m2, col_m3, col_m4 = st.columns(4)
    col_m1.info(f"⏱️ {recipe.get('time', '不明')}")
    col_m2.success(f"🍽️ {recipe.get('category', '献立')}")
    col_m3.info(f"👥 {recipe.get('servings', selected_servings())}")
    col_m4.metric(
        "1人あたり",
        format_per_person_kcal(calories, people) if calories else "-",
    )
    if recipe.get("composition"):
        st.caption("構成: " + " ／ ".join(recipe.get("composition")))
    if recipe.get("combination_reason"):
        st.caption("組み合わせ: " + str(recipe.get("combination_reason")))
    catchcopy = str(recipe.get("catchcopy") or "").strip()
    if catchcopy and not _looks_like_image_prompt(catchcopy):
        st.caption("✨ " + catchcopy)
    render_recipe_watercolor_image(recipe, cache_key="recipe_illustration")
    render_recipe_nutrition_snapshot(recipe, show_calories=False)

    for line in household_recipe_advice_lines(recipe):
        st.info(line)
    render_meal_dishes(recipe, key_prefix="result")
    render_current_shortage_panel(recipe, "add_missing_to_shop")
    render_save_prepared_meal_controls(recipe, key_prefix="ai_prep", default_servings=4)

    st.divider()
    st.subheader("レシピの修正リクエスト")
    st.text_area(
        "直したい点を書いてください",
        key="recipe_revision_text",
        height=80,
        placeholder="例: メインの食材をもっと少なくして / 全体的に手軽な時短メニューにして",
    )
    if st.session_state.pop("recipe_revision_flash", None) == "ok":
        st.success("献立を更新しました！")
    if st.button("この内容で組み合わせをやり直す", key="recipe_revise_btn"):
        req = (st.session_state.get("recipe_revision_text") or "").strip()
        if not req:
            st.warning("修正リクエストを入力してください。")
        else:
            try:
                sig = _ai_signature(
                    "registered_menu_revise",
                    recipe.get("recipe_name"),
                    recipe.get("master_ids"),
                    req,
                    remembered_servings(),
                )
                df_now = get_inventory()
                updated, cached = _ai_run_cached(
                    "recipe_result",
                    sig,
                    lambda: compose_registered_menu_recipe(
                        df_now,
                        meal_slots=recipe.get("composition") or list(LEFTOVER_MENU_SLOTS),
                        leftover=bool(recipe.get("leftover_rescue") or recipe.get("is_leftover_arrange")),
                        extra={"free_request": req},
                    ),
                )
                st.session_state["cook_step"] = 0
                st.session_state["cook_scale"] = 1.0
                st.session_state.pop("nutrient_boost_recipe", None)
                if not cached:
                    save_recipe(updated, is_favorite=0)
                stay_on_recipe_screen(RECIPE_SUB_AI)
                st.session_state["recipe_revision_flash"] = "ok"
                st.toast("献立を更新しました！")
            except ApiQuotaExceeded:
                pass
            except Exception as e:
                _ai_exc(e, fallback=CALENDAR_REVISION_FAIL_MSG)
            else:
                st.rerun()

    st.divider()
    render_cooking_timer_question_panel(
        recipe,
        q_input_key="cook_q_text",
        q_btn_key="cook_q_btn",
    )

    st.subheader("この献立の評価")
    fb1, fb2, fb3 = st.columns(3)
    with fb1:
        fb_portion = st.radio(
            "量",
            PORTION_FEEDBACK_OPTIONS,
            index=1,
            horizontal=True,
            key="recipe_fb_portion",
        )
    with fb2:
        fb_taste = st.radio(
            "味付け",
            TASTE_FEEDBACK_OPTIONS,
            index=1,
            horizontal=True,
            key="recipe_fb_taste",
        )
    with fb3:
        fb_rating = st.slider("星評価", 1, 5, 3, key="recipe_fb_rating")
    used_suggestion = st.checkbox(
        "提案された分量で作った",
        value=_kitchen_assist.taste_profile_active(st.session_state.get("taste_profile")),
        key="recipe_fb_used_suggestion",
    )
    if st.button("評価を保存して次回の提案に反映", key="recipe_fb_save"):
        entry = {
            "recipe_name": recipe.get("recipe_name") or "献立",
            "portion": fb_portion,
            "taste_intensity": fb_taste,
            "rating": int(fb_rating),
            "used_suggestion": bool(used_suggestion),
        }
        history = list(st.session_state.get("recipe_feedback") or [])
        history.append(entry)
        st.session_state["recipe_feedback"] = history[-10:]
        st.session_state["taste_profile"] = _kitchen_assist.apply_taste_feedback(
            st.session_state.get("taste_profile"),
            fb_taste,
            fb_rating,
            used_suggestion=bool(used_suggestion),
        )
        persist_user_profile()
        st.success("評価を保存しました。次回のレシピ提案に反映します。")

    st.divider()
    render_meal_share_picker("ai")
    if st.button("🍽️ この料理を作った！（在庫を自動で更新する）", type="primary", key="cooked_ai_recipe"):
        depleted = _cook_complete_with_group(recipe, share_key="ai")
        st.balloons()
        if depleted:
            names = "、".join(x["name"] for x in depleted)
            st.success(
                f"調理完了！在庫を減算更新しました。在庫切れ（{names}）を買い物リストに追加しました。"
            )
        else:
            st.success("調理完了！在庫を減算更新しました！")
        del st.session_state["recipe_result"]
        st.session_state.pop("nutrient_boost_recipe", None)
        st.session_state.pop("recipe_opened_from_history", None)
        for key in (
            "recipe_illustration",
            "recipe_illustration__sig",
            "recipe_illustration__err",
            "boost_illustration",
            "boost_illustration__sig",
            "boost_illustration__err",
        ):
            st.session_state.pop(key, None)
        st.rerun()

    if st.session_state.get("nutrient_boost_recipe"):
        render_nutrient_boost_recipe_panel(
            st.session_state["nutrient_boost_recipe"]
        )


# ==========================================
# 画面: 在庫マッチ定番 + 履歴 + 残り物アレンジ
# ==========================================
if st.session_state.get("main_nav") == NAV_RECIPE:
    cook_q = _qp_get("cook_ai_q")
    if cook_q:
        apply_cooking_ai_question(
            cook_q,
            st.session_state.get("recipe_result") or {},
            step=_qp_get("cook_step"),
            scale=_qp_get("cook_scale"),
        )
        _qp_delete("cook_ai_q", "cook_step", "cook_scale")

    render_recipe_sub_nav()
    df_inv = get_inventory()
    if df_inv is None:
        df_inv = pd.DataFrame()
    if not df_inv.empty and "has_stock" in df_inv.columns:
        df_inv = df_inv[df_inv["has_stock"].fillna(1).astype(int) != 0]

    if st.session_state.get("recipe_sub_nav") == RECIPE_SUB_MASTER:
        _safe_render("定番レシピ", render_master_recipe_gallery, df_inv)

    elif st.session_state.get("recipe_sub_nav") == RECIPE_SUB_AI:
        st.header("🪄 残り物アレンジ")
        st.caption(
            "メインのレシピ探しは「在庫で探す」です。"
            "ここでも新しい料理は作らず、登録済み定番の主菜と副菜を組み合わせます。"
        )
        if df_inv.empty:
            st.warning("在庫がありません。まずは「在庫管理」タブで食材を登録してください。")
        else:
            st.subheader("1. 献立の条件")
            col_r1, col_r2, col_r3 = st.columns(3)
            with col_r1:
                genre = st.selectbox(
                    "ジャンル・気分",
                    ["指定なし", "和食", "洋食", "中華", "エスニック", "デザート・スイーツ", "おつまみ"],
                )
            with col_r2:
                cooking_time = st.selectbox(
                    "調理時間",
                    COOKING_TIME_OPTIONS,
                    key="recipe_cooking_time",
                )
            with col_r3:
                st.selectbox(
                    "何人分作るか",
                    SERVINGS_OPTIONS,
                    key="recipe_servings",
                    help="前回選んだ人数を覚えています。選択した品目すべて、この人数分で分量を計算します。",
                )
                remember_servings(
                    st.session_state.get("recipe_servings"),
                    sync_recipe_select=False,
                )

            st.multiselect(
                "献立の構成（複数選択可）",
                MEAL_SLOT_OPTIONS,
                key="recipe_meal_slots",
                help="作りたい品目だけを選んでください。デフォルトは主菜と副菜です。",
            )
            if "主食" in (st.session_state.get("recipe_meal_slots") or []):
                st.selectbox(
                    "主食のタイプ",
                    STAPLE_TYPE_OPTIONS,
                    key="recipe_staple_type",
                    help="主食を選んだときだけ、ご飯・麺・パンなどを指定できます。",
                )

            free_request = st.text_input(
                "追加のリクエスト（例: ガッツリ系がいい、包丁使わない、ヘルシーに）",
                key="recipe_free_request",
            )
            if st.session_state.get("nutrition_priority_ingredients"):
                st.caption(
                    "栄養診断からの優先食材: "
                    + "、".join(st.session_state["nutrition_priority_ingredients"])
                )

            render_leftover_rescue_panel()

            with st.expander("2. 使いたい食材（任意）", expanded=False):
                prioritize_expiry = st.checkbox(
                    "賞味期限が近い食材を優先して使う", value=True
                )
                inventory_options = {
                    f"{row['name']} ({format_stock_label(row)}) [カテゴリ: {row['category']}] [期限: {format_inventory_expiry_label(row, with_icon=False)}]": row["id"]
                    for _, row in df_inv.iterrows()
                }
                selected_display = st.multiselect(
                    "必ず使いたい食材があれば選択（未選択ならAIが自動選択）",
                    list(inventory_options.keys()),
                )
            selected_ids = [inventory_options[k] for k in selected_display]

            if st.button("🪄 残り物でアレンジを提案してもらう", type="primary"):
                slots = selected_meal_slots("recipe") or list(LEFTOVER_MENU_SLOTS)
                if not slots:
                    st.warning("少なくとも1つ選択してください")
                else:
                    try:
                        prefs = current_recipe_prefs(
                            cooking_time=cooking_time, meal_slots=slots
                        )
                        inv_fp = [
                            (
                                int(r["id"]),
                                r["name"],
                                format_stock_label(r),
                            )
                            for _, r in df_inv.iterrows()
                        ]
                        selected_names = []
                        if selected_ids:
                            for _, row in df_inv.iterrows():
                                if row.get("id") in selected_ids:
                                    selected_names.append(str(row.get("name") or ""))
                        expired_now, soon_now = get_expiry_alert_items(df_inv)
                        leftover_focus = selected_names or [
                            x.get("name") for x in (expired_now + soon_now)
                        ]
                        sig = _ai_signature(
                            "registered_menu",
                            genre,
                            cooking_time,
                            free_request,
                            selected_ids,
                            prioritize_expiry,
                            st.session_state.get("nutrition_priority_ingredients"),
                            slots,
                            inv_fp,
                            prefs.cooking_skill,
                            prefs.daily_calorie_limit,
                            prefs.past_feedback,
                            prefs.owned_seasonings,
                            prefs.allergies,
                            prefs.diet_restrictions,
                            prefs.meal_styles,
                            prefs.life_stage_needs,
                            prefs.pet_share,
                            remembered_servings(),
                        )
                        res_json, cached = _ai_run_cached(
                            "recipe_result",
                            sig,
                            lambda: compose_registered_menu_recipe(
                                df_inv,
                                meal_slots=slots,
                                leftover=True,
                                extra={
                                    "genre": genre,
                                    "free_request": free_request,
                                    "cooking_time": cooking_time,
                                },
                                leftover_items=[{"name": n} for n in leftover_focus if n],
                            ),
                        )
                        st.session_state.pop("nutrient_boost_recipe", None)
                        st.session_state["recipe_opened_from_history"] = False
                        stay_on_recipe_screen(RECIPE_SUB_AI)
                        if not cached:
                            save_recipe(res_json, is_favorite=0)
                    except Exception as e:
                        _ai_exc(e)

        render_ai_recipe_result_panel()

    elif st.session_state.get("recipe_sub_nav") == RECIPE_SUB_HISTORY:
        st.header("📚 レシピ履歴 & お気に入り")
        st.subheader("最近作った料理")
        try:
            cooked = get_recent_cooking_history(days=120, limit=30)
        except Exception:
            cooked = []
        if not cooked:
            st.caption(
                "献立カレンダーの「調理完了（食べた！）」や「この料理を作った！」がここに残ります。"
            )
        else:
            st.caption("料理を選ぶと、そのレシピの詳細を開きます。メモは後から編集できます。")
            for index, item in enumerate(cooked):
                name = str(item.get("recipe_name") or "料理").strip() or "料理"
                kcal = item.get("calories")
                kcal_txt = f" ／ {int(kcal)} kcal" if kcal not in (None, "", 0) else ""
                diff = str(item.get("difficulty") or "").strip()
                diff_txt = f" ／ {diff}" if diff else ""
                share_bits = []
                cook_name = str(item.get("cooked_by_name") or "").strip()
                eater_names = [
                    str(x).strip()
                    for x in (item.get("eater_names") or [])
                    if str(x).strip()
                ]
                if cook_name:
                    share_bits.append(f"作った人 {cook_name}")
                if eater_names:
                    share_bits.append("食べた人 " + "、".join(eater_names))
                share_txt = f" ／ {' ／ '.join(share_bits)}" if share_bits else ""
                label = (
                    f"{name}（{item.get('cooked_at') or '日時不明'}{kcal_txt}{diff_txt}{share_txt}）"
                )
                master = None
                if item.get("master_id"):
                    master = find_master_by_id(item.get("master_id"))
                if master is None:
                    master = _master_by_recipe_name(name)
                with st.container(border=True):
                    if master and master.get("id"):
                        if st.button(
                            label,
                            key=f"hist_cooked_open_{index}_{master.get('id')}",
                            use_container_width=True,
                        ):
                            st.session_state["selected_master_id"] = master.get("id")
                            stay_on_recipe_screen(RECIPE_SUB_MASTER)
                            st.rerun()
                    else:
                        st.write(f"**{label}**")
                    memo = str(item.get("memo") or "").strip()
                    if memo:
                        st.caption("メモ: " + memo)
                    with st.expander("📝 メモを書く / 編集"):
                        render_cook_memo_editor(item, f"hist_cooked_{index}")
        st.divider()
        st.subheader("保存したレシピ")

        fav_filter = st.checkbox("⭐ お気に入りのみ表示", value=False)
        df_recipes = get_recipes(favorite_only=fav_filter)

        if df_recipes.empty:
            st.info("保存されたレシピ履歴はありません。")
        else:
            hidden_hist = 0
            for _, r_row in df_recipes.iterrows():
                try:
                    details = normalize_meal_recipe(json.loads(r_row["details_json"]))
                except Exception:
                    details = {}
                if evaluate_diet_for_payload(details).get("exclude"):
                    hidden_hist += 1
                    continue

                is_fav = bool(r_row["is_favorite"])
                star = "⭐" if is_fav else "☆"
                rid = r_row["id"]

                row_c1, row_c2, row_c3 = st.columns([6, 1, 1])
                with row_c1:
                    st.write(f"**{star} {r_row['recipe_name']}**  \n{r_row['created_at']} ／ {r_row['category']}")
                if row_c2.button(star, key=f"fav_list_{rid}", help="お気に入り切り替え"):
                    toggle_favorite(rid, r_row["is_favorite"])
                    st.rerun()
                if row_c3.button("🗑️", key=f"del_list_{rid}", help="履歴から削除"):
                    delete_recipe(rid)
                    st.rerun()

                with st.expander("詳細を見る"):
                    st.write(f"**ジャンル:** {r_row['category']} | **調理時間:** {r_row['time']}")
                    hist_share = f"hist_{rid}"
                    render_meal_share_picker(hist_share)
                    if st.button(
                        "🍽️ この料理を作った！（在庫を自動減算）",
                        key=f"cooked_hist_{rid}",
                        type="primary",
                    ):
                        depleted = _cook_complete_with_group(details, share_key=hist_share)
                        st.balloons()
                        if depleted:
                            names = "、".join(x["name"] for x in depleted)
                            st.success(
                                f"調理完了！在庫を減算更新しました。在庫切れ（{names}）を買い物リストに追加しました。"
                            )
                        else:
                            st.success("調理完了！在庫を減算更新しました！")
                        st.rerun()
                    if st.button("このレシピを作る", key=f"cook_hist_{rid}"):
                        st.session_state["recipe_result"] = normalize_meal_recipe(details)
                        st.session_state["cook_step"] = 0
                        st.session_state["cook_scale"] = 1.0
                        st.session_state.pop("nutrient_boost_recipe", None)
                        st.session_state["recipe_opened_from_history"] = False
                        stay_on_recipe_screen(RECIPE_SUB_AI)
                        st.rerun()
                    st.markdown("---")
                    render_meal_dishes(details, key_prefix=f"hist_{rid}")
                    render_current_shortage_panel(details, f"hist_shop_{rid}", show_ok=False)
            if hidden_hist:
                st.caption(f"世帯の絶対NG設定により {hidden_hist} 件を非表示にしています。")
            if hidden_hist and df_recipes.shape[0] == hidden_hist:
                st.info("世帯の絶対NGに該当するレシピのみのため、表示できる履歴がありません。")

# ==========================================
# 画面: 買い物リスト
# ==========================================
if st.session_state.get("main_nav") == NAV_COLUMN:
    _safe_render("プロのまかないコラム", render_chef_column_page)

if st.session_state.get("main_nav") == NAV_SHOP:
    _safe_render("買い物リスト", render_shopping_list_panel)

# ==========================================
# 画面: 自動献立カレンダー
# ==========================================
if st.session_state.get("main_nav") == NAV_CALENDAR:
    _safe_render("自動献立カレンダー", render_meal_calendar_panel)

# ==========================================
# 画面: 栄養診断
# ==========================================
if st.session_state.get("main_nav") == NAV_NUTRITION:
    _safe_render("栄養診断", render_nutrition_dashboard)

# ==========================================
# 画面: マイページ
# ==========================================
if st.session_state.get("main_nav") == NAV_MYPAGE:
    _safe_render("マイページ", render_my_page)

# ==========================================
# 画面: 家計・支出
# ==========================================
if st.session_state.get("main_nav") == NAV_EXPENSE:
    st.header("💰 家計・支出")
    df_hist = get_purchase_history()
    st.session_state["_unit_price_samples"] = collect_unit_price_samples()
    now = datetime.now()

    if df_hist.empty:
        st.info("まだ購入履歴がありません。在庫登録やレシート読み取りから食材を追加すると、ここに支出が記録されます。")
    else:
        df_hist["price"] = df_hist["price"].apply(parse_price)
        parsed_dates = pd.to_datetime(df_hist["purchased_at"], errors="coerce")
        df_hist = df_hist.assign(_dt=parsed_dates)
        valid = df_hist.dropna(subset=["_dt"])
        months = sorted(valid["_dt"].dt.to_period("M").unique().tolist(), reverse=True)
        if not months:
            months = [pd.Period(now.strftime("%Y-%m"), freq="M")]
        current_period = pd.Period(now.strftime("%Y-%m"), freq="M")
        month_labels = [f"{p.year}年{p.month}月" for p in months]
        default_idx = month_labels.index(f"{current_period.year}年{current_period.month}月") if current_period in months else 0
        selected_label = st.selectbox(
            "表示する月",
            month_labels,
            index=default_idx,
            key="expense_month",
        )
        selected_period = months[month_labels.index(selected_label)]
        month_df = valid[valid["_dt"].dt.to_period("M") == selected_period]
        month_total = int(month_df["price"].sum()) if not month_df.empty else 0

        st.metric(
            label=f"{selected_period.year}年{selected_period.month}月の合計支出",
            value=f"¥{month_total:,}",
        )

        st.subheader("カテゴリごとの支出")
        if month_df.empty or month_df["price"].sum() == 0:
            st.caption("この月の支出データはありません。")
        else:
            cat_sum = (
                month_df.groupby("category", dropna=False)["price"]
                .sum()
                .reset_index()
                .rename(columns={"price": "支出額（円）"})
            )
            cat_sum["category"] = cat_sum["category"].fillna("未分類")
            pie_fig = px.pie(
                cat_sum,
                names="category",
                values="支出額（円）",
                title="カテゴリ別支出",
            )
            st.plotly_chart(pie_fig, use_container_width=True)

        st.subheader(f"{selected_period.year}年{selected_period.month}月の購入履歴")
        st.caption(
            "金額の修正は入力後「保存」、誤登録は削除できます。"
            "単価は数量から自動計算し、同じ産地の過去平均だけと比べます。"
        )
        price_samples = st.session_state.get("_unit_price_samples")
        for _, prow in month_df.iterrows():
            pid = int(prow["id"])
            pc1, pc2, pc3, pc4 = st.columns([3, 2, 1, 1])
            pc1.write(f"**{format_name_with_origin(prow['name'], prow.get('origin'))}**")
            qty = prow.get("quantity")
            unit = prow.get("unit") or ""
            qty_txt = ""
            try:
                if qty not in (None, "") and float(qty) > 0:
                    qty_txt = f"{format_qty(qty)}{unit}".strip()
            except (TypeError, ValueError):
                qty_txt = ""
            bits = [str(prow.get("category") or "未分類")]
            if qty_txt:
                bits.append(qty_txt)
            bits.append(str(prow.get("purchased_at") or ""))
            pc1.caption(" ／ ".join(bits))
            with pc1:
                render_unit_price_badge(
                    unit_price_judgment_for_row(prow, "history", samples=price_samples)
                )
            new_price = pc2.number_input(
                "金額（円）",
                min_value=0,
                step=1,
                value=int(parse_price(prow.get("price"))),
                key=f"hist_price_{pid}",
            )
            if pc3.button("保存", key=f"hist_price_save_{pid}"):
                update_purchase_price(pid, new_price)
                st.toast("金額を更新しました", icon="💰")
                st.rerun()
            if pc4.button("🗑️", key=f"hist_del_{pid}", help="この購入履歴を削除"):
                delete_purchase_history(pid)
                st.rerun()

if st.session_state.get("is_admin") and st.session_state.get("main_nav") == NAV_ADMIN:
    render_admin_control_panel()