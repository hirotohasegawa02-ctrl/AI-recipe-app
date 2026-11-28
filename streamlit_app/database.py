# -*- coding: utf-8 -*-
"""SQLite接続・テーブル初期化・在庫/買い物/レシピ/プロフィールの読み書き。"""
from __future__ import annotations

import hmac
import json
import math
import os
import re
import secrets
import sqlite3
import string
import tempfile
from contextvars import ContextVar
from datetime import date, datetime, timedelta
from fractions import Fraction

import pandas as pd

from password_hash import hash_passcode, verify_passcode

CATEGORY_LIST = [
    "農産物（野菜・果物）",
    "水産物（魚介類）",
    "畜産物（肉・卵・乳製品）",
    "調味料",
    "飲料",
    "加工食品・その他",
]
SHOPPING_AISLE_ORDER = [
    "野菜・果物",
    "魚介類",
    "肉類",
    "日配品・乳製品",
    "常温・調味料",
    "冷凍食品・アイス",
    "お菓子・飲料（レジ周辺）",
    "その他",
]
# 0 は無制限。デモ公開時は AI 10回 / 画像 3回 に戻す。
DAILY_AI_LIMIT = 0
DAILY_IMAGE_LIMIT = 0
AI_LIMIT_WARNING = (
    "⚠️ 本日のAI利用上限（10回）に達しました。APIコスト保護のため、明日以降に再度お試しください。"
)
AI_IMAGE_LIMIT_WARNING = (
    "⚠️ 本日の画像生成・解析上限（3回）に達しました。APIコスト保護のため、明日以降に再度お試しください。"
)


class ApiQuotaExceeded(RuntimeError):
    """1日のGemini利用上限に達した。"""
_AISLE_FROZEN_KEYS = ("冷凍", "アイス", "氷菓", "冷食")
_AISLE_DAIRY_KEYS = (
    "牛乳", "ミルク", "ヨーグルト", "チーズ", "バター", "生クリーム",
    "卵", "たまご", "豆腐", "納豆", "豆乳", "厚揚げ", "油揚げ",
)
_AISLE_MEAT_KEYS = (
    "肉", "鶏", "豚", "牛", "ひき", "ベーコン", "ハム", "ソーセージ", "レバー",
)
_AISLE_FISH_KEYS = (
    "魚", "鮭", "サケ", "さば", "サバ", "まぐろ", "マグロ", "えび", "エビ",
    "いか", "イカ", "たこ", "タコ", "貝", "しらす", "ツナ", "いわし", "あじ",
    "ぶり", "さんま", "ほたて", "カニ", "かに",
)
_AISLE_VEG_KEYS = (
    "野菜", "果物", "フルーツ", "にんじん", "人参", "玉ねぎ", "じゃがいも",
    "キャベツ", "レタス", "白菜", "トマト", "きゅうり", "なす", "ピーマン",
    "もやし", "ねぎ", "りんご", "バナナ", "みかん", "キウイ", "ほうれん草", "小松菜",
    "オクラ", "おくら", "ブロッコリー", "ごぼう", "青じそ", "しそ",
)
_AISLE_SEASONING_KEYS = (
    "醤油", "みりん", "味噌", "砂糖", "塩", "酢", "こしょう", "油", "ソース",
    "ケチャップ", "マヨ", "めんつゆ", "コンソメ", "だし", "酒",
    "豆板醤", "甜面醤", "コチュジャン",
)
_AISLE_SNACK_DRINK_KEYS = (
    "ジュース", "お茶", "コーヒー", "紅茶", "ビール", "ワイン", "炭酸",
    "コーラ", "お菓子", "チョコ", "クッキー", "ポテチ", "せんべい", "スナック", "飲料",
)
_OLD_CAT_TO_AISLE = {
    "農産物（野菜・果物）": "野菜・果物",
    "水産物（魚介類）": "魚介類",
    "調味料": "常温・調味料",
    "飲料": "お菓子・飲料（レジ周辺）",
    "加工食品・その他": "その他",
    "野菜・果物": "野菜・果物",
    "魚介類": "魚介類",
    "肉類": "肉類",
    "日配品・乳製品": "日配品・乳製品",
    "常温・調味料": "常温・調味料",
    "冷凍食品・アイス": "冷凍食品・アイス",
    "お菓子・飲料（レジ周辺）": "お菓子・飲料（レジ周辺）",
    "その他": "その他",
}


def to_shopping_aisle(name, category=""):
    """買い物リスト用に、スーパー動線の8分類へ正規化する。"""
    n = str(name or "")
    cat = str(category or "").strip()
    if any(k in n for k in _AISLE_FROZEN_KEYS):
        return "冷凍食品・アイス"
    if cat == "畜産物（肉・卵・乳製品）":
        if any(k in n for k in _AISLE_DAIRY_KEYS):
            return "日配品・乳製品"
        return "肉類"
    if cat in SHOPPING_AISLE_ORDER:
        return cat
    mapped = _OLD_CAT_TO_AISLE.get(cat)
    if mapped:
        return mapped
    if any(k in n for k in _AISLE_FISH_KEYS):
        return "魚介類"
    if any(k in n for k in _AISLE_DAIRY_KEYS):
        return "日配品・乳製品"
    if any(k in n for k in _AISLE_MEAT_KEYS):
        return "肉類"
    if any(k in n for k in _AISLE_VEG_KEYS):
        return "野菜・果物"
    if any(k in n for k in _AISLE_SEASONING_KEYS):
        return "常温・調味料"
    if any(k in n for k in _AISLE_SNACK_DRINK_KEYS):
        return "お菓子・飲料（レジ周辺）"
    return "その他"


def shopping_aisle_rank(name, category=""):
    aisle = to_shopping_aisle(name, category)
    try:
        return SHOPPING_AISLE_ORDER.index(aisle)
    except ValueError:
        return len(SHOPPING_AISLE_ORDER)


_AISLE_TO_CATEGORY = {
    "野菜・果物": "農産物（野菜・果物）",
    "魚介類": "水産物（魚介類）",
    "肉類": "畜産物（肉・卵・乳製品）",
    "日配品・乳製品": "畜産物（肉・卵・乳製品）",
    "常温・調味料": "調味料",
    "冷凍食品・アイス": "加工食品・その他",
    "お菓子・飲料（レジ周辺）": "飲料",
    "その他": "加工食品・その他",
}


def guess_inventory_category(name, category=""):
    """食材名から在庫カテゴリを推定する。AIは使わない。"""
    incoming = str(category or "").strip()
    if incoming in CATEGORY_LIST:
        return incoming
    aisle = to_shopping_aisle(name, incoming)
    return _AISLE_TO_CATEGORY.get(aisle, "加工食品・その他")
INVENTORY_UNIT_OPTIONS = [
    "個", "枚", "匹", "本", "缶", "瓶", "箱", "パック", "袋", "丁", "玉", "g", "ml", "切れ", "その他",
]
BASIC_SEASONING_OPTIONS = [
    "塩",
    "砂糖",
    "しょうゆ",
    "醤油",
    "みりん",
    "料理酒",
    "酒",
    "酢",
    "油",
    "こしょう",
    "豆板醤",
    "甜面醤",
    "コチュジャン",
    "味噌",
    "マヨネーズ",
    "ケチャップ",
    "めんつゆ",
    "コンソメ",
    "鶏ガラスープの素",
    "ごま油",
    "サラダ油",
    "オリーブオイル",
    "オイスターソース",
]
DEFAULT_OWNED_SEASONINGS = ["塩", "砂糖", "しょうゆ", "みりん", "料理酒", "酢", "油", "こしょう"]

HOUSEHOLD_PREFS_VERSION = 4
HOUSEHOLD_CUSTOM_ALLOWED = (
    "減塩意識（塩分控えめ）",
    "筋トレ・高タンパク",
    "糖質オフ（ロカボ）",
    "子供向け（マイルド）",
)
_HOUSEHOLD_CUSTOM_ALIASES = {
    "減塩意識（塩分控えめ）": "減塩意識（塩分控えめ）",
    "減塩意識": "減塩意識（塩分控えめ）",
    "筋トレ・高タンパク": "筋トレ・高タンパク",
    "筋トレ/高タンパク": "筋トレ・高タンパク",
    "筋トレ（高タンパク）": "筋トレ・高タンパク",
    "糖質オフ（ロカボ）": "糖質オフ（ロカボ）",
    "糖質オフ": "糖質オフ（ロカボ）",
    "ロカボ": "糖質オフ（ロカボ）",
    "低糖質": "糖質オフ（ロカボ）",
    "子供向け（マイルド）": "子供向け（マイルド）",
    "子供向け": "子供向け（マイルド）",
    "マイルド": "子供向け（マイルド）",
}
HOUSEHOLD_NG_ALLOWED = (
    "卵",
    "乳（牛乳・乳製品）",
    "小麦",
    "そば",
    "落花生（ピーナッツ）",
    "えび",
    "かに",
    "くるみ",
    "カシューナッツ",
)
_HOUSEHOLD_NG_ALIASES = {
    "卵": "卵",
    "乳": "乳（牛乳・乳製品）",
    "乳（牛乳・乳製品）": "乳（牛乳・乳製品）",
    "小麦": "小麦",
    "そば": "そば",
    "蕎麦": "そば",
    "落花生": "落花生（ピーナッツ）",
    "落花生（ピーナッツ）": "落花生（ピーナッツ）",
    "ピーナッツ": "落花生（ピーナッツ）",
    "えび": "えび",
    "かに": "かに",
    "くるみ": "くるみ",
    "カシューナッツ": "カシューナッツ",
}
_DIET_RESTRICTION_ALLOWED = (
    "卵",
    "乳",
    "小麦",
    "えび",
    "かに",
    "落花生",
    "そば",
    "くるみ",
    "カシューナッツ",
    "ヴィーガン",
)
_DIET_RESTRICTION_ALIASES = {
    "卵": "卵",
    "乳": "乳",
    "乳（牛乳・乳製品）": "乳",
    "小麦": "小麦",
    "えび": "えび",
    "かに": "かに",
    "落花生": "落花生",
    "落花生（ピーナッツ）": "落花生",
    "そば": "そば",
    "くるみ": "くるみ",
    "カシューナッツ": "カシューナッツ",
    "ヴィーガン": "ヴィーガン",
}
_RISKY_DIET_LABEL_MARKERS = (
    "離乳食",
    "幼児食",
    "介護食",
    "介護",
    "ペット共有",
    "ペット",
    "犬用取り分け",
    "猫用取り分け",
    "流動食",
)


def is_risky_diet_label(value):
    """乳幼児・介護・ペット向けなど、保存・提案から外すラベルか。"""
    text = str(value or "").strip()
    if not text:
        return False
    return any(marker in text for marker in _RISKY_DIET_LABEL_MARKERS)


def _canonicalize_household_custom(items):
    mapped = []
    for item in items or []:
        label = _HOUSEHOLD_CUSTOM_ALIASES.get(str(item or "").strip())
        if label in HOUSEHOLD_CUSTOM_ALLOWED and label not in mapped:
            mapped.append(label)
    return mapped


def _canonicalize_household_ng(items):
    mapped = []
    for item in items or []:
        label = _HOUSEHOLD_NG_ALIASES.get(str(item or "").strip())
        if label in HOUSEHOLD_NG_ALLOWED and label not in mapped:
            mapped.append(label)
    return mapped


def _canonicalize_diet_restrictions(items):
    mapped = []
    for item in items or []:
        label = _DIET_RESTRICTION_ALIASES.get(str(item or "").strip())
        if label in _DIET_RESTRICTION_ALLOWED and label not in mapped:
            mapped.append(label)
    return mapped


def _drop_risky_diet_labels(items):
    out = []
    for item in items or []:
        if is_risky_diet_label(item):
            continue
        if item not in out:
            out.append(item)
    return out


def sanitize_diet_prefs(diet_prefs):
    """diet_prefs_json からリスク項目と旧NGを取り除き、特定原材料ラベルへ揃える。テーブルは変更しない。"""
    if not isinstance(diet_prefs, dict):
        return {}
    out = dict(diet_prefs)
    out["household_custom"] = _canonicalize_household_custom(out.get("household_custom"))
    out["household_ng"] = _canonicalize_household_ng(out.get("household_ng"))
    out["diet_restrictions"] = _canonicalize_diet_restrictions(out.get("diet_restrictions"))
    out["life_stage_needs"] = []
    out["pet_share"] = []
    out["meal_styles"] = _drop_risky_diet_labels(out.get("meal_styles"))
    out["health_styles"] = _drop_risky_diet_labels(out.get("health_styles"))
    return out

_COOKING_OILS = {"油", "サラダ油", "植物油", "食用油"}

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
PRICE_ESTIMATE_VERSION = 2
# 調理完了 → 栄養ログ / 味覚プロファイル連携
MEAL_EATEN_SYNC_VERSION = 5
IMPLIED_STAPLE_VERSION = 2
GROUP_FEATURE_VERSION = 4
PREPARED_MEALS_VERSION = 1
NICKNAME_FILTER_VERSION = 1
COOK_MEMO_VERSION = 1
UX_FRICTION_VERSION = 1
QUICK_NO_EXPIRY_VERSION = 1
QUICK_PLACEHOLDER_EXPIRY_DAYS = 7
GROUP_INVITE_EXPIRE_DAYS = 7
# 名前では招待しない。招待リンクを開いて相手が許可したときだけ入る。
ALLOW_USERNAME_GROUP_INVITE = False
# サブスク未実装。課金後は get_user_subscription_plan を DB 参照に差し替える。
# いまは全員 paid 扱いなので、2人以上のグループなら献立共有できる。
SUBSCRIPTION_PLAN_PAID = "paid"
SUBSCRIPTION_PLAN_FREE = "free"
SUBSCRIPTION_DEFAULT_PLAN = SUBSCRIPTION_PLAN_PAID
DEFAULT_MONTHLY_FOOD_BUDGET = 20000
FEEDBACK_STAMP_LABELS = (
    "😋最高",
    "⏱時短",
    "👍リピ決定",
    "🥦ヘルシー",
    "👶子供に人気",
)
FEEDBACK_QUICK_COMMENTS = (
    "家族に大好評だった",
    "少し味が濃かった",
    "工程が簡単で楽だった",
    "また近いうちに作りたい",
    "食材の代用がうまくいった",
)
DIFFICULTY_CHOICES = ("簡単", "普通", "難しい")
FAVORITE_COUNT_VISIBLE_MIN = 5
INGREDIENT_UNIT_PRICES = {
    "トマト": (80, "個"),
    "ミニトマト": (198, "パック"),
    "にんじん": (50, "本"),
    "人参": (50, "本"),
    "玉ねぎ": (40, "個"),
    "じゃがいも": (40, "個"),
    "キャベツ": (150, "個"),
    "ブロッコリー": (198, "株"),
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
    "野菜・果物": 80,
    "魚介類": 250,
    "肉類": 180,
    "日配品・乳製品": 180,
    "常温・調味料": 250,
    "冷凍食品・アイス": 200,
    "お菓子・飲料（レジ周辺）": 150,
    "その他": 160,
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

# 価格表が「本・袋」のとき、レシピの ml/g/枚 をパック何個分とみなすか
INGREDIENT_PACKAGE_CONTENTS = {
    "牛乳": (1000, "ml"),
    "ヨーグルト": (400, "g"),
    "食パン": (6, "枚"),
    "パスタ": (500, "g"),
    "うどん": (200, "g"),
    "油": (1000, "ml"),
    "ごま油": (200, "ml"),
    "醤油": (500, "ml"),
    "みりん": (500, "ml"),
    "砂糖": (1000, "g"),
    "塩": (1000, "g"),
    "味噌": (500, "g"),
    "マヨネーズ": (400, "g"),
    "ケチャップ": (300, "g"),
    "チーズ": (200, "g"),
}
_RICE_TO_GRAMS = {
    "g": 1.0,
    "kg": 1000.0,
    "合": 150.0,
    "膳": 75.0,
    "杯": 75.0,
}
_PACK_PRICE_UNITS = frozenset(
    {"本", "袋", "パック", "缶", "箱", "個", "丁", "切", "切れ", "株"}
)
_RICE_PRICE_NAMES = frozenset({"米", "ご飯", "ごはん", "お米", "白米", "ライス"})


_USER_DATA_TABLES = (
    "inventory",
    "recipes",
    "purchase_history",
    "shopping_list",
    "cooking_logs",
    "daily_nutrition_logs",
    "recipe_mbti_stamps",
    "meal_eaters",
    "user_stats",
    "group_members",
    "cook_evaluations",
    "user_meal_calendars",
)
_ALLOWED_SQL_TABLES = frozenset(
    _USER_DATA_TABLES
    + (
        "users",
        "user_profiles",
        "user_profile",
        "user_api_usage",
        "monthly_featured_recipes",
        "recipe_mbti_stamps",
        "groups",
        "group_members",
        "meal_eaters",
        "user_stats",
        "group_invites",
        "cook_evaluations",
        "user_meal_calendars",
        "group_meal_calendars",
        "prepared_meals",
    )
)
_SQL_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_COLUMN_DDL_RE = re.compile(
    r"^(INTEGER|REAL|TEXT)(?: DEFAULT (?:NULL|-?\d+(?:\.\d+)?|'(?:[^']*)'))?$",
    re.IGNORECASE,
)


def _env_secret(name, default=""):
    return str(os.environ.get(name, default) or default).strip()


_DB_PATH = _env_secret("SMART_KITCHEN_DB_PATH") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "inventory.db"
)


def get_connection():
    conn = sqlite3.connect(_DB_PATH, timeout=20, check_same_thread=False)
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=20000;")
    except sqlite3.Error:
        pass
    return conn


_OWNED_SEASONINGS_OVERRIDE: ContextVar[list | None] = ContextVar(
    "owned_seasonings_override", default=None
)


def set_owned_seasonings_override(names):
    """API など Streamlit 外から常備調味料を渡す。"""
    return _OWNED_SEASONINGS_OVERRIDE.set(list(names or []))


def reset_owned_seasonings_override(token):
    _OWNED_SEASONINGS_OVERRIDE.reset(token)


def get_current_user_id():
    """ログイン中の user_id。未ログインなら None。"""
    try:
        import streamlit as st

        uid = st.session_state.get("auth_user_id")
        if uid in (None, ""):
            return None
        return int(uid)
    except Exception:
        return None


def _sql_ident(name):
    """テーブル/カラム名を許可文字だけ通し、ダブルクォートで囲む。"""
    text = str(name or "")
    if not _SQL_IDENT_RE.fullmatch(text):
        raise ValueError("invalid sql identifier")
    return '"' + text.replace('"', '""') + '"'


def _sql_table(name):
    text = str(name or "")
    if text not in _ALLOWED_SQL_TABLES:
        raise ValueError("unknown sql table")
    return _sql_ident(text)


def _sql_column_ddl(ddl):
    text = " ".join(str(ddl or "").split())
    if not _COLUMN_DDL_RE.fullmatch(text):
        raise ValueError("invalid column ddl")
    return text


def _pragma_table_info(conn, table):
    return conn.execute(f"PRAGMA table_info({_sql_table(table)})").fetchall()


def _hash_passcode(passcode, salt_hex=None):
    return hash_passcode(passcode, salt_hex=salt_hex)


def _plain_equals(left, right):
    a = str(left or "").encode("utf-8")
    b = str(right or "").encode("utf-8")
    if len(a) != len(b):
        hmac.compare_digest(a, a)
        return False
    return hmac.compare_digest(a, b)


def _users_has_column(conn, column):
    try:
        return column in {row[1] for row in _pragma_table_info(conn, "users")}
    except (sqlite3.Error, ValueError):
        return False


def _select_user_auth_row(conn, username):
    has_plain = _users_has_column(conn, "password")
    if has_plain:
        return conn.execute(
            """
            SELECT id, password_salt, password_hash, password
            FROM users WHERE username = ? COLLATE NOCASE
            """,
            (username,),
        ).fetchone()
    row = conn.execute(
        """
        SELECT id, password_salt, password_hash
        FROM users WHERE username = ? COLLATE NOCASE
        """,
        (username,),
    ).fetchone()
    if not row:
        return None
    return (row[0], row[1], row[2], None)


def _store_passcode_hash(conn, user_id, passcode):
    salt_hex, hashed = hash_passcode(passcode)
    if _users_has_column(conn, "password"):
        conn.execute(
            """
            UPDATE users
            SET password_salt = ?, password_hash = ?, password = ?
            WHERE id = ?
            """,
            (salt_hex, hashed, "", int(user_id)),
        )
        return
    conn.execute(
        "UPDATE users SET password_salt = ?, password_hash = ? WHERE id = ?",
        (salt_hex, hashed, int(user_id)),
    )


def _verify_user_passcode(passcode, salt_hex, stored_hash, plaintext=None):
    ok, needs_rehash = verify_passcode(passcode, stored_hash, salt_hex=salt_hex)
    if ok:
        return True, needs_rehash
    if plaintext and _plain_equals(plaintext, passcode):
        return True, True
    return False, False


def _claim_unassigned_rows(conn, user_id):
    """最初のユーザー登録時だけ、既存の未割り当てデータを引き継ぐ。"""
    n_users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if int(n_users or 0) != 1:
        return
    for table in _USER_DATA_TABLES:
        try:
            conn.execute(
                f"UPDATE {_sql_table(table)} SET user_id = ? WHERE user_id IS NULL",
                (int(user_id),),
            )
        except (sqlite3.Error, ValueError):
            pass
    try:
        existing = conn.execute(
            "SELECT 1 FROM user_profiles WHERE user_id = ?",
            (int(user_id),),
        ).fetchone()
        if existing:
            return
        old = conn.execute(
            "SELECT gender, age_group, activity_level FROM user_profile WHERE id = 1"
        ).fetchone()
        if old:
            conn.execute(
                """
                INSERT OR IGNORE INTO user_profiles
                (user_id, gender, age_group, activity_level, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    int(user_id),
                    old[0] or "",
                    old[1] or "",
                    old[2] or "",
                    datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                ),
            )
    except sqlite3.Error:
        pass


ANON_ID_PREFIX = "user_"
ANON_ID_LENGTH = 8
ANON_ID_ALPHABET = string.ascii_lowercase + string.digits
ANON_INTERNAL_ID_RE = re.compile(r"^user_[a-z0-9]{8}$")
_MASTER_RECIPE_CATALOG = None


def generate_anonymous_internal_id():
    """`user_` + 英数字8桁の匿名内部IDを返す。"""
    body = "".join(secrets.choice(ANON_ID_ALPHABET) for _ in range(ANON_ID_LENGTH))
    return ANON_ID_PREFIX + body


def is_anonymous_internal_id(value):
    return bool(ANON_INTERNAL_ID_RE.fullmatch(str(value or "").strip()))


def _public_nickname_error(text):
    """公開ユーザー名／ニックネームの NG 検査。通れば None。"""
    try:
        from nickname_v2 import validate_public_nickname
    except ImportError:
        return None
    try:
        validate_public_nickname(text)
        return None
    except ValueError as exc:
        return str(exc)


def _insert_user_row(conn, username, salt_hex, hashed, is_anonymous=False, email="", nickname=""):
    """users へ1行入れる。新旧スキーマの両方に対応する。"""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    _ensure_users_identity_columns(conn)
    cols = ["username", "password_salt", "password_hash", "created_at"]
    vals = [str(username), str(salt_hex), str(hashed), now]
    if _users_has_column(conn, "is_anonymous"):
        cols.append("is_anonymous")
        vals.append(1 if is_anonymous else 0)
    if _users_has_column(conn, "email"):
        cols.append("email")
        vals.append(str(email or ""))
    if _users_has_column(conn, "nickname"):
        cols.append("nickname")
        vals.append(str(nickname or ""))
    col_sql = ", ".join(_sql_ident(col) for col in cols)
    placeholders = ", ".join("?" for _ in cols)
    cur = conn.execute(
        f"INSERT INTO users ({col_sql}) VALUES ({placeholders})",
        tuple(vals),
    )
    uid = int(cur.lastrowid)
    ensure_personal_group(conn, uid, username)
    return uid, now


def _row_to_identity(row):
    if not row:
        return None
    uid, username, created_at = row[0], row[1], row[2]
    is_anonymous = False if len(row) < 4 or row[3] is None else bool(int(row[3]))
    email = "" if len(row) < 5 or row[4] is None else str(row[4] or "")
    return {
        "user_id": int(uid),
        "internal_id": str(username or ""),
        "is_anonymous": is_anonymous,
        "email": email,
        "created_at": created_at or "",
        "storage_key": "smart_kitchen_anon_id",
        "cookie_name": "sk_anon_id",
    }


def _select_user_identity_row(conn, user_id=None, internal_id=None):
    _ensure_users_identity_columns(conn)
    has_anon = _users_has_column(conn, "is_anonymous")
    has_email = _users_has_column(conn, "email")
    cols = "id, username, created_at"
    if has_anon:
        cols += ", is_anonymous"
    if has_email:
        cols += ", email"
    if user_id is not None:
        row = conn.execute(
            f"SELECT {cols} FROM users WHERE id = ?",
            (int(user_id),),
        ).fetchone()
    else:
        name = str(internal_id or "").strip()
        if not name:
            return None
        row = conn.execute(
            f"SELECT {cols} FROM users WHERE username = ? COLLATE NOCASE",
            (name,),
        ).fetchone()
    if not row:
        return None
    uid, username, created = row[0], row[1], row[2]
    anon_val = 0
    email_val = ""
    extra = list(row[3:])
    if has_anon and extra:
        anon_val = extra.pop(0)
    if has_email and extra:
        email_val = extra.pop(0)
    return _row_to_identity((uid, username, created, anon_val, email_val))


def get_user_identity(user_id=None, internal_id=None):
    """数値 user_id または内部ID（username）から身元を返す。"""
    with get_connection() as conn:
        return _select_user_identity_row(conn, user_id=user_id, internal_id=internal_id)


def create_anonymous_user():
    """匿名内部IDを発行し、users にゲスト行を追加する。"""
    with get_connection() as conn:
        _ensure_users_identity_columns(conn)
        last_error = None
        for _ in range(16):
            internal_id = generate_anonymous_internal_id()
            exists = conn.execute(
                "SELECT 1 FROM users WHERE username = ? COLLATE NOCASE",
                (internal_id,),
            ).fetchone()
            if exists:
                continue
            salt_hex, hashed = hash_passcode(secrets.token_urlsafe(32))
            try:
                uid, created = _insert_user_row(
                    conn,
                    internal_id,
                    salt_hex,
                    hashed,
                    is_anonymous=True,
                )
            except sqlite3.IntegrityError as exc:
                last_error = exc
                continue
            _claim_unassigned_rows(conn, uid)
            return {
                "user_id": uid,
                "internal_id": internal_id,
                "is_anonymous": True,
                "email": "",
                "created_at": created,
                "storage_key": "smart_kitchen_anon_id",
                "cookie_name": "sk_anon_id",
            }
        raise RuntimeError(f"failed to allocate anonymous id: {last_error}")


def restore_user_by_internal_id(internal_id):
    """Cookie / ローカルストレージの内部IDから既存ユーザーを復元する。"""
    identity = get_user_identity(internal_id=internal_id)
    if identity:
        with get_connection() as conn:
            ensure_personal_group(
                conn,
                identity.get("user_id"),
                identity.get("internal_id") or "",
            )
        return identity
    return None


def ensure_anonymous_identity(internal_id=None):
    """内部IDがあれば復元し、無ければ匿名ユーザーを新規発行する。"""
    found = restore_user_by_internal_id(internal_id)
    if found:
        return found
    return create_anonymous_user()


def upgrade_anonymous_user(user_id, username, passcode, email="", nickname=""):
    """ゲスト行を本登録（表示名＋暗証キー、任意でメール）へ昇格する。"""
    name = str(username or "").strip()
    code = str(passcode or "")
    mail = str(email or "").strip()
    nick = str(nickname or "").strip() or name
    if not name:
        return None, "表示名を入力してください。"
    if is_anonymous_internal_id(name):
        return None, "この形式の名前は内部ID用です。別の表示名にしてください。"
    if len(name) > 40:
        return None, "表示名は40文字以内にしてください。"
    nick_err = _public_nickname_error(name)
    if nick_err:
        return None, nick_err
    if nick and nick != name:
        nick_err = _public_nickname_error(nick)
        if nick_err:
            return None, nick_err
    if not code.strip():
        return None, "暗証キーを入力してください。"
    if len(code) < 4:
        return None, "暗証キーは4文字以上にしてください。"
    if mail and ("@" not in mail or "." not in mail.split("@")[-1]):
        return None, "メールアドレスの形式を確認してください。"
    uid = int(user_id)
    with get_connection() as conn:
        _ensure_users_identity_columns(conn)
        current = _select_user_identity_row(conn, user_id=uid)
        if not current:
            return None, "ゲストセッションが見つかりません。"
        if not current.get("is_anonymous"):
            return None, "このアカウントはすでに本登録済みです。"
        taken = conn.execute(
            "SELECT id FROM users WHERE username = ? COLLATE NOCASE AND id != ?",
            (name, uid),
        ).fetchone()
        if taken:
            return None, "その表示名はすでに使われています。"
        salt_hex, hashed = hash_passcode(code)
        sets = ["username = ?", "password_salt = ?", "password_hash = ?"]
        vals = [name, salt_hex, hashed]
        if _users_has_column(conn, "is_anonymous"):
            sets.append("is_anonymous = ?")
            vals.append(0)
        if _users_has_column(conn, "email"):
            sets.append("email = ?")
            vals.append(mail)
        if _users_has_column(conn, "nickname"):
            sets.append("nickname = ?")
            vals.append(nick)
        if _users_has_column(conn, "password"):
            sets.append("password = ?")
            vals.append("")
        vals.append(uid)
        conn.execute(
            f"UPDATE users SET {', '.join(sets)} WHERE id = ?",
            tuple(vals),
        )
        identity = _select_user_identity_row(conn, user_id=uid)
    return identity, None


def register_master_recipe_catalog(catalog):
    """Streamlit 側の定番レシピを FastAPI からも使えるよう登録する。"""
    global _MASTER_RECIPE_CATALOG
    try:
        _MASTER_RECIPE_CATALOG = list(catalog or [])
    except TypeError:
        _MASTER_RECIPE_CATALOG = None
    return _MASTER_RECIPE_CATALOG


def load_master_recipe_catalog():
    """登録済み、または master_catalog モジュールから定番レシピを返す。"""
    global _MASTER_RECIPE_CATALOG
    if _MASTER_RECIPE_CATALOG:
        return list(_MASTER_RECIPE_CATALOG)
    try:
        from master_catalog import MASTER_RECIPES as catalog
        _MASTER_RECIPE_CATALOG = list(catalog)
        return list(_MASTER_RECIPE_CATALOG)
    except Exception:
        return []


def login_or_register_user(username, passcode, nickname=""):
    """既存ユーザーは暗証キー照合。未登録の表示名なら新規登録してログイン。"""
    name = str(username or "").strip()
    code = str(passcode or "")
    nick = str(nickname or "").strip() or name
    if not name:
        return None, "表示名を入力してください。"
    if len(name) > 40:
        return None, "表示名は40文字以内にしてください。"
    if not code.strip():
        return None, "暗証キーを入力してください。"
    if len(code) < 4:
        return None, "暗証キーは4文字以上にしてください。"
    if is_anonymous_internal_id(name):
        return None, "この形式の名前は内部ID用です。別の表示名にしてください。"
    with get_connection() as conn:
        row = _select_user_auth_row(conn, name)
        if row:
            uid, salt_hex, stored_hash, plaintext = row
            ok, needs_rehash = _verify_user_passcode(code, salt_hex, stored_hash, plaintext)
            if not ok:
                return None, "暗証キーが違います。"
            if needs_rehash:
                _store_passcode_hash(conn, uid, code)
            nick_err = _public_nickname_error(nick)
            if nick_err:
                return None, nick_err
            if _users_has_column(conn, "nickname"):
                conn.execute(
                    "UPDATE users SET nickname = ? WHERE id = ?",
                    (nick, int(uid)),
                )
            identity = _select_user_identity_row(conn, user_id=int(uid))
            ensure_personal_group(
                conn, int(uid), (identity or {}).get("internal_id") or name
            )
            return int(uid), None
        nick_err = _public_nickname_error(name)
        if nick_err:
            return None, nick_err
        if nick != name:
            nick_err = _public_nickname_error(nick)
            if nick_err:
                return None, nick_err
        salt_hex, hashed = hash_passcode(code)
        try:
            uid, _created = _insert_user_row(
                conn, name, salt_hex, hashed, is_anonymous=False, nickname=nick
            )
            _claim_unassigned_rows(conn, uid)
        except sqlite3.IntegrityError:
            row = _select_user_auth_row(conn, name)
            if not row:
                return None, "登録に失敗しました。もう一度お試しください。"
            uid, salt_hex, stored_hash, plaintext = row
            ok, needs_rehash = _verify_user_passcode(code, salt_hex, stored_hash, plaintext)
            if not ok:
                return None, "暗証キーが違います。"
            if needs_rehash:
                _store_passcode_hash(conn, uid, code)
            return int(uid), None
    return uid, None


def get_or_create_user_id(username):
    """管理者ログイン後など、暗証キー照合なしで user_id を確保する。"""
    name = str(username or "").strip()
    if not name:
        return None
    with get_connection() as conn:
        row = conn.execute(
            "SELECT id FROM users WHERE username = ? COLLATE NOCASE",
            (name,),
        ).fetchone()
        if row:
            uid = int(row[0])
            ensure_personal_group(conn, uid, name)
            return uid
        salt_hex, hashed = hash_passcode(secrets.token_urlsafe(24))
        uid, _created = _insert_user_row(
            conn, name, salt_hex, hashed, is_anonymous=False
        )
        _claim_unassigned_rows(conn, uid)
        return uid


def list_all_users():
    """管理者用: 全ユーザーと件数。"""
    with get_connection() as conn:
        _ensure_users_identity_columns(conn)
        has_anon = _users_has_column(conn, "is_anonymous")
        cols = "id, username, created_at"
        if has_anon:
            cols += ", is_anonymous"
        rows = conn.execute(
            f"SELECT {cols} FROM users ORDER BY id"
        ).fetchall()
        out = []
        for row in rows:
            uid, name, created = row[0], row[1], row[2]
            is_anonymous = bool(int(row[3])) if has_anon and len(row) > 3 and row[3] is not None else False
            inv = conn.execute(
                "SELECT COUNT(*) FROM inventory WHERE user_id = ?", (uid,)
            ).fetchone()[0]
            rec = conn.execute(
                "SELECT COUNT(*) FROM recipes WHERE user_id = ?", (uid,)
            ).fetchone()[0]
            shop = conn.execute(
                "SELECT COUNT(*) FROM shopping_list WHERE user_id = ?", (uid,)
            ).fetchone()[0]
            out.append(
                {
                    "id": int(uid),
                    "username": name,
                    "created_at": created or "",
                    "is_anonymous": is_anonymous,
                    "inventory_count": int(inv or 0),
                    "recipe_count": int(rec or 0),
                    "shopping_count": int(shop or 0),
                }
            )
        return out


def delete_user_and_data(user_id):
    """特定ユーザーの行を関連テーブルから削除する。既存他ユーザーは触らない。"""
    uid = int(user_id)
    with get_connection() as conn:
        for table in _USER_DATA_TABLES:
            try:
                conn.execute(f"DELETE FROM {_sql_table(table)} WHERE user_id = ?", (uid,))
            except (sqlite3.Error, ValueError):
                pass
        try:
            conn.execute("DELETE FROM user_profiles WHERE user_id = ?", (uid,))
        except sqlite3.Error:
            pass
        try:
            conn.execute("DELETE FROM user_api_usage WHERE user_id = ?", (uid,))
        except sqlite3.Error:
            pass
        try:
            conn.execute(
                """
                DELETE FROM group_invites
                WHERE invited_by_user_id = ? OR accepted_by_user_id = ?
                """,
                (uid, uid),
            )
        except sqlite3.Error:
            pass
        conn.execute("DELETE FROM users WHERE id = ?", (uid,))
    return True


def get_db_path():
    return os.path.abspath(_DB_PATH)


def export_sqlite_bytes():
    """WAL 込みで一貫した SQLite バイト列を返す。"""
    src = get_connection()
    try:
        fd, tmp_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            dst = sqlite3.connect(tmp_path)
            try:
                src.backup(dst)
            finally:
                dst.close()
            with open(tmp_path, "rb") as handle:
                return handle.read()
        finally:
            try:
                os.remove(tmp_path)
            except OSError:
                pass
    finally:
        src.close()


def consume_api_quota(is_image=False):
    """本日のAPI回数を確認して加算する。上限なら (False, 警告文)。日付ごとに自動リセット。"""
    uid = get_current_user_id()
    if uid is None:
        return False, AI_LIMIT_WARNING
    today = date.today().isoformat()
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT call_count, image_count FROM user_api_usage
            WHERE user_id = ? AND usage_date = ?
            """,
            (uid, today),
        ).fetchone()
        calls = int(row[0] or 0) if row else 0
        images = int(row[1] or 0) if row else 0
        if DAILY_AI_LIMIT > 0 and calls >= DAILY_AI_LIMIT:
            return False, AI_LIMIT_WARNING
        if is_image and DAILY_IMAGE_LIMIT > 0 and images >= DAILY_IMAGE_LIMIT:
            return False, AI_IMAGE_LIMIT_WARNING
        conn.execute(
            """
            INSERT INTO user_api_usage (user_id, usage_date, call_count, image_count)
            VALUES (?, ?, 1, ?)
            ON CONFLICT(user_id, usage_date) DO UPDATE SET
                call_count = call_count + 1,
                image_count = image_count + excluded.image_count
            """,
            (uid, today, 1 if is_image else 0),
        )
    return True, None

_USER_PROFILE_EXTRA_COLUMNS = (
    ("cooking_skill", "TEXT DEFAULT '普通'"),
    ("daily_calorie_limit", "INTEGER"),
    ("recipe_feedback_json", "TEXT DEFAULT '[]'"),
    ("owned_seasonings_json", "TEXT"),
    ("diet_prefs_json", "TEXT"),
    ("calorie_target_is_manual", "INTEGER DEFAULT 0"),
    ("last_servings", "INTEGER DEFAULT 2"),
)


def _ensure_user_profile_columns(conn=None):
    """user_profiles にパーソナル設定カラムが無ければ追加する。"""
    owns_conn = conn is None
    if owns_conn:
        conn = get_connection()
    try:
        for column, ddl in _USER_PROFILE_EXTRA_COLUMNS:
            _ensure_sqlite_column(conn, "user_profiles", column, ddl)
        if owns_conn:
            conn.commit()
    finally:
        if owns_conn:
            conn.close()


def _ensure_sqlite_column(conn, table, column, ddl):
    """既存DBを壊さず、無いカラムだけ ALTER TABLE で追加する"""
    try:
        cols = [row[1] for row in _pragma_table_info(conn, table)]
        if column in cols:
            return
        conn.execute(
            f"ALTER TABLE {_sql_table(table)} ADD COLUMN {_sql_ident(column)} {_sql_column_ddl(ddl)}"
        )
    except (sqlite3.OperationalError, ValueError):
        pass


def _ensure_users_identity_columns(conn=None):
    """匿名ID・本登録フラグ。既存ユーザーは is_anonymous=0 のまま。"""
    owns_conn = conn is None
    if owns_conn:
        conn = get_connection()
    try:
        _ensure_sqlite_column(conn, "users", "is_anonymous", "INTEGER DEFAULT 0")
        _ensure_sqlite_column(conn, "users", "email", "TEXT DEFAULT ''")
        _ensure_sqlite_column(conn, "users", "nickname", "TEXT DEFAULT ''")
        if owns_conn:
            conn.commit()
    finally:
        if owns_conn:
            conn.close()


def init_db():
    with get_connection() as conn:
        # 在庫テーブル
        conn.execute("""
            CREATE TABLE IF NOT EXISTS inventory (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                quantity REAL NOT NULL DEFAULT 1.0,
                unit TEXT DEFAULT '',
                category TEXT DEFAULT '加工食品・その他',
                expiry_date DATE NOT NULL,
                created_at TEXT,
                price INTEGER DEFAULT 0
            )
        """)
        inventory_cols = [
            row[1] for row in conn.execute("PRAGMA table_info(inventory)").fetchall()
        ]
        if "price" not in inventory_cols:
            conn.execute("ALTER TABLE inventory ADD COLUMN price INTEGER DEFAULT 0")

        # レシピ履歴・お気に入りテーブル
        conn.execute("""
            CREATE TABLE IF NOT EXISTS recipes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                recipe_name TEXT NOT NULL,
                category TEXT,
                time TEXT,
                details_json TEXT NOT NULL,
                is_favorite INTEGER DEFAULT 0,
                created_at TEXT
            )
        """)
        # 食費の購入履歴
        conn.execute("""
            CREATE TABLE IF NOT EXISTS purchase_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                price INTEGER DEFAULT 0,
                category TEXT,
                purchased_at TEXT
            )
        """)
        # フェーズ3: 自動買い物リスト
        conn.execute("""
            CREATE TABLE IF NOT EXISTS shopping_list (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                item_name TEXT NOT NULL,
                category TEXT DEFAULT '加工食品・その他',
                is_bought INTEGER DEFAULT 0,
                added_reason TEXT DEFAULT '',
                created_at TEXT,
                quantity REAL DEFAULT 1,
                unit TEXT DEFAULT '個',
                package_label TEXT DEFAULT '',
                estimated_price INTEGER DEFAULT 0
            )
        """)
        _ensure_sqlite_column(conn, "shopping_list", "quantity", "REAL DEFAULT 1")
        _ensure_sqlite_column(conn, "shopping_list", "unit", "TEXT DEFAULT '個'")
        _ensure_sqlite_column(conn, "shopping_list", "package_label", "TEXT DEFAULT ''")
        _ensure_sqlite_column(conn, "shopping_list", "estimated_price", "INTEGER DEFAULT 0")
        # estimated_price 列は互換のため残す。買い物リストUIでは使わず、値は 0 のままにする。
        _ensure_sqlite_column(conn, "shopping_list", "purchase_logged", "INTEGER DEFAULT 0")
        _ensure_sqlite_column(conn, "purchase_history", "quantity", "REAL")
        _ensure_sqlite_column(conn, "purchase_history", "unit", "TEXT DEFAULT ''")
        _ensure_sqlite_column(conn, "purchase_history", "unit_price", "REAL")
        _ensure_sqlite_column(conn, "purchase_history", "origin", "TEXT DEFAULT ''")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS cooking_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                recipe_name TEXT NOT NULL,
                used_ingredients_json TEXT NOT NULL DEFAULT '[]',
                cooked_at TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS daily_nutrition_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                log_date TEXT NOT NULL,
                recipe_name TEXT NOT NULL DEFAULT '',
                calories REAL NOT NULL DEFAULT 0,
                protein_g REAL NOT NULL DEFAULT 0,
                fat_g REAL NOT NULL DEFAULT 0,
                carbohydrate_g REAL NOT NULL DEFAULT 0,
                fiber_g REAL NOT NULL DEFAULT 0,
                salt_g REAL NOT NULL DEFAULT 0,
                slot TEXT NOT NULL DEFAULT '',
                source TEXT NOT NULL DEFAULT '',
                nutrients_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT
            )
        """)
        # 栄養診断用プロフィール。既存テーブルの列や行は変更しない
        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_profile (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                gender TEXT NOT NULL DEFAULT '',
                age_group TEXT NOT NULL DEFAULT '',
                activity_level TEXT NOT NULL DEFAULT '',
                updated_at TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                password_salt TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TEXT,
                is_anonymous INTEGER NOT NULL DEFAULT 0,
                email TEXT NOT NULL DEFAULT ''
            )
        """)
        _ensure_users_identity_columns(conn)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_profiles (
                user_id INTEGER PRIMARY KEY,
                gender TEXT NOT NULL DEFAULT '',
                age_group TEXT NOT NULL DEFAULT '',
                activity_level TEXT NOT NULL DEFAULT '',
                updated_at TEXT
            )
        """)
        _ensure_sqlite_column(conn, "inventory", "has_stock", "INTEGER DEFAULT 1")
        _ensure_sqlite_column(conn, "inventory", "origin", "TEXT DEFAULT ''")
        _ensure_user_profile_columns(conn)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_api_usage (
                user_id INTEGER NOT NULL,
                usage_date TEXT NOT NULL,
                call_count INTEGER NOT NULL DEFAULT 0,
                image_count INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (user_id, usage_date)
            )
        """)
        _ensure_cook_feedback_schema(conn)
        for table in _USER_DATA_TABLES:
            _ensure_sqlite_column(conn, table, "user_id", "INTEGER")
            try:
                index_name = f"idx_{table}_user_id"
                conn.execute(
                    f"CREATE INDEX IF NOT EXISTS {_sql_ident(index_name)} "
                    f"ON {_sql_table(table)}({_sql_ident('user_id')})"
                )
            except (sqlite3.Error, ValueError):
                pass
        try:
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_daily_nutrition_logs_user_date "
                "ON daily_nutrition_logs(user_id, log_date)"
            )
        except sqlite3.Error:
            pass
        _ensure_monthly_featured_table(conn)
        _ensure_cook_feedback_schema(conn)
        _ensure_group_schema(conn)
        _backfill_personal_groups(conn)


def _ensure_cook_feedback_schema(conn):
    """食べた！評価・MBTIスタンプ用の列とテーブル。既存行は残す。"""
    for column, ddl in (
        ("stamp", "TEXT DEFAULT ''"),
        ("quick_comment", "TEXT DEFAULT ''"),
        ("difficulty", "TEXT DEFAULT ''"),
        ("memo", "TEXT DEFAULT ''"),
    ):
        _ensure_sqlite_column(conn, "cooking_logs", column, ddl)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS recipe_mbti_stamps (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            recipe_id TEXT NOT NULL,
            user_id INTEGER NOT NULL,
            mbti_type TEXT NOT NULL DEFAULT '',
            stamp_type TEXT NOT NULL DEFAULT '',
            created_at TEXT,
            UNIQUE (recipe_id, user_id, stamp_type)
        )
        """
    )
    try:
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_recipe_mbti_stamps_recipe "
            "ON recipe_mbti_stamps(recipe_id, mbti_type)"
        )
    except sqlite3.Error:
        pass


def _ensure_monthly_featured_table(conn):
    """月イチ特集は運営データ。ユーザー在庫とは別テーブルで持つ。"""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS monthly_featured_recipes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            target_month TEXT NOT NULL UNIQUE,
            recipe_id TEXT NOT NULL,
            admin_comment TEXT NOT NULL DEFAULT '',
            created_at TEXT
        )
        """
    )
    conn.execute(
        """
        INSERT OR IGNORE INTO monthly_featured_recipes
            (target_month, recipe_id, admin_comment, created_at)
        VALUES (?, ?, ?, ?)
        """,
        (
            "2026-11",
            "hamburger",
            "何度も試作して、一番ふわふわになる比率を見つけました！",
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        ),
    )


def _ensure_group_schema(conn):
    """家族グループ・調理者/喫食者。既存テーブルは ALTER / CREATE IF NOT EXISTS のみ。"""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS groups (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            created_at TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS group_members (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            group_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            role TEXT NOT NULL DEFAULT 'member',
            joined_at TEXT,
            UNIQUE (group_id, user_id)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS meal_eaters (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cooking_log_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            created_at TEXT,
            UNIQUE (cooking_log_id, user_id)
        )
        """
    )
    # バッジUIは未実装。調理完了時に裏で加算するだけ。
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS user_stats (
            user_id INTEGER PRIMARY KEY,
            cook_badge_count INTEGER DEFAULT 0,
            nutrition_badge_count INTEGER DEFAULT 0,
            food_waste_g REAL DEFAULT 0,
            saved_yen INTEGER DEFAULT 0,
            updated_at TEXT
        )
        """
    )
    _ensure_sqlite_column(conn, "groups", "household_prefs_json", "TEXT")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS user_meal_calendars (
            user_id INTEGER PRIMARY KEY,
            plan_json TEXT NOT NULL DEFAULT '{}',
            updated_at TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS group_meal_calendars (
            group_id INTEGER PRIMARY KEY,
            plan_json TEXT NOT NULL DEFAULT '{}',
            shared INTEGER NOT NULL DEFAULT 0,
            updated_by_user_id INTEGER,
            updated_at TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS group_invites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            token TEXT NOT NULL UNIQUE,
            group_id INTEGER NOT NULL,
            invited_by_user_id INTEGER NOT NULL,
            created_at TEXT,
            expires_at TEXT,
            accepted_at TEXT,
            accepted_by_user_id INTEGER,
            revoked INTEGER DEFAULT 0
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS cook_evaluations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cooking_log_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            recipe_name TEXT NOT NULL DEFAULT '',
            master_id TEXT NOT NULL DEFAULT '',
            cooked_by_user_id INTEGER,
            cooked_by_name TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pending',
            portion TEXT NOT NULL DEFAULT '',
            taste_intensity TEXT NOT NULL DEFAULT '',
            rating INTEGER,
            comment TEXT NOT NULL DEFAULT '',
            difficulty TEXT NOT NULL DEFAULT '',
            created_at TEXT,
            updated_at TEXT,
            UNIQUE (cooking_log_id, user_id)
        )
        """
    )
    _ensure_sqlite_column(conn, "cooking_logs", "cooked_by_user_id", "INTEGER")
    _ensure_sqlite_column(conn, "cooking_logs", "group_id", "INTEGER")
    try:
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_group_members_user ON group_members(user_id)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_meal_eaters_user ON meal_eaters(user_id, cooking_log_id)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_group_invites_token ON group_invites(token)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_cook_evaluations_user ON cook_evaluations(user_id, status)"
        )
    except sqlite3.Error:
        pass
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS prepared_meals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            recipe_name TEXT NOT NULL DEFAULT '',
            master_id TEXT NOT NULL DEFAULT '',
            servings_total REAL NOT NULL DEFAULT 4,
            servings_left REAL NOT NULL DEFAULT 4,
            unit TEXT NOT NULL DEFAULT '食分',
            calories_per_serving REAL NOT NULL DEFAULT 0,
            protein_g REAL NOT NULL DEFAULT 0,
            fat_g REAL NOT NULL DEFAULT 0,
            carbohydrate_g REAL NOT NULL DEFAULT 0,
            details_json TEXT NOT NULL DEFAULT '{}',
            has_stock INTEGER NOT NULL DEFAULT 1,
            created_at TEXT,
            updated_at TEXT
        )
        """
    )
    try:
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_prepared_meals_user ON prepared_meals(user_id, has_stock)"
        )
    except sqlite3.Error:
        pass
    backfill_produce_origins(conn)


def _in_clause(ids, column="user_id"):
    clean = []
    seen = set()
    for raw in ids or []:
        try:
            value = int(raw)
        except (TypeError, ValueError):
            continue
        if value in seen:
            continue
        seen.add(value)
        clean.append(value)
    if not clean:
        return "1=0", []
    placeholders = ",".join("?" for _ in clean)
    return f"{column} IN ({placeholders})", clean


def _get_user_group_id(conn, user_id):
    if user_id is None:
        return None
    row = conn.execute(
        """
        SELECT group_id FROM group_members
        WHERE user_id = ?
        ORDER BY CASE role WHEN 'admin' THEN 0 ELSE 1 END, id
        LIMIT 1
        """,
        (int(user_id),),
    ).fetchone()
    return int(row[0]) if row else None


def _family_user_ids(conn, user_id):
    if user_id is None:
        return []
    uid = int(user_id)
    try:
        _ensure_group_schema(conn)
        gid = _get_user_group_id(conn, uid)
        if not gid:
            return [uid]
        rows = conn.execute(
            "SELECT user_id FROM group_members WHERE group_id = ?",
            (gid,),
        ).fetchall()
        ids = [int(row[0]) for row in rows if row and row[0] is not None]
        return ids or [uid]
    except sqlite3.Error:
        return [uid]


def _id_and_family(conn, row_id, user_id):
    clause, params = _in_clause(_family_user_ids(conn, user_id))
    return f"id = ? AND {clause}", [int(row_id), *params]


def ensure_personal_group(conn, user_id, username=""):
    """未所属なら 1人グループを作り、そのユーザーを admin にする。"""
    if user_id is None:
        return None
    uid = int(user_id)
    _ensure_group_schema(conn)
    existing = _get_user_group_id(conn, uid)
    if existing:
        _ensure_user_stats_row(conn, uid)
        return existing
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    label = str(username or "").strip() or f"user_{uid}"
    if is_anonymous_internal_id(label):
        label = "ゲスト"
    cur = conn.execute(
        "INSERT INTO groups (name, created_at) VALUES (?, ?)",
        (f"{label}のグループ", now),
    )
    group_id = int(cur.lastrowid)
    conn.execute(
        """
        INSERT INTO group_members (group_id, user_id, role, joined_at)
        VALUES (?, ?, 'admin', ?)
        """,
        (group_id, uid, now),
    )
    _ensure_user_stats_row(conn, uid)
    return group_id


def _backfill_personal_groups(conn):
    try:
        rows = conn.execute("SELECT id, username FROM users").fetchall()
    except sqlite3.Error:
        return
    for row in rows:
        try:
            ensure_personal_group(conn, int(row[0]), row[1] or "")
        except (TypeError, ValueError, sqlite3.Error):
            continue


def _ensure_user_stats_row(conn, user_id):
    conn.execute(
        """
        INSERT INTO user_stats (user_id, updated_at)
        VALUES (?, ?)
        ON CONFLICT(user_id) DO NOTHING
        """,
        (int(user_id), datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
    )


def _user_display_name(conn, user_id):
    try:
        has_anon = _users_has_column(conn, "is_anonymous")
        has_nick = _users_has_column(conn, "nickname")
        cols = ["username"]
        if has_anon:
            cols.append("is_anonymous")
        if has_nick:
            cols.append("nickname")
        row = conn.execute(
            f"SELECT {', '.join(cols)} FROM users WHERE id = ?",
            (int(user_id),),
        ).fetchone()
    except sqlite3.Error:
        return f"ユーザー{user_id}"
    if not row:
        return f"ユーザー{user_id}"
    name = str(row[0] or "").strip()
    extra = list(row[1:])
    anon = False
    if has_anon and extra:
        raw_anon = extra.pop(0)
        try:
            anon = bool(int(raw_anon))
        except (TypeError, ValueError):
            anon = False
    nick = str(extra.pop(0) or "").strip() if has_nick and extra else ""
    if anon or is_anonymous_internal_id(name):
        return "ゲスト"
    return nick or name or f"ユーザー{user_id}"


def get_current_group_info():
    """ログイン中ユーザーのグループとメンバー。"""
    uid = get_current_user_id()
    empty = {
        "group_id": None,
        "group_name": "",
        "role": "",
        "members": [],
        "is_admin": False,
    }
    if uid is None:
        return empty
    with get_connection() as conn:
        _ensure_group_schema(conn)
        identity = _select_user_identity_row(conn, user_id=uid)
        username = (identity or {}).get("internal_id") or ""
        group_id = ensure_personal_group(conn, uid, username)
        if not group_id:
            return empty
        group_row = conn.execute(
            "SELECT name FROM groups WHERE id = ?",
            (group_id,),
        ).fetchone()
        role_row = conn.execute(
            "SELECT role FROM group_members WHERE group_id = ? AND user_id = ?",
            (group_id, uid),
        ).fetchone()
        members = []
        for row in conn.execute(
            """
            SELECT user_id, role, joined_at
            FROM group_members
            WHERE group_id = ?
            ORDER BY CASE role WHEN 'admin' THEN 0 ELSE 1 END, id
            """,
            (group_id,),
        ).fetchall():
            members.append(
                {
                    "user_id": int(row[0]),
                    "role": row[1] or "member",
                    "joined_at": row[2] or "",
                    "display_name": _user_display_name(conn, row[0]),
                    "is_self": int(row[0]) == int(uid),
                }
            )
        role = (role_row[0] if role_row else "admin") or "admin"
        return {
            "group_id": int(group_id),
            "group_name": (group_row[0] if group_row else "") or "",
            "role": role,
            "members": members,
            "is_admin": role == "admin",
        }


def list_current_group_members():
    return list(get_current_group_info().get("members") or [])


def get_user_subscription_plan(user_id=None):
    """将来の課金プラン。未実装中は全員 paid。"""
    if user_id is None:
        user_id = get_current_user_id()
    if user_id is None:
        return SUBSCRIPTION_PLAN_FREE
    return SUBSCRIPTION_DEFAULT_PLAN


def group_calendar_share_status():
    """献立共有ができるか。全員が有料プランかつ2人以上のとき True。"""
    info = get_current_group_info()
    members = list(info.get("members") or [])
    unpaid = [
        member
        for member in members
        if get_user_subscription_plan(member.get("user_id")) != SUBSCRIPTION_PLAN_PAID
    ]
    member_count = len(members)
    allowed = member_count >= 2 and not unpaid
    reason = ""
    if member_count < 2:
        reason = "家族が2人以上いると、献立カレンダーを任意で共有できます。"
    elif unpaid:
        reason = "グループ全員が有料プランのときだけ、献立カレンダーを共有できます。"
    return {
        "allowed": allowed,
        "member_count": member_count,
        "unpaid_count": len(unpaid),
        "reason": reason,
        "group_id": info.get("group_id"),
    }


def _default_household_prefs():
    return {
        "owned_seasonings": list(DEFAULT_OWNED_SEASONINGS),
        "monthly_food_budget": DEFAULT_MONTHLY_FOOD_BUDGET,
        "household_ng": [],
        "household_custom": [],
        "allergies": "",
    }


def _normalize_household_prefs(raw):
    base = _default_household_prefs()
    data = raw if isinstance(raw, dict) else {}
    owned = data.get("owned_seasonings")
    if not isinstance(owned, list) or not owned:
        owned = list(base["owned_seasonings"])
    try:
        budget = int(data.get("monthly_food_budget") or DEFAULT_MONTHLY_FOOD_BUDGET)
    except (TypeError, ValueError):
        budget = DEFAULT_MONTHLY_FOOD_BUDGET
    if budget < 0:
        budget = 0
    diet = sanitize_diet_prefs(
        {
            "household_ng": data.get("household_ng") or [],
            "household_custom": data.get("household_custom") or [],
        }
    )
    return {
        "owned_seasonings": [str(x).strip() for x in owned if str(x).strip()],
        "monthly_food_budget": budget,
        "household_ng": list(diet.get("household_ng") or []),
        "household_custom": list(diet.get("household_custom") or []),
        "allergies": str(data.get("allergies") or "").strip(),
    }


def _household_prefs_from_profile_fields(owned_json, diet_json):
    owned = None
    try:
        parsed = json.loads(owned_json) if owned_json else None
        if isinstance(parsed, list):
            owned = parsed
    except (TypeError, json.JSONDecodeError):
        owned = None
    diet = {}
    try:
        parsed_diet = json.loads(diet_json) if diet_json else None
        if isinstance(parsed_diet, dict):
            diet = sanitize_diet_prefs(parsed_diet)
    except (TypeError, json.JSONDecodeError):
        diet = {}
    try:
        budget = int(diet.get("monthly_food_budget") or DEFAULT_MONTHLY_FOOD_BUDGET)
    except (TypeError, ValueError):
        budget = DEFAULT_MONTHLY_FOOD_BUDGET
    return _normalize_household_prefs(
        {
            "owned_seasonings": owned,
            "monthly_food_budget": budget,
            "household_ng": diet.get("household_ng") or [],
            "household_custom": diet.get("household_custom") or [],
            "allergies": diet.get("allergies") or "",
        }
    )


def _seed_household_prefs_from_members(conn, group_id):
    rows = conn.execute(
        """
        SELECT gm.role, p.owned_seasonings_json, p.diet_prefs_json
        FROM group_members gm
        LEFT JOIN user_profiles p ON p.user_id = gm.user_id
        WHERE gm.group_id = ?
        ORDER BY CASE gm.role WHEN 'admin' THEN 0 ELSE 1 END, gm.id
        """,
        (int(group_id),),
    ).fetchall()
    for row in rows:
        owned_json = row[1] if row and len(row) > 1 else None
        diet_json = row[2] if row and len(row) > 2 else None
        if not owned_json and not diet_json:
            continue
        prefs = _household_prefs_from_profile_fields(owned_json, diet_json)
        has_custom = (
            prefs.get("household_ng")
            or prefs.get("household_custom")
            or prefs.get("allergies")
            or (
                prefs.get("owned_seasonings")
                and prefs.get("owned_seasonings") != list(DEFAULT_OWNED_SEASONINGS)
            )
            or int(prefs.get("monthly_food_budget") or 0) != DEFAULT_MONTHLY_FOOD_BUDGET
        )
        if has_custom or owned_json or diet_json:
            return prefs
    return _default_household_prefs()


def load_household_prefs():
    """グループ共通の調味料・予算・NG・世帯カスタム。"""
    uid = get_current_user_id()
    defaults = _default_household_prefs()
    if uid is None:
        return defaults
    with get_connection() as conn:
        _ensure_group_schema(conn)
        identity = _select_user_identity_row(conn, user_id=uid)
        username = (identity or {}).get("internal_id") or ""
        gid = ensure_personal_group(conn, uid, username)
        if not gid:
            return defaults
        row = conn.execute(
            "SELECT household_prefs_json FROM groups WHERE id = ?",
            (gid,),
        ).fetchone()
        raw = None
        if row and row[0]:
            try:
                raw = json.loads(row[0])
            except (TypeError, json.JSONDecodeError):
                raw = None
        if isinstance(raw, dict) and raw:
            return _normalize_household_prefs(raw)
        seeded = _seed_household_prefs_from_members(conn, gid)
        conn.execute(
            "UPDATE groups SET household_prefs_json = ? WHERE id = ?",
            (json.dumps(seeded, ensure_ascii=False), gid),
        )
        return seeded


def save_household_prefs(prefs):
    """グループ共通の世帯設定を保存する。"""
    uid = get_current_user_id()
    if uid is None:
        return False
    payload = _normalize_household_prefs(prefs)
    with get_connection() as conn:
        _ensure_group_schema(conn)
        identity = _select_user_identity_row(conn, user_id=uid)
        username = (identity or {}).get("internal_id") or ""
        gid = ensure_personal_group(conn, uid, username)
        if not gid:
            return False
        conn.execute(
            "UPDATE groups SET household_prefs_json = ? WHERE id = ?",
            (json.dumps(payload, ensure_ascii=False), gid),
        )
    return payload


def _json_dumps_calendar(plan):
    def _default(obj):
        if isinstance(obj, datetime):
            return obj.strftime("%Y-%m-%d %H:%M:%S")
        if isinstance(obj, date):
            return obj.isoformat()
        return str(obj)

    return json.dumps(plan if isinstance(plan, dict) else {}, ensure_ascii=False, default=_default)


def _json_loads_calendar(text):
    try:
        parsed = json.loads(text or "")
    except (TypeError, json.JSONDecodeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def load_meal_calendar_state():
    """個人の献立、または共有中ならグループの献立。"""
    uid = get_current_user_id()
    empty = {
        "plan": None,
        "shared": False,
        "sync_token": "",
        "source": "none",
        "allowed": False,
        "reason": "",
    }
    if uid is None:
        return empty
    share = group_calendar_share_status()
    with get_connection() as conn:
        _ensure_group_schema(conn)
        gid = _get_user_group_id(conn, uid)
        group_row = None
        if gid:
            group_row = conn.execute(
                """
                SELECT plan_json, shared, updated_at, updated_by_user_id
                FROM group_meal_calendars WHERE group_id = ?
                """,
                (gid,),
            ).fetchone()
        user_row = conn.execute(
            "SELECT plan_json, updated_at FROM user_meal_calendars WHERE user_id = ?",
            (uid,),
        ).fetchone()
        shared = bool(
            group_row
            and int(group_row[1] or 0) == 1
            and share.get("allowed")
        )
        if shared:
            plan = _json_loads_calendar(group_row[0])
            token = f"g:{gid}:{group_row[2] or ''}"
            return {
                "plan": plan if plan else None,
                "shared": True,
                "sync_token": token,
                "source": "group",
                "allowed": True,
                "reason": share.get("reason") or "",
            }
        plan = _json_loads_calendar(user_row[0]) if user_row else None
        token = f"u:{uid}:{(user_row[1] if user_row else '')}"
        return {
            "plan": plan if plan else None,
            "shared": False,
            "sync_token": token,
            "source": "user",
            "allowed": bool(share.get("allowed")),
            "reason": share.get("reason") or "",
        }


def save_meal_calendar(plan, shared=None):
    """献立を個人保存し、共有ONならグループにも書く。"""
    uid = get_current_user_id()
    if uid is None:
        return load_meal_calendar_state()
    share = group_calendar_share_status()
    want_shared = bool(shared) and bool(share.get("allowed"))
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    has_plan = isinstance(plan, dict)
    payload = _json_dumps_calendar(plan) if has_plan else None
    with get_connection() as conn:
        _ensure_group_schema(conn)
        identity = _select_user_identity_row(conn, user_id=uid)
        username = (identity or {}).get("internal_id") or ""
        gid = ensure_personal_group(conn, uid, username)
        if has_plan:
            conn.execute(
                """
                INSERT INTO user_meal_calendars (user_id, plan_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    plan_json = excluded.plan_json,
                    updated_at = excluded.updated_at
                """,
                (uid, payload, now),
            )
        if gid:
            existing = conn.execute(
                "SELECT plan_json FROM group_meal_calendars WHERE group_id = ?",
                (gid,),
            ).fetchone()
            if want_shared:
                if payload is None:
                    if existing:
                        body = existing[0] or "{}"
                    else:
                        user_row = conn.execute(
                            "SELECT plan_json FROM user_meal_calendars WHERE user_id = ?",
                            (uid,),
                        ).fetchone()
                        body = (user_row[0] if user_row else None) or "{}"
                else:
                    body = payload
                conn.execute(
                    """
                    INSERT INTO group_meal_calendars (
                        group_id, plan_json, shared, updated_by_user_id, updated_at
                    )
                    VALUES (?, ?, 1, ?, ?)
                    ON CONFLICT(group_id) DO UPDATE SET
                        plan_json = excluded.plan_json,
                        shared = 1,
                        updated_by_user_id = excluded.updated_by_user_id,
                        updated_at = excluded.updated_at
                    """,
                    (gid, body, uid, now),
                )
            elif existing:
                conn.execute(
                    """
                    UPDATE group_meal_calendars
                    SET shared = 0, updated_at = ?, updated_by_user_id = ?
                    WHERE group_id = ?
                    """,
                    (now, uid, gid),
                )
    return load_meal_calendar_state()


def _move_user_to_group(conn, user_id, group_id, role="member"):
    """所属グループを移す。空になった旧グループは削除する。"""
    uid = int(user_id)
    gid = int(group_id)
    already = conn.execute(
        "SELECT 1 FROM group_members WHERE group_id = ? AND user_id = ?",
        (gid, uid),
    ).fetchone()
    if already:
        return False
    old_gid = _get_user_group_id(conn, uid)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute("DELETE FROM group_members WHERE user_id = ?", (uid,))
    if old_gid and int(old_gid) != gid:
        leftover = conn.execute(
            "SELECT COUNT(*) FROM group_members WHERE group_id = ?",
            (old_gid,),
        ).fetchone()[0]
        if int(leftover or 0) == 0:
            conn.execute("DELETE FROM groups WHERE id = ?", (old_gid,))
        else:
            _promote_group_admin_if_needed(conn, old_gid)
    conn.execute(
        """
        INSERT INTO group_members (group_id, user_id, role, joined_at)
        VALUES (?, ?, ?, ?)
        """,
        (gid, uid, role or "member", now),
    )
    _ensure_user_stats_row(conn, uid)
    return True


def _parse_sqlite_dt(value):
    text = str(value or "").strip()[:19]
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def _invite_is_expired(expires_at):
    expiry = _parse_sqlite_dt(expires_at)
    if expiry is None:
        return True
    return datetime.now() > expiry


def create_group_invite():
    """管理者が共有用の招待トークンを発行する。ユーザー名では入れない。"""
    admin_id = get_current_user_id()
    if admin_id is None:
        return {"ok": False, "message": "ログインしてください。"}
    with get_connection() as conn:
        _ensure_group_schema(conn)
        info_row = conn.execute(
            "SELECT username FROM users WHERE id = ?",
            (admin_id,),
        ).fetchone()
        ensure_personal_group(conn, admin_id, (info_row[0] if info_row else "") or "")
        group_id = _get_user_group_id(conn, admin_id)
        if not group_id:
            return {"ok": False, "message": "グループを用意できませんでした。"}
        role_row = conn.execute(
            "SELECT role FROM group_members WHERE group_id = ? AND user_id = ?",
            (group_id, admin_id),
        ).fetchone()
        if not role_row or role_row[0] != "admin":
            return {"ok": False, "message": "招待リンクを作れるのは管理者だけです。"}
        now = datetime.now()
        expires = now + timedelta(days=GROUP_INVITE_EXPIRE_DAYS)
        now_s = now.strftime("%Y-%m-%d %H:%M:%S")
        expires_s = expires.strftime("%Y-%m-%d %H:%M:%S")
        token = ""
        for _ in range(8):
            token = secrets.token_urlsafe(18)
            try:
                conn.execute(
                    """
                    INSERT INTO group_invites (
                        token, group_id, invited_by_user_id, created_at, expires_at, revoked
                    ) VALUES (?, ?, ?, ?, ?, 0)
                    """,
                    (token, group_id, int(admin_id), now_s, expires_s),
                )
                break
            except sqlite3.IntegrityError:
                token = ""
        if not token:
            return {"ok": False, "message": "招待リンクを作れませんでした。"}
        group_row = conn.execute(
            "SELECT name FROM groups WHERE id = ?",
            (group_id,),
        ).fetchone()
        return {
            "ok": True,
            "token": token,
            "group_id": int(group_id),
            "group_name": (group_row[0] if group_row else "") or "",
            "expires_at": expires_s,
            "message": "招待リンクを作りました。LINEなどで共有してください。",
        }


def peek_group_invite(token):
    """参加前に招待の中身を見る。トークンは消費しない。"""
    raw = str(token or "").strip()
    empty = {
        "ok": False,
        "reason": "not_found",
        "token": raw,
        "group_id": None,
        "group_name": "",
        "inviter_name": "",
        "inviter_id": None,
        "expires_at": "",
        "expired": True,
        "already_member": False,
        "own_invite": False,
    }
    if not raw:
        return empty
    uid = get_current_user_id()
    with get_connection() as conn:
        _ensure_group_schema(conn)
        row = conn.execute(
            """
            SELECT token, group_id, invited_by_user_id, expires_at, revoked
            FROM group_invites
            WHERE token = ?
            """,
            (raw,),
        ).fetchone()
        if not row:
            return empty
        revoked = 0
        try:
            revoked = int(row[4] or 0)
        except (TypeError, ValueError):
            revoked = 0
        expired = _invite_is_expired(row[3]) or bool(revoked)
        group_row = conn.execute(
            "SELECT name FROM groups WHERE id = ?",
            (row[1],),
        ).fetchone()
        already = False
        own_invite = False
        if uid is not None:
            own_invite = int(row[2]) == int(uid)
            already = bool(
                conn.execute(
                    "SELECT 1 FROM group_members WHERE group_id = ? AND user_id = ?",
                    (row[1], int(uid)),
                ).fetchone()
            )
        reason = ""
        if revoked:
            reason = "revoked"
        elif expired:
            reason = "expired"
        return {
            "ok": True,
            "reason": reason,
            "token": row[0],
            "group_id": int(row[1]),
            "group_name": (group_row[0] if group_row else "") or "",
            "inviter_name": _user_display_name(conn, row[2]),
            "inviter_id": int(row[2]),
            "expires_at": row[3] or "",
            "expired": expired,
            "already_member": already,
            "own_invite": own_invite,
        }


def accept_group_invite(token):
    """リンクを開いた本人が許可したときだけグループに入る。"""
    uid = get_current_user_id()
    if uid is None:
        return False, "先にアプリを開いてください。"
    info = peek_group_invite(token)
    if not info.get("ok"):
        return False, "招待リンクが見つかりません。新しいリンクを送ってもらってください。"
    if info.get("expired"):
        if info.get("reason") == "revoked":
            return False, "この招待リンクは無効です。"
        return False, "この招待リンクの期限が切れています。新しいリンクを送ってもらってください。"
    if info.get("own_invite"):
        return False, "自分で作った招待リンクでは参加できません。相手に共有してください。"
    if info.get("already_member"):
        return True, "すでにこのグループに参加しています。"
    with get_connection() as conn:
        _ensure_group_schema(conn)
        _move_user_to_group(conn, uid, info["group_id"], role="member")
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            """
            UPDATE group_invites
            SET accepted_at = ?, accepted_by_user_id = ?
            WHERE token = ?
            """,
            (now, int(uid), str(token or "").strip()),
        )
        label = info.get("group_name") or "グループ"
    return True, f"「{label}」に参加しました。冷蔵庫と買い物リストを共有します。"


def invite_user_to_current_group(target_username):
    """管理者のみ。既存ユーザーを自分のグループへ移す。テストプレイ用。"""
    if not ALLOW_USERNAME_GROUP_INVITE:
        return False, "ユーザー名では招待できません。招待リンクを共有してください。"
    admin_id = get_current_user_id()
    name = str(target_username or "").strip()
    if admin_id is None:
        return False, "ログインしてください。"
    if not name:
        return False, "招待するユーザー名を入力してください。"
    with get_connection() as conn:
        _ensure_group_schema(conn)
        info_row = conn.execute(
            "SELECT username FROM users WHERE id = ?",
            (admin_id,),
        ).fetchone()
        ensure_personal_group(conn, admin_id, (info_row[0] if info_row else "") or "")
        group_id = _get_user_group_id(conn, admin_id)
        role_row = conn.execute(
            "SELECT role FROM group_members WHERE group_id = ? AND user_id = ?",
            (group_id, admin_id),
        ).fetchone()
        if not role_row or role_row[0] != "admin":
            return False, "グループへ招待できるのは管理者だけです。"
        target = _select_user_identity_row(conn, internal_id=name)
        if not target:
            return False, "そのユーザー名は見つかりません。先に相手がアカウントを作ってください。"
        target_id = int(target["user_id"])
        if target_id == int(admin_id):
            return False, "自分自身は招待できません。"
        already = conn.execute(
            "SELECT 1 FROM group_members WHERE group_id = ? AND user_id = ?",
            (group_id, target_id),
        ).fetchone()
        if already:
            return True, f"{_user_display_name(conn, target_id)} はすでにこのグループです。"
        _move_user_to_group(conn, target_id, group_id, role="member")
        label = _user_display_name(conn, target_id)
    return True, f"{label} をグループに追加しました。冷蔵庫と買い物リストを共有します。"


def _promote_group_admin_if_needed(conn, group_id):
    admins = conn.execute(
        "SELECT COUNT(*) FROM group_members WHERE group_id = ? AND role = 'admin'",
        (group_id,),
    ).fetchone()[0]
    if int(admins or 0) > 0:
        return
    row = conn.execute(
        "SELECT user_id FROM group_members WHERE group_id = ? ORDER BY id LIMIT 1",
        (group_id,),
    ).fetchone()
    if row:
        conn.execute(
            "UPDATE group_members SET role = 'admin' WHERE group_id = ? AND user_id = ?",
            (group_id, int(row[0])),
        )


def get_user_stats(user_id=None):
    uid = int(user_id) if user_id is not None else get_current_user_id()
    empty = {
        "user_id": uid,
        "cook_badge_count": 0,
        "nutrition_badge_count": 0,
        "food_waste_g": 0.0,
        "saved_yen": 0,
    }
    if uid is None:
        return empty
    with get_connection() as conn:
        _ensure_group_schema(conn)
        _ensure_user_stats_row(conn, uid)
        row = conn.execute(
            """
            SELECT cook_badge_count, nutrition_badge_count, food_waste_g, saved_yen
            FROM user_stats WHERE user_id = ?
            """,
            (uid,),
        ).fetchone()
    if not row:
        return empty
    return {
        "user_id": uid,
        "cook_badge_count": int(row[0] or 0),
        "nutrition_badge_count": int(row[1] or 0),
        "food_waste_g": float(row[2] or 0),
        "saved_yen": int(row[3] or 0),
    }


def _bump_cook_achievements(conn, user_id, food_waste_g=0, saved_yen=0):
    """調理実績の裏データ。バッジ画面は後から載せる。"""
    _ensure_user_stats_row(conn, user_id)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        """
        UPDATE user_stats SET
            cook_badge_count = cook_badge_count + 1,
            food_waste_g = food_waste_g + ?,
            saved_yen = saved_yen + ?,
            updated_at = ?
        WHERE user_id = ?
        """,
        (float(food_waste_g or 0), int(saved_yen or 0), now, int(user_id)),
    )


def _bump_nutrition_badge(conn, user_id):
    """喫食実績の裏データ。バッジ画面は後から載せる。"""
    _ensure_user_stats_row(conn, user_id)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        """
        UPDATE user_stats SET
            nutrition_badge_count = nutrition_badge_count + 1,
            updated_at = ?
        WHERE user_id = ?
        """,
        (now, int(user_id)),
    )


def normalize_featured_month(year_month=None):
    """'2026-11' 形式に揃える。未指定なら実行中の年月。"""
    if year_month in (None, ""):
        return datetime.now().strftime("%Y-%m")
    if isinstance(year_month, datetime):
        return year_month.strftime("%Y-%m")
    if isinstance(year_month, date):
        return year_month.strftime("%Y-%m")
    text = str(year_month).strip().replace("/", "-")
    found = re.match(r"^(\d{4})-(\d{1,2})", text)
    if found:
        return f"{found.group(1)}-{int(found.group(2)):02d}"
    found = re.match(r"^(\d{4})年(\d{1,2})月", text)
    if found:
        return f"{found.group(1)}-{int(found.group(2)):02d}"
    return datetime.now().strftime("%Y-%m")


def _recipe_from_catalog(catalog, recipe_id):
    rid = str(recipe_id or "").strip()
    if not rid or catalog is None:
        return None
    if isinstance(catalog, dict):
        hit = catalog.get(rid)
        return hit if isinstance(hit, dict) else None
    try:
        items = list(catalog)
    except TypeError:
        return None
    for item in items:
        if isinstance(item, dict) and str(item.get("id") or "") == rid:
            return item
    return None


def get_monthly_featured_recipe(year_month=None, catalog=None):
    """指定月（未指定なら今月）の特集レシピを1件返す。無ければ None。

    戻り値は target_month / recipe_id / admin_comment に加え、
    catalog があればレシピ名と詳細を載せる。
    """
    if catalog is None:
        catalog = load_master_recipe_catalog()
    month = normalize_featured_month(year_month)
    query = """
        SELECT target_month, recipe_id, admin_comment
        FROM monthly_featured_recipes
        WHERE target_month = ?
        LIMIT 1
    """
    with get_connection() as conn:
        try:
            row = conn.execute(query, (month,)).fetchone()
        except sqlite3.Error:
            try:
                _ensure_monthly_featured_table(conn)
                row = conn.execute(query, (month,)).fetchone()
            except sqlite3.Error:
                return None
    if not row:
        return None
    target_month, recipe_id, admin_comment = row[0], row[1], row[2]
    recipe = _recipe_from_catalog(catalog, recipe_id)
    return {
        "target_month": str(target_month or month),
        "recipe_id": str(recipe_id or ""),
        "admin_comment": str(admin_comment or ""),
        "recipe_name": str((recipe or {}).get("name") or recipe_id or ""),
        "recipe": recipe,
    }


def _json_safe(value):
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {str(key): _json_safe(val) for key, val in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return str(value)


def featured_recipe_api_payload(year_month=None, catalog=None):
    """FastAPI 用。特集1件を JSON 互換 dict で返す。無ければ None。"""
    hit = get_monthly_featured_recipe(year_month, catalog=catalog)
    if not hit:
        return None
    details = hit.get("recipe")
    return {
        "target_month": hit.get("target_month") or "",
        "recipe_id": hit.get("recipe_id") or "",
        "recipe_name": hit.get("recipe_name") or "",
        "admin_comment": hit.get("admin_comment") or "",
        "recipe_details": _json_safe(details) if details else None,
    }

def parse_price(val):
    """金額を整数円に変換する"""
    try:
        return max(0, int(float(str(val).replace(",", "").replace("円", "").strip() or 0)))
    except Exception:
        return 0

def _stored_unit_price(price, quantity, unit=""):
    """合計金額と数量から保存用の単価を出す。重量は 100g、液量は 100ml、それ以外は 1 単位。"""
    total = parse_price(price)
    try:
        qty = float(quantity)
    except (TypeError, ValueError):
        qty = 0.0
    if total <= 0 or qty <= 0:
        return 0.0
    nu = normalize_unit(unit)
    if nu == "g":
        basis = qty / 100.0
    elif nu == "kg":
        basis = qty * 10.0
    elif nu == "ml":
        basis = qty / 100.0
    elif nu == "L":
        basis = qty * 10.0
    else:
        basis = qty
    if basis <= 0:
        return 0.0
    return round(total / basis, 4)


def add_purchase_history(name, price, category, purchased_at=None, quantity=None, unit="", origin=""):
    """支出履歴を保存。数量と単位があれば単価も残す。"""
    uid = get_current_user_id()
    if uid is None:
        return
    if purchased_at is None:
        purchased_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    name, origin_val = split_ingredient_origin(name, origin)
    qty_val = _parse_optional_quantity(quantity) if quantity not in (None, "") else None
    unit_val = str(unit or "").strip()
    unit_price = _stored_unit_price(price, qty_val, unit_val) if qty_val else 0.0
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO purchase_history
                (name, price, category, purchased_at, user_id, quantity, unit, unit_price, origin)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                name,
                parse_price(price),
                category,
                purchased_at,
                uid,
                qty_val,
                unit_val,
                unit_price,
                origin_val,
            ),
        )

def delete_purchase_history(item_id):
    uid = get_current_user_id()
    if uid is None:
        return
    with get_connection() as conn:
        where, params = _id_and_family(conn, item_id, uid)
        conn.execute(f"DELETE FROM purchase_history WHERE {where}", params)

def update_purchase_price(item_id, price):
    uid = get_current_user_id()
    if uid is None:
        return
    price_val = parse_price(price)
    with get_connection() as conn:
        qty = None
        unit = ""
        where, params = _id_and_family(conn, item_id, uid)
        try:
            row = conn.execute(
                f"SELECT quantity, unit FROM purchase_history WHERE {where}",
                params,
            ).fetchone()
            if row:
                qty, unit = row[0], row[1]
        except sqlite3.Error:
            row = None
        try:
            conn.execute(
                f"""
                UPDATE purchase_history
                SET price = ?, unit_price = ?
                WHERE {where}
                """,
                (
                    price_val,
                    _stored_unit_price(price_val, qty, unit),
                    *params,
                ),
            )
        except sqlite3.Error:
            conn.execute(
                f"UPDATE purchase_history SET price = ? WHERE {where}",
                (price_val, *params),
            )

def _name_hits_exclude_list(name, exclude_names):
    cleaned = _normalize_shopping_name(clean_ingredient_name(name) or name)
    if not cleaned:
        return True
    for raw in exclude_names or []:
        other = _normalize_shopping_name(clean_ingredient_name(raw) or raw)
        if other and cleaned == other:
            return True
    return False


def get_frequent_purchase_names(limit=8, exclude_names=None):
    """特定ユーザーの登録・購入回数が多い食材。定番チェック品は除外する。"""
    uid = get_current_user_id()
    try:
        cap = int(limit or 8)
    except (TypeError, ValueError):
        cap = 8
    cap = max(5, min(cap, 10))
    empty = []
    if uid is None:
        return empty
    with get_connection() as conn:
        clause, params = _in_clause(_family_user_ids(conn, uid))
        query = f"""
            SELECT name, category, COUNT(*) AS cnt, MAX(purchased_at) AS last_at
            FROM purchase_history
            WHERE {clause} AND IFNULL(name, '') != ''
            GROUP BY name
            ORDER BY cnt DESC, last_at DESC
            LIMIT 80
        """
        try:
            rows = conn.execute(query, params).fetchall()
        except sqlite3.Error:
            return empty
    merged = []
    for raw_name, category, cnt, last_at in rows:
        name = clean_ingredient_name(raw_name) or str(raw_name or "").strip()
        if not name or _name_hits_exclude_list(name, exclude_names):
            continue
        try:
            count = int(cnt or 0)
        except (TypeError, ValueError):
            count = 0
        found = None
        for item in merged:
            if names_match_ingredient(item["name"], name):
                found = item
                break
        if found is None:
            merged.append(
                {
                    "name": name,
                    "count": count,
                    "last_at": last_at or "",
                    "category": guess_inventory_category(name, category),
                    "_best_count": count,
                }
            )
            continue
        found["count"] += count
        if count > int(found.get("_best_count") or 0):
            found["name"] = name
            found["category"] = guess_inventory_category(name, category)
            found["_best_count"] = count
        if str(last_at or "") > str(found.get("last_at") or ""):
            found["last_at"] = last_at or ""
    merged.sort(
        key=lambda item: (int(item.get("count") or 0), str(item.get("last_at") or "")),
        reverse=True,
    )
    out = []
    for item in merged[:cap]:
        out.append(
            {
                "name": item["name"],
                "count": int(item.get("count") or 0),
                "category": item.get("category") or "加工食品・その他",
            }
        )
    return out


def get_purchase_history():
    """購入履歴一覧"""
    uid = get_current_user_id()
    cols = [
        "id",
        "name",
        "price",
        "category",
        "purchased_at",
        "quantity",
        "unit",
        "unit_price",
        "origin",
    ]
    if uid is None:
        return pd.DataFrame(columns=cols)
    with get_connection() as conn:
        clause, params = _in_clause(_family_user_ids(conn, uid))
        query_new = f"""
            SELECT id, name, price, category, purchased_at,
                   quantity, unit, unit_price, COALESCE(origin, '') AS origin
            FROM purchase_history
            WHERE {clause}
            ORDER BY purchased_at DESC, id DESC
            """
        query_mid = f"""
            SELECT id, name, price, category, purchased_at,
                   quantity, unit, unit_price
            FROM purchase_history
            WHERE {clause}
            ORDER BY purchased_at DESC, id DESC
            """
        query_old = f"""
            SELECT id, name, price, category, purchased_at
            FROM purchase_history
            WHERE {clause}
            ORDER BY purchased_at DESC, id DESC
            """
        try:
            df = pd.read_sql_query(query_new, conn, params=params)
        except Exception:
            try:
                df = pd.read_sql_query(query_mid, conn, params=params)
            except Exception:
                df = pd.read_sql_query(query_old, conn, params=params)
            for col in ("quantity", "unit", "unit_price", "origin"):
                if col not in df.columns:
                    df[col] = None
    if "origin" not in df.columns:
        df["origin"] = ""
    else:
        df["origin"] = df["origin"].fillna("").astype(str)
    if "price" in df.columns and "total_price" not in df.columns:
        df["total_price"] = df["price"]
    if "unit" in df.columns and "unit_type" not in df.columns:
        df["unit_type"] = df["unit"]
    return df

def get_current_month_spent():
    """今月の購入履歴合計（円）"""
    uid = get_current_user_id()
    if uid is None:
        return 0
    ym = datetime.now().strftime("%Y-%m")
    with get_connection() as conn:
        clause, params = _in_clause(_family_user_ids(conn, uid))
        row = conn.execute(
            f"SELECT COALESCE(SUM(price), 0) FROM purchase_history WHERE {clause} AND substr(purchased_at, 1, 7) = ?",
            (*params, ym),
        ).fetchone()
    return parse_price(row[0] if row else 0)

def _parse_optional_quantity(quantity):
    text = str(quantity if quantity is not None else "").strip()
    if text == "":
        return 0.0
    try:
        return float(Fraction(text))
    except Exception:
        try:
            return float(text)
        except Exception:
            return 0.0


def add_item(
    name,
    quantity,
    unit,
    category,
    expiry_date,
    price=0,
    has_stock=True,
    record_purchase=True,
    origin="",
):
    """在庫追加（分数を数値変換して保存）し、購入履歴にも記録する。数量空なら有無のみ。"""
    uid = get_current_user_id()
    if uid is None:
        return
    name, origin_val = split_ingredient_origin(name, origin)
    qty_val = _parse_optional_quantity(quantity)
    unit_val = str(unit or "").strip()
    stock_flag = 1 if has_stock else 0

    price_val = parse_price(price)
    purchased_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    expiry_val = normalize_inventory_expiry(expiry_date)

    with get_connection() as conn:
        conn.execute(
            "INSERT INTO inventory (name, quantity, unit, category, expiry_date, created_at, price, user_id, has_stock, origin) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                name,
                qty_val,
                unit_val,
                category,
                expiry_val,
                purchased_at,
                price_val,
                uid,
                stock_flag,
                origin_val,
            ),
        )
        if record_purchase:
            conn.execute(
                """
                INSERT INTO purchase_history
                    (name, price, category, purchased_at, user_id, quantity, unit, unit_price, origin)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    name,
                    price_val,
                    category,
                    purchased_at,
                    uid,
                    qty_val,
                    unit_val,
                    _stored_unit_price(price_val, qty_val, unit_val),
                    origin_val,
                ),
            )
    remove_shopping_items_matching_name(name)

def _inventory_expiry_order_sql():
    """期限ありを先に、期限なしは末尾。空文字が先頭に来ないようにする。"""
    return (
        " ORDER BY CASE WHEN TRIM(COALESCE(expiry_date, '')) = '' THEN 1 ELSE 0 END, "
        "expiry_date ASC"
    )


def get_inventory():
    """在庫取得"""
    uid = get_current_user_id()
    cols = [
        "id",
        "name",
        "quantity",
        "unit",
        "category",
        "expiry_date",
        "price",
        "has_stock",
        "created_at",
        "origin",
    ]
    if uid is None:
        return pd.DataFrame(columns=cols)
    with get_connection() as conn:
        clause, params = _in_clause(_family_user_ids(conn, uid))
        query_new = (
            "SELECT id, name, quantity, unit, category, expiry_date, price, "
            "COALESCE(has_stock, 1) AS has_stock, created_at, "
            "COALESCE(origin, '') AS origin "
            f"FROM inventory WHERE {clause} {_inventory_expiry_order_sql()}"
        )
        query_mid = (
            "SELECT id, name, quantity, unit, category, expiry_date, price, "
            "COALESCE(has_stock, 1) AS has_stock, created_at "
            f"FROM inventory WHERE {clause} {_inventory_expiry_order_sql()}"
        )
        query_old = (
            "SELECT id, name, quantity, unit, category, expiry_date, price, "
            "COALESCE(has_stock, 1) AS has_stock "
            f"FROM inventory WHERE {clause} {_inventory_expiry_order_sql()}"
        )
        try:
            df = pd.read_sql_query(query_new, conn, params=params)
        except sqlite3.Error:
            try:
                df = pd.read_sql_query(query_mid, conn, params=params)
            except sqlite3.Error:
                df = pd.read_sql_query(query_old, conn, params=params)
    if "origin" not in df.columns:
        df["origin"] = ""
    else:
        df["origin"] = df["origin"].fillna("").astype(str)
    return df

def delete_item(item_id):
    """在庫削除"""
    uid = get_current_user_id()
    if uid is None:
        return
    with get_connection() as conn:
        where, params = _id_and_family(conn, item_id, uid)
        conn.execute(f"DELETE FROM inventory WHERE {where}", params)

def update_inventory_item(
    item_id,
    name,
    quantity,
    unit,
    category,
    expiry_date,
    price=None,
    has_stock=True,
    origin="",
):
    """在庫1件を手動更新する。数量空なら有無のみ。"""
    uid = get_current_user_id()
    if uid is None:
        return False
    name, origin_val = split_ingredient_origin(name, origin)
    if not name:
        return False
    qty_val = _parse_optional_quantity(quantity)
    cat = category if category in CATEGORY_LIST else "加工食品・その他"
    unit_val = str(unit or "").strip()
    stock_flag = 1 if has_stock else 0
    expiry_val = normalize_inventory_expiry(expiry_date)
    with get_connection() as conn:
        where, params = _id_and_family(conn, item_id, uid)
        if price is None:
            conn.execute(
                f"""
                UPDATE inventory
                SET name = ?, quantity = ?, unit = ?, category = ?, expiry_date = ?, has_stock = ?, origin = ?
                WHERE {where}
                """,
                (name, qty_val, unit_val, cat, expiry_val, stock_flag, origin_val, *params),
            )
        else:
            conn.execute(
                f"""
                UPDATE inventory
                SET name = ?, quantity = ?, unit = ?, category = ?, expiry_date = ?, price = ?, has_stock = ?, origin = ?
                WHERE {where}
                """,
                (
                    name,
                    qty_val,
                    unit_val,
                    cat,
                    expiry_val,
                    parse_price(price),
                    stock_flag,
                    origin_val,
                    *params,
                ),
            )
    remove_shopping_items_matching_name(name)
    return True


def update_inventory_price(item_id, price):
    uid = get_current_user_id()
    if uid is None:
        return False
    with get_connection() as conn:
        where, params = _id_and_family(conn, item_id, uid)
        conn.execute(
            f"UPDATE inventory SET price = ? WHERE {where}",
            (parse_price(price), *params),
        )
    return True


def fill_missing_inventory_prices():
    """金額0円の在庫へ概算価格を入れる。"""
    df = get_inventory()
    if df is None or df.empty:
        return 0
    updated = 0
    for _, row in df.iterrows():
        if parse_price(row.get("price")) > 0:
            continue
        price = estimate_ingredient_price(
            row.get("name"),
            row.get("quantity"),
            row.get("unit") or "個",
            row.get("category") or "",
        )
        if price > 0:
            update_inventory_price(row["id"], price)
            updated += 1
    return updated

def _normalize_shopping_name(name):
    return re.sub(r"\s+", "", str(name or "").strip())

def clean_ingredient_name(text):
    """材料テキストから括弧書き・分量・『お好みで』などを除き、純粋な食材名にする"""
    s = str(text or "").strip()
    if not s:
        return ""
    s = re.sub(r"[（(][^（）()]*[）)]", "", s)
    s = re.sub(r"(大さじ|小さじ|カップ)\s*[\d./／]+", "", s)
    s = re.sub(
        r"\d+(?:\.\d+)?\s*(?:ml|mL|ミリリットル|cc|g|グラム|kg|キロ|L|リットル|個|本|枚|玉|片|缶|袋|パック|箱|束|房)",
        "",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(r"(少々|適量|お好みで|各適量|適宜|お好み)", "", s)
    s = re.sub(r"[\s　]+", "", s)
    s = s.strip(" 　・,、./")
    aliases = {
        "しょうゆ": "醤油",
        "醤油": "醤油",
        "こしょう": "こしょう",
        "胡椒": "こしょう",
        "黒胡椒": "こしょう",
        "ブラックペッパー": "こしょう",
        "お酢": "酢",
        "食酢": "酢",
        "穀物酢": "酢",
        "米酢": "酢",
        "お味噌": "味噌",
        "みそ": "味噌",
        "白砂糖": "砂糖",
        "グラニュー糖": "砂糖",
        "サラダ油": "サラダ油",
        "植物油": "油",
        "食用油": "油",
        "ごま油": "ごま油",
        "オリーブオイル": "オリーブオイル",
        "オリーヴオイル": "オリーブオイル",
        "オリーブ油": "オリーブオイル",
        "エクストラバージンオリーブオイル": "オリーブオイル",
        "胡麻油": "ごま油",
        "料理酒": "酒",
        "鶏がらスープの素": "鶏ガラスープの素",
        "鶏ガラスープ": "鶏ガラスープの素",
        "チューブのにんにく": "チューブにんにく",
        "チューブニンニク": "チューブにんにく",
        "レモンの汁": "レモン汁",
    }
    return aliases.get(s, s)


ORIGIN_DOMESTIC = "国産"
ORIGIN_IMPORT = "外国産"
ORIGIN_CHOICES = (ORIGIN_DOMESTIC, ORIGIN_IMPORT)
_JP_ORIGIN_KEYS = (
    "北海道",
    "青森",
    "岩手",
    "宮城",
    "秋田",
    "山形",
    "福島",
    "茨城",
    "栃木",
    "群馬",
    "埼玉",
    "千葉",
    "東京",
    "神奈川",
    "新潟",
    "富山",
    "石川",
    "福井",
    "山梨",
    "長野",
    "岐阜",
    "静岡",
    "愛知",
    "三重",
    "滋賀",
    "京都",
    "大阪",
    "兵庫",
    "奈良",
    "和歌山",
    "鳥取",
    "島根",
    "岡山",
    "広島",
    "山口",
    "徳島",
    "香川",
    "愛媛",
    "高知",
    "福岡",
    "佐賀",
    "長崎",
    "熊本",
    "大分",
    "宮崎",
    "鹿児島",
    "沖縄",
)
_IMPORT_ORIGIN_KEYS = (
    "アメリカ",
    "米国",
    "USA",
    "中国",
    "チリ",
    "オーストラリア",
    "ニュージーランド",
    "フィリピン",
    "メキシコ",
    "タイ",
    "ベトナム",
    "カナダ",
    "ブラジル",
    "スペイン",
    "イタリア",
    "フランス",
    "韓国",
    "台湾",
    "エクアドル",
    "ペルー",
    "南アフリカ",
    "インド",
    "インドネシア",
    "マレーシア",
    "コロンビア",
    "アルゼンチン",
    "オランダ",
)


def normalize_produce_origin(value):
    """産地を 国産 / 外国産 / 空 に揃える。"""
    text = str(value or "").strip()
    if text in ("未設定", "不明", "なし", "指定なし"):
        return ""
    if text in ORIGIN_CHOICES:
        return text
    return infer_produce_origin(text)


def infer_produce_origin(text):
    """レシート表記から産地を読む。分からなければ空。"""
    compact = re.sub(r"[\s　]+", "", str(text or ""))
    if not compact:
        return ""
    if any(token in compact for token in ("外国産", "輸入品", "輸入", "海外産")):
        return ORIGIN_IMPORT
    if any(token in compact for token in ("国産", "国内産", "日本産", "和牛")):
        return ORIGIN_DOMESTIC
    for key in _IMPORT_ORIGIN_KEYS:
        if f"{key}産" in compact:
            return ORIGIN_IMPORT
    for key in _JP_ORIGIN_KEYS:
        if any(f"{key}{suffix}産" in compact for suffix in ("", "県", "府", "都", "道")):
            return ORIGIN_DOMESTIC
    return ""


def produce_origins_comparable(left, right):
    """同じ産地同士だけ単価比較する。片方だけ未設定なら混ぜない。"""
    return normalize_produce_origin(left) == normalize_produce_origin(right)


def strip_produce_origin_tokens(text):
    """食材名から産地表記を除く。照合用。"""
    s = str(text or "")
    if not s:
        return s
    tokens = [
        "外国産",
        "輸入品",
        "輸入",
        "海外産",
        "国内産",
        "日本産",
        "国産",
    ]
    tokens.extend(f"{key}産" for key in _IMPORT_ORIGIN_KEYS)
    for key in _JP_ORIGIN_KEYS:
        tokens.extend(f"{key}{suffix}産" for suffix in ("県", "府", "都", "道", ""))
    tokens.sort(key=len, reverse=True)
    for token in tokens:
        s = s.replace(token, "")
    s = re.sub(r"[（(\[]\s*[）)\]]", "", s)
    s = re.sub(r"[\s　]+", "", s)
    return s.strip(" 　・,、./")


def split_ingredient_origin(name, origin=""):
    """表示名と産地を分ける。産地は引数優先、なければ名前から推定。"""
    raw = str(name or "").strip()
    resolved = normalize_produce_origin(origin) or infer_produce_origin(raw)
    stripped = strip_produce_origin_tokens(raw)
    cleaned = clean_ingredient_name(stripped) or clean_ingredient_name(raw) or raw
    return cleaned, resolved


ORIGIN_UNSPECIFIED = "未設定"
ORIGIN_FORM_CHOICES = (ORIGIN_UNSPECIFIED, ORIGIN_DOMESTIC, ORIGIN_IMPORT)


def origin_form_choice(value):
    origin = normalize_produce_origin(value)
    return origin if origin in ORIGIN_CHOICES else ORIGIN_UNSPECIFIED


def origin_from_form_choice(choice):
    return normalize_produce_origin(choice)


def format_name_with_origin(name, origin=""):
    name = str(name or "").strip()
    origin = normalize_produce_origin(origin)
    if name and origin:
        return f"{name}（{origin}）"
    return name


def apply_origin_to_parsed_item(item):
    """レシート／一括解析の1件から産地を分けて返す。"""
    if not isinstance(item, dict):
        return item
    row = dict(item)
    name, origin = split_ingredient_origin(row.get("name"), row.get("origin"))
    row["name"] = name
    row["origin"] = origin
    return row


def _backfill_origin_table(conn, table, name_col="name"):
    try:
        cols = [row[1] for row in _pragma_table_info(conn, table)]
        if "origin" not in cols or name_col not in cols:
            return
        rows = conn.execute(
            f"SELECT id, {_sql_ident(name_col)}, COALESCE(origin, '') FROM {_sql_table(table)}"
        ).fetchall()
    except (sqlite3.Error, ValueError):
        return
    for rid, name, origin in rows:
        cleaned, resolved = split_ingredient_origin(name, origin)
        if not cleaned:
            continue
        new_origin = str(origin or "").strip() or resolved
        if cleaned == str(name or "") and new_origin == str(origin or ""):
            continue
        try:
            conn.execute(
                f"UPDATE {_sql_table(table)} SET {_sql_ident(name_col)} = ?, origin = ? WHERE id = ?",
                (cleaned, new_origin, rid),
            )
        except sqlite3.Error:
            return


def backfill_produce_origins(conn=None):
    """既存の『国産にんじん』などの名前から産地を拾い、名前は食材だけにする。"""
    owns_conn = conn is None
    if owns_conn:
        conn = get_connection()
    try:
        _backfill_origin_table(conn, "inventory", "name")
        _backfill_origin_table(conn, "purchase_history", "name")
        if owns_conn:
            conn.commit()
    finally:
        if owns_conn:
            conn.close()


def _frac_to_float(text):
    t = str(text or "").replace("／", "/").strip()
    try:
        return float(Fraction(t))
    except Exception:
        try:
            return float(t)
        except Exception:
            return None

def normalize_unit(unit):
    u = str(unit or "").strip().lower().replace("ｍ", "m")
    mapping = {
        "ml": "ml",
        "ミリリットル": "ml",
        "cc": "ml",
        "l": "L",
        "リットル": "L",
        "g": "g",
        "グラム": "g",
        "kg": "kg",
        "キロ": "kg",
        "キログラム": "kg",
        "大さじ": "大さじ",
        "小さじ": "小さじ",
        "カップ": "カップ",
    }
    return mapping.get(u, unit or "")

def convert_qty(qty, from_unit, to_unit):
    """単位を揃えて数量を変換。できない場合は None（勝手に換算しない）。"""
    try:
        q = float(qty)
    except Exception:
        return None
    if q != q:
        return None
    src = normalize_unit(from_unit)
    dst = normalize_unit(to_unit)
    if src == dst:
        return q
    if not dst:
        return q
    if not src:
        return None
    to_ml = {"ml": 1.0, "cc": 1.0, "L": 1000.0, "大さじ": 15.0, "小さじ": 5.0, "カップ": 200.0}
    to_g = {"g": 1.0, "kg": 1000.0}
    if src in to_ml and dst in to_ml:
        return q * to_ml[src] / to_ml[dst]
    if src in to_g and dst in to_g:
        return q * to_g[src] / to_g[dst]
    return None

def parse_qty_unit_from_text(text):
    t = str(text or "")
    m = re.search(r"大さじ\s*([\d./／]+)", t)
    if m:
        v = _frac_to_float(m.group(1))
        if v is not None:
            return v * 15.0, "ml"
    m = re.search(r"小さじ\s*([\d./／]+)", t)
    if m:
        v = _frac_to_float(m.group(1))
        if v is not None:
            return v * 5.0, "ml"
    m = re.search(
        r"([\d./／]+)\s*(ml|mL|ミリリットル|cc|g|グラム|kg|L|リットル|個|本|枚|玉|片|缶|袋|パック|箱|瓶|匹|丁|房|切れ|束)",
        t,
        re.IGNORECASE,
    )
    if m:
        v = _frac_to_float(m.group(1))
        if v is not None:
            return v, normalize_unit(m.group(2))
    return None


_MEASURE_UNIT_SET = {"ml", "cc", "L", "g", "kg"}
_COUNT_UNIT_SET = {
    "個", "本", "枚", "匹", "缶", "瓶", "箱", "パック", "袋", "丁", "玉", "房", "切れ", "片", "束",
}
_UNIT_TOKEN_ALTS = (
    "ミリリットル",
    "リットル",
    "キログラム",
    "グラム",
    "キロ",
    "パック",
    "切れ",
    "ml",
    "mL",
    "cc",
    "kg",
    "g",
    "L",
    "個",
    "本",
    "枚",
    "匹",
    "缶",
    "瓶",
    "箱",
    "袋",
    "丁",
    "玉",
    "房",
    "片",
    "束",
)
_UNIT_TOKEN_RE = "|".join(sorted(set(_UNIT_TOKEN_ALTS), key=len, reverse=True))
_NOTE_RE = re.compile(r"[（(][^（）()]*[）)]")
_VAGUE_AMOUNTS = {"少々", "適量", "適宜", "お好み", "各適量", "お好みで"}


def _safe_float_qty(val):
    if val in (None, ""):
        return None
    try:
        if isinstance(val, float) and pd.isna(val):
            return None
    except (TypeError, ValueError):
        pass
    try:
        q = float(val)
    except (TypeError, ValueError):
        return None
    if q != q:
        return None
    return q


def _unit_kind(unit):
    u = normalize_unit(unit)
    if u in {"ml", "cc", "L"}:
        return "volume"
    if u in {"g", "kg"}:
        return "mass"
    if u in _COUNT_UNIT_SET:
        return "count"
    return "other"


def prefer_amount_unit(embedded, field):
    """数量文字列に含まれる単位と、unit フィールドが食い違うとき、分量側を優先する。"""
    emb = normalize_unit(embedded or "")
    fld = normalize_unit(field or "")
    if emb and not fld:
        return emb
    if fld and not emb:
        return fld
    if not emb and not fld:
        return ""
    if emb == fld:
        return emb
    ek, fk = _unit_kind(emb), _unit_kind(fld)
    if ek in ("volume", "mass") and fk == "count":
        return emb
    if ek == "count" and fk in ("volume", "mass"):
        return emb
    return emb or fld


def split_amount_text(text):
    """'1/2個(約100g)個' や '50ml本' から数量・単位・注記を分解する。"""
    empty = {"qty": None, "qty_text": "", "unit": "", "note": "", "vague": False}
    raw = str(text or "").strip()
    if not raw:
        return empty
    if raw in _VAGUE_AMOUNTS:
        label = "少々" if raw == "少々" else raw
        return {"qty": None, "qty_text": label, "unit": "", "note": "", "vague": True}

    notes = _NOTE_RE.findall(raw)
    note = "".join(notes)
    core = _NOTE_RE.sub("", raw)
    core = re.sub(r"\s+", "", core)
    m = re.match(
        rf"^(?P<qty>[\d]+[/／][\d]+|[\d]+(?:\.\d+)?)\s*(?P<unit>{_UNIT_TOKEN_RE})?(?P<rest>.*)$",
        core,
        flags=re.IGNORECASE,
    )
    if not m:
        q = _frac_to_float(core)
        if q is not None:
            return {
                "qty": q,
                "qty_text": core.replace("／", "/"),
                "unit": "",
                "note": note,
                "vague": False,
            }
        return empty

    qty_text = (m.group("qty") or "").replace("／", "/")
    qty = _frac_to_float(qty_text)
    unit = normalize_unit(m.group("unit") or "")
    rest = (m.group("rest") or "").strip()
    if rest:
        extra = re.match(rf"^({_UNIT_TOKEN_RE})$", rest, flags=re.IGNORECASE)
        if extra:
            if not unit:
                unit = normalize_unit(extra.group(1))
            rest = ""
    return {
        "qty": qty,
        "qty_text": qty_text,
        "unit": unit,
        "note": note,
        "vague": False,
    }


def compose_display_amount(qty_text, unit="", note=""):
    """quantity と unit を1回だけ結合した表示用文字列。"""
    q = str(qty_text or "").strip()
    u = str(unit or "").strip()
    n = str(note or "").strip()
    if not q:
        return n
    if q in _VAGUE_AMOUNTS:
        return "少々" if q == "少々" else q
    info = split_amount_text(q)
    if info.get("vague"):
        return info["qty_text"]
    if info.get("unit"):
        q = info.get("qty_text") or q
        if info.get("note") and not n:
            n = info["note"]
        u = prefer_amount_unit(info["unit"], u)
    elif u and q.endswith(u):
        q = q[: -len(u)].strip()
    return f"{q}{u}{n}"


def sanitize_ingredient_amount(ing):
    """quantity に単位が混ざったり、display_amount が二重結合したりしないよう正規化する。"""
    if not isinstance(ing, dict):
        return ing
    out = dict(ing)
    for val in (out.get("display_amount"), out.get("quantity"), out.get("used_quantity")):
        if str(val or "").strip() in _VAGUE_AMOUNTS:
            out["quantity"] = "少々"
            out["unit"] = ""
            out["display_amount"] = "少々"
            return out

    field_unit = normalize_unit(out.get("unit") or "")
    parsed_list = [
        split_amount_text(out.get("display_amount") or ""),
        split_amount_text("" if out.get("quantity") in (None, "") else str(out.get("quantity"))),
        split_amount_text(
            "" if out.get("used_quantity") in (None, "") else str(out.get("used_quantity"))
        ),
    ]
    parsed = None
    for item in parsed_list:
        if item.get("unit"):
            parsed = item
            break
    if parsed is None:
        for item in parsed_list:
            if item.get("qty") is not None:
                parsed = item
                break

    qty_num = parsed.get("qty") if parsed else None
    if qty_num is None:
        qty_num = _safe_float_qty(out.get("quantity"))
    if qty_num is None:
        qty_num = _safe_float_qty(out.get("used_quantity"))

    qty_text = ""
    if parsed and parsed.get("qty_text"):
        qty_text = parsed["qty_text"]
    elif qty_num is not None:
        qty_text = format_qty(qty_num)

    embedded = (parsed or {}).get("unit") or ""
    note = (parsed or {}).get("note") or ""
    final_unit = prefer_amount_unit(embedded, field_unit)

    if qty_num is not None:
        out["quantity"] = qty_num
    elif qty_text:
        out["quantity"] = qty_text
    out["unit"] = final_unit
    out["display_amount"] = compose_display_amount(qty_text, final_unit, note)
    if out.get("used_quantity") not in (None, "") and str(out.get("used_quantity")).strip() not in _VAGUE_AMOUNTS:
        if qty_num is not None:
            out["used_quantity"] = qty_num
    return out


def sanitize_recipe_amounts(recipe):
    """献立JSON内の used / missing 食材の数量・単位表示を正規化する。"""
    if not isinstance(recipe, dict):
        return recipe

    def _clean_list(items):
        out = []
        for raw in items or []:
            out.append(sanitize_ingredient_amount(raw) if isinstance(raw, dict) else raw)
        return out

    recipe["used_ingredients"] = _clean_list(recipe.get("used_ingredients"))
    recipe["missing_ingredients"] = _clean_list(recipe.get("missing_ingredients"))
    for dish in recipe.get("dishes") or []:
        if isinstance(dish, dict):
            dish["used_ingredients"] = _clean_list(dish.get("used_ingredients"))
            dish["missing_ingredients"] = _clean_list(dish.get("missing_ingredients"))
    return recipe


def _shortage_is_unreliable(shortage, unit, have_total):
    """単位不一致の名残などで、不自然に巨大な不足数になっていないか。"""
    try:
        s = float(shortage)
    except (TypeError, ValueError):
        return True
    if s <= 0 or s != s:
        return True
    u = normalize_unit(unit)
    have = have_total if have_total and have_total == have_total else 0.0
    if u in _COUNT_UNIT_SET and have > 0 and s > max(12.0, have * 8.0):
        return True
    if u in {"ml", "g"} and s > 8000:
        return True
    if u in {"L", "kg"} and s > 20:
        return True
    return False


def apply_inventory_missing(recipe, inventory_df=None):
    """在庫と照合した不足リストで missing_ingredients を置き換える。"""
    if not isinstance(recipe, dict):
        return recipe
    recipe = sanitize_recipe_amounts(recipe)
    if inventory_df is None or getattr(inventory_df, "empty", True):
        return recipe
    computed = recalc_missing_against_inventory(recipe, inventory_df)
    payload = []
    for item in computed:
        name = item.get("name") or ""
        qty = item.get("need_qty")
        unit = item.get("need_unit") or ""
        row = sanitize_ingredient_amount(
            {
                "name": name,
                "quantity": qty if qty not in (None, 0, 0.0) else None,
                "unit": unit,
            }
        )
        row["need_qty"] = qty
        row["need_unit"] = unit
        row["category"] = item.get("category") or ""
        row["reason"] = item.get("reason") or ""
        payload.append(row)
    recipe["missing_ingredients"] = payload
    for dish in recipe.get("dishes") or []:
        if not isinstance(dish, dict):
            continue
        kept = []
        for raw in dish.get("missing_ingredients") or []:
            nm = raw.get("name") if isinstance(raw, dict) else str(raw)
            if any(names_match_ingredient(nm, x.get("name")) for x in payload):
                kept.append(sanitize_ingredient_amount(raw) if isinstance(raw, dict) else raw)
        dish["missing_ingredients"] = kept
    return recipe


def parse_shopping_quantity(quantity, default=1.0):
    """買い物リスト用の数量（2, 1.5, 1/2 など）を数値化する"""
    try:
        val = float(Fraction(str(quantity).replace("／", "/").strip()))
        return val if val > 0 else default
    except Exception:
        return default

def parse_shopping_ingredient_entry(raw):
    """Geminiや不足リストの1件から name / quantity / unit / category を取り出す"""
    qty = None
    unit = ""
    category = ""
    name = ""
    if isinstance(raw, dict):
        name = (
            raw.get("name")
            or raw.get("item")
            or raw.get("ingredient")
            or raw.get("item_name")
            or ""
        )
        category = raw.get("category") or ""
        qty = None
        for key in ("quantity", "qty", "used_quantity", "need_qty"):
            if raw.get(key) not in (None, ""):
                qty = raw.get(key)
                break
        cleaned = sanitize_ingredient_amount(raw)
        unit = cleaned.get("unit") or raw.get("need_unit") or ""
        qty = cleaned.get("quantity")
        if qty in (None, ""):
            qty = raw.get("need_qty")
        parsed = parse_qty_unit_from_text(
            cleaned.get("display_amount") or raw.get("amount") or str(name)
        )
        if parsed:
            if qty in (None, "", 0, 0.0):
                qty = parsed[0]
            embedded = prefer_amount_unit(parsed[1], unit)
            unit = embedded or unit
    else:
        text = str(raw or "").strip()
        name = text
        parsed = parse_qty_unit_from_text(text)
        if parsed:
            qty, unit = parsed
            name = re.sub(
                r"[\d./／]+\s*(ml|mL|ミリリットル|cc|g|グラム|kg|L|リットル|個|本|枚|玉|片|缶|袋|パック|箱).*$",
                "",
                text,
                flags=re.IGNORECASE,
            ).strip(" 　・,，")
            name = re.sub(r"(大さじ|小さじ)\s*[\d./／]+.*$", "", name).strip(" 　・,，") or text
    name = clean_ingredient_name(name) or str(name or "").strip()
    unit = normalize_unit(unit) or "個"
    qty_val = parse_shopping_quantity(qty if qty not in (None, "") else 1)
    if category not in CATEGORY_LIST:
        category = ""
    return {"name": name, "quantity": qty_val, "unit": unit, "category": category}

def inventory_quantity_is_unspecified(val):
    """ざっくり登録の『あり（数量未定）』。None / 空 / 0 を未定とみなす。"""
    if val in (None, ""):
        return True
    text = str(val).strip()
    if text in {"あり", "あり（数量未定）", "あり(数量未定)", "数量未定"}:
        return True
    qty = _safe_float_qty(val)
    if qty is None:
        return True
    return qty == 0


def _allium_family(name):
    """玉ねぎとねぎを別物として扱う。『ねぎ』が『玉ねぎ』に部分一致しないようにする。"""
    n = str(name or "")
    onion_tokens = ("玉ねぎ", "たまねぎ", "玉葱", "タマネギ")
    if any(token in n for token in onion_tokens):
        return "onion"
    negi_tokens = (
        "長ねぎ",
        "青ねぎ",
        "白ねぎ",
        "葉ねぎ",
        "万能ねぎ",
        "小ねぎ",
        "九条ねぎ",
        "長ネギ",
        "青ネギ",
        "白ネギ",
    )
    if any(token in n for token in negi_tokens):
        return "negi"
    if n in {"ねぎ", "ネギ"}:
        return "negi"
    if n.endswith("ねぎ") or n.endswith("ネギ"):
        return "negi"
    return ""


def names_match_ingredient(a, b):
    na = _normalize_shopping_name(clean_ingredient_name(a))
    nb = _normalize_shopping_name(clean_ingredient_name(b))
    if not na or not nb:
        return False
    if na == nb:
        return True
    family_a = _allium_family(na)
    family_b = _allium_family(nb)
    if family_a and family_b and family_a != family_b:
        return False
    # サラダ油は調理用の「油」として在庫照合する。オリーブオイルは別物。
    if na in _COOKING_OILS and nb in _COOKING_OILS:
        return True
    shorter, longer = (na, nb) if len(na) <= len(nb) else (nb, na)
    # 2文字以上の部分一致は『豚肉』⊂『豚こま肉』のように使う。
    # ただし短い方が長い方と完全一致でない別物（ねぎ⊂玉ねぎ）は上で除外済み。
    return len(shorter) >= 2 and shorter in longer

def owned_seasoning_names():
    override = _OWNED_SEASONINGS_OVERRIDE.get()
    if override is not None:
        return [clean_ingredient_name(x) for x in override]
    try:
        import streamlit as st

        owned = st.session_state.get("owned_seasonings") or []
    except Exception:
        owned = []
    return [clean_ingredient_name(x) for x in owned]

def is_owned_seasoning(name):
    """選択済みの常備調味料（サラダ油・オリーブオイルを含む）なら買い足し不要"""
    cleaned = clean_ingredient_name(name)
    if not cleaned:
        return False
    owned = owned_seasoning_names()
    for item in owned:
        if names_match_ingredient(cleaned, item):
            return True
    # 「油」を選んでいるときだけ、サラダ油・植物油も家にあるものとして扱う
    generic_oil = {"油", "植物油", "食用油"}
    if "油" in owned and cleaned in generic_oil:
        return True
    if "サラダ油" in owned and cleaned in {"サラダ油", "植物油", "食用油"}:
        return True
    if cleaned == "オリーブオイル" and "オリーブオイル" in owned:
        return True
    if "オリーブ" in cleaned and "オイル" in cleaned and "オリーブオイル" in owned:
        return True
    return False

def apply_estimated_prices_to_parsed_items(items, enabled=True):
    """一括解析結果のうち、金額が未設定/0円の食材だけ概算価格を補完する"""
    if not enabled or not items:
        return items
    out = []
    for item in items:
        row = dict(item) if isinstance(item, dict) else {"name": str(item)}
        if parse_price(row.get("price")) <= 0:
            row["price"] = estimate_ingredient_price(
                row.get("name"),
                row.get("quantity", 1),
                row.get("unit") or "個",
                row.get("category") or "",
            )
        out.append(row)
    return out

def to_shopping_package(name, need_qty=0, need_unit=""):
    """レシピ単位の不足を、市販パッケージの数量・単位に換算する"""
    clean = clean_ingredient_name(name) or str(name or "").strip()
    pack = RETAIL_PACKAGES.get(clean)
    try:
        need = float(need_qty or 0)
    except Exception:
        need = 0.0
    if pack:
        converted = convert_qty(need, need_unit, pack["unit"])
        if converted is None:
            converted = need if need > 0 else pack["qty"]
        bottles = max(1, int(math.ceil(converted / pack["qty"]))) if pack["qty"] else 1
        total = bottles * pack["qty"]
        label = f"{format_qty(pack['qty'])}{pack['unit']} {bottles}{pack['pack']}"
        return {
            "name": clean,
            "quantity": total,
            "unit": pack["unit"],
            "package_label": label,
        }
    unit = normalize_unit(need_unit) or "個"
    qty = max(1.0, math.ceil(need)) if need > 0 else 1.0
    return {
        "name": clean,
        "quantity": qty,
        "unit": unit,
        "package_label": f"{format_qty(qty)}{unit}",
    }

def _rice_grams_for_price(qty, unit):
    src = normalize_unit(unit) or str(unit or "").strip()
    if src in _RICE_TO_GRAMS:
        try:
            return float(qty) * _RICE_TO_GRAMS[src]
        except (TypeError, ValueError):
            return None
    return convert_qty(qty, src, "g")


def _qty_for_unit_price(name, price_key, qty, from_unit, base_unit):
    """レシピの数量を、単価表の基準単位に直す。換算できないときは詰め物をしない。"""
    src = normalize_unit(from_unit) or str(from_unit or "").strip()
    dst = normalize_unit(base_unit) or str(base_unit or "").strip()
    if (
        price_key == "米"
        or names_match_ingredient(name, "米")
        or str(name or "").strip() in _RICE_PRICE_NAMES
    ):
        grams = _rice_grams_for_price(qty, src)
        if grams is not None and dst == "g":
            return grams
    converted = convert_qty(qty, src, dst)
    if converted is not None:
        return converted
    pack = INGREDIENT_PACKAGE_CONTENTS.get(price_key)
    if pack:
        pack_qty, pack_unit = pack
        pack_unit = normalize_unit(pack_unit) or pack_unit
        measured = convert_qty(qty, src, pack_unit)
        if measured is None and src == pack_unit:
            measured = qty
        try:
            if measured is not None and float(pack_qty) > 0:
                return float(measured) / float(pack_qty)
        except (TypeError, ValueError):
            pass
    if src == dst:
        return qty
    if src in ("かけ", "片") and dst in ("個", "本"):
        return max(1.0, float(qty))
    if dst in _PACK_PRICE_UNITS:
        return 1.0
    if src in _PACK_PRICE_UNITS and dst in ("g", "ml"):
        typical = 250.0 if dst == "g" else 200.0
        return typical * max(1.0, float(qty))
    return None


def estimate_ingredient_price(name, quantity=1, unit="個", category=""):
    """食材名・数量・単位から概算価格（円）を出す"""
    qty = parse_shopping_quantity(quantity)
    unit_val = normalize_unit(unit) or "個"
    clean = clean_ingredient_name(name) or str(name or "").strip()
    if not clean:
        return 0
    matched = None
    for key, spec in INGREDIENT_UNIT_PRICES.items():
        if names_match_ingredient(clean, key):
            matched = (key, spec)
            break
    if matched is None and clean in _RICE_PRICE_NAMES:
        rice_spec = INGREDIENT_UNIT_PRICES.get("米")
        if rice_spec:
            matched = ("米", rice_spec)
    if matched is not None:
        key, (unit_price, base_unit) = matched
        converted = _qty_for_unit_price(clean, key, qty, unit_val, base_unit)
        if converted is None:
            converted = 1.0
        try:
            converted = float(converted)
        except (TypeError, ValueError):
            converted = 1.0
        if converted < 0:
            converted = 0.0
        return max(10, int(round(float(unit_price) * converted)))
    if unit_val in UNIT_FALLBACK_PRICE:
        per = UNIT_FALLBACK_PRICE[unit_val]
        amount = qty if unit_val in ("g", "ml") else max(1.0, qty)
        return max(10, int(round(per * amount)))
    fallback = CATEGORY_FALLBACK_PRICE.get(category) or 100
    return max(10, int(round(fallback * max(1.0, qty))))

def shopping_row_estimated_price(row):
    stored = parse_price(row.get("estimated_price") if hasattr(row, "get") else 0)
    if stored > 0:
        return stored
    return estimate_ingredient_price(
        row.get("item_name"),
        row.get("quantity"),
        row.get("unit"),
        row.get("category") or "",
    )

def parse_recipe_need(ing):
    if not isinstance(ing, dict):
        name = clean_ingredient_name(ing)
        return {"name": name, "qty": 0.0, "unit": "", "raw": str(ing)}
    cleaned = sanitize_ingredient_amount(ing)
    raw_name = cleaned.get("name") or cleaned.get("item") or ""
    name = clean_ingredient_name(raw_name)
    if str(cleaned.get("quantity") or "").strip() in _VAGUE_AMOUNTS:
        return {"name": name or str(raw_name).strip(), "qty": 0.0, "unit": "", "raw": raw_name}
    qty = _safe_float_qty(cleaned.get("quantity"))
    if qty is None:
        qty = _safe_float_qty(cleaned.get("used_quantity"))
    unit = normalize_unit(cleaned.get("unit") or "")
    return {
        "name": name or str(raw_name).strip(),
        "qty": float(qty or 0.0),
        "unit": unit,
        "raw": raw_name,
    }

def collect_required_ingredients(recipe):
    ings = list(recipe.get("used_ingredients") or [])
    if not ings:
        for dish in recipe.get("dishes") or []:
            if isinstance(dish, dict):
                ings.extend(dish.get("used_ingredients") or [])
    return ings

def recalc_missing_against_inventory(recipe, inventory_df=None):
    """保存済みの不足リストではなく、現在の在庫と必要量を照合して不足を再計算する"""
    if inventory_df is None:
        inventory_df = get_inventory()
    required = [parse_recipe_need(x) for x in collect_required_ingredients(recipe)]
    seen = {_normalize_shopping_name(x["name"]) for x in required if x.get("name")}
    for extra in collect_missing_ingredient_entries(recipe):
        cleaned = extra.get("name") or ""
        key = _normalize_shopping_name(cleaned)
        if cleaned and key not in seen:
            required.append(
                {
                    "name": cleaned,
                    "qty": extra.get("quantity") or 0.0,
                    "unit": extra.get("unit") or "",
                    "raw": cleaned,
                    "category": extra.get("category") or "",
                }
            )
            seen.add(key)

    stock = []
    if inventory_df is not None and not inventory_df.empty:
        for _, row in inventory_df.iterrows():
            has_stock = row.get("has_stock", 1)
            try:
                if pd.isna(has_stock):
                    has_stock = True
            except (TypeError, ValueError):
                pass
            stock.append(
                {
                    "name": row.get("name"),
                    "qty": _safe_float_qty(row.get("quantity")),
                    "unit": row.get("unit") or "",
                    "has_stock": bool(has_stock) if has_stock not in (None, "") else True,
                }
            )

    missing = []
    for need in required:
        name = need["name"]
        if not name or is_owned_seasoning(name):
            continue
        matched = [s for s in stock if names_match_ingredient(s["name"], name)]
        if not matched:
            missing.append(
                {
                    "name": name,
                    "need_qty": need["qty"],
                    "need_unit": need["unit"],
                    "category": need.get("category") or "",
                    "reason": "在庫なし",
                }
            )
            continue
        if need["qty"] <= 0:
            continue
        has_any = False
        unspecified_ok = False
        have_total = 0.0
        comparable = True
        for s in matched:
            in_stock = s.get("has_stock", True)
            if not in_stock and not (s.get("qty") or 0):
                continue
            has_any = True
            if inventory_quantity_is_unspecified(s.get("qty")):
                unspecified_ok = True
                continue
            conv = convert_qty(s["qty"], s["unit"], need["unit"] or s["unit"])
            if conv is None:
                comparable = False
                break
            have_total += conv
        if not has_any:
            missing.append(
                {
                    "name": name,
                    "need_qty": need["qty"],
                    "need_unit": need["unit"],
                    "category": need.get("category") or "",
                    "reason": "在庫なし",
                }
            )
            continue
        if unspecified_ok:
            # ざっくり「あり（数量未定）」は常に足りているとみなす
            continue
        if not comparable:
            missing.append(
                {
                    "name": name,
                    "need_qty": 0,
                    "need_unit": "",
                    "category": need.get("category") or "",
                    "reason": "数量不足",
                    "incomparable": True,
                }
            )
            continue
        if have_total + 1e-6 >= need["qty"]:
            continue
        shortage = need["qty"] - have_total
        if _shortage_is_unreliable(shortage, need["unit"], have_total):
            missing.append(
                {
                    "name": name,
                    "need_qty": 0,
                    "need_unit": "",
                    "category": need.get("category") or "",
                    "reason": "数量不足",
                }
            )
            continue
        missing.append(
            {
                "name": name,
                "need_qty": shortage,
                "need_unit": need["unit"],
                "category": need.get("category") or "",
                "reason": "数量不足",
            }
        )
    return missing

def format_missing_label(item):
    name = item.get("name") or ""
    qty = item.get("need_qty")
    if qty in (None, ""):
        qty = item.get("quantity")
    unit = item.get("need_unit") or item.get("unit") or ""
    reason = item.get("reason") or ""
    disp = str(item.get("display_amount") or "").strip()
    if not disp:
        try:
            qn = float(qty)
        except (TypeError, ValueError):
            qn = 0
        if qn:
            unit_n = normalize_unit(unit)
            if (unit_n in _COUNT_UNIT_SET and qn > 12) or (
                unit_n in {"ml", "g"} and qn > 8000
            ) or (unit_n in {"L", "kg"} and qn > 20):
                return f"{name}（{reason or '数量不足'}）" if reason else name
            disp = compose_display_amount(format_qty(qty), unit)
    if disp:
        return f"{name}（不足 {disp}・{reason}）" if reason else f"{name}（不足 {disp}）"
    return f"{name}（{reason}）" if reason else name

SHOPPING_LIST_NO_PRICE_VERSION = 1


def add_shopping_item(
    item_name,
    category="",
    added_reason="",
    skip_duplicate=True,
    quantity=1,
    unit="個",
    package_label="",
    estimated_price=None,
):
    """買い物リストへ1件追加。未購入の同名があれば重複追加しない。

    estimated_price は互換のため残すが保存しない（常に 0）。
    食費の目安は献立カレンダー側で算出する。
    """
    name = clean_ingredient_name(item_name) or str(item_name or "").strip()
    if not name:
        return False
    cat = to_shopping_aisle(name, category)
    reason = str(added_reason or "").strip()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    qty_val = parse_shopping_quantity(quantity)
    unit_val = str(unit or "").strip() or "個"
    label = package_label or f"{format_qty(qty_val)}{unit_val}"
    del estimated_price
    price_val = 0
    uid = get_current_user_id()
    if uid is None:
        return False
    with get_connection() as conn:
        if skip_duplicate:
            clause, params = _in_clause(_family_user_ids(conn, uid))
            rows = conn.execute(
                f"SELECT id, item_name FROM shopping_list WHERE is_bought = 0 AND {clause}",
                params,
            ).fetchall()
            target = _normalize_shopping_name(name)
            for _, existing in rows:
                if _normalize_shopping_name(clean_ingredient_name(existing)) == target:
                    return False
        conn.execute(
            """
            INSERT INTO shopping_list
            (item_name, category, is_bought, added_reason, created_at, quantity, unit, package_label, estimated_price, user_id)
            VALUES (?, ?, 0, ?, ?, ?, ?, ?, ?, ?)
            """,
            (name, cat, reason, now, qty_val, unit_val, label, price_val, uid),
        )
    return True

def update_shopping_item(item_id, item_name, quantity, unit, category="", added_reason=None):
    uid = get_current_user_id()
    if uid is None:
        return False
    name = clean_ingredient_name(item_name) or str(item_name or "").strip()
    if not name:
        return False
    cat = to_shopping_aisle(name, category)
    qty_val = parse_shopping_quantity(quantity)
    unit_val = str(unit or "個").strip() or "個"
    label = f"{format_qty(qty_val)}{unit_val}"
    with get_connection() as conn:
        where, params = _id_and_family(conn, item_id, uid)
        if added_reason is None:
            conn.execute(
                f"""
                UPDATE shopping_list
                SET item_name = ?, category = ?, quantity = ?, unit = ?, package_label = ?, estimated_price = 0
                WHERE {where}
                """,
                (name, cat, qty_val, unit_val, label, *params),
            )
        else:
            conn.execute(
                f"""
                UPDATE shopping_list
                SET item_name = ?, category = ?, quantity = ?, unit = ?, package_label = ?,
                    estimated_price = 0, added_reason = ?
                WHERE {where}
                """,
                (
                    name,
                    cat,
                    qty_val,
                    unit_val,
                    label,
                    str(added_reason or "").strip(),
                    *params,
                ),
            )
    return True

def get_shopping_list(unbought_only=False):
    uid = get_current_user_id()
    cols = [
        "id",
        "item_name",
        "category",
        "is_bought",
        "added_reason",
        "created_at",
        "quantity",
        "unit",
        "package_label",
        "estimated_price",
        "purchase_logged",
    ]
    if uid is None:
        return pd.DataFrame(columns=cols)
    with get_connection() as conn:
        _ensure_sqlite_column(conn, "shopping_list", "purchase_logged", "INTEGER DEFAULT 0")
        clause, params = _in_clause(_family_user_ids(conn, uid))
        query = (
            "SELECT id, item_name, category, is_bought, added_reason, created_at, "
            "quantity, unit, package_label, estimated_price, purchase_logged "
            f"FROM shopping_list WHERE {clause}"
        )
        query_old = (
            "SELECT id, item_name, category, is_bought, added_reason, created_at, "
            "quantity, unit, package_label, estimated_price FROM shopping_list "
            f"WHERE {clause}"
        )
        if unbought_only:
            query += " AND is_bought = 0"
            query_old += " AND is_bought = 0"
        query += " ORDER BY is_bought ASC, id DESC"
        query_old += " ORDER BY is_bought ASC, id DESC"
        try:
            df = pd.read_sql_query(query, conn, params=params)
        except Exception:
            df = pd.read_sql_query(query_old, conn, params=params)
            if df is not None and not df.empty and "purchase_logged" not in df.columns:
                df["purchase_logged"] = 0
    if df is None or df.empty:
        return df
    df["_rank"] = [
        shopping_aisle_rank(row.get("item_name"), row.get("category"))
        for _, row in df.iterrows()
    ]
    df = df.sort_values(["is_bought", "_rank", "id"], ascending=[True, True, False])
    return df.drop(columns=["_rank"]).reset_index(drop=True)

def set_shopping_item_bought(item_id, is_bought):
    """購入チェックを更新し、完了時は購入履歴へ1回だけ保存する。"""
    uid = get_current_user_id()
    if uid is None:
        return
    with get_connection() as conn:
        _ensure_sqlite_column(conn, "shopping_list", "purchase_logged", "INTEGER DEFAULT 0")
        where, params = _id_and_family(conn, item_id, uid)
        row = conn.execute(
            f"""
            SELECT item_name, category, quantity, unit, estimated_price, purchase_logged
            FROM shopping_list
            WHERE {where}
            """,
            params,
        ).fetchone()
        if not row:
            return
        conn.execute(
            f"UPDATE shopping_list SET is_bought = ? WHERE {where}",
            (1 if is_bought else 0, *params),
        )
        if not is_bought:
            return
        logged = 0
        try:
            logged = int(row[5] or 0)
        except (TypeError, ValueError, IndexError):
            logged = 0
        if logged:
            return
        name = str(row[0] or "").strip()
        if not name:
            return
        name, origin_val = split_ingredient_origin(name)
        category = row[1] or "加工食品・その他"
        qty = row[2]
        unit = row[3] or ""
        price_val = shopping_row_estimated_price(
            {
                "item_name": name,
                "category": category,
                "quantity": qty,
                "unit": unit,
                "estimated_price": row[4],
            }
        )
        purchased_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        qty_val = _parse_optional_quantity(qty) if qty not in (None, "") else None
        conn.execute(
            """
            INSERT INTO purchase_history
                (name, price, category, purchased_at, user_id, quantity, unit, unit_price, origin)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                name,
                parse_price(price_val),
                category,
                purchased_at,
                uid,
                qty_val,
                str(unit or "").strip(),
                _stored_unit_price(price_val, qty_val, unit) if qty_val else 0.0,
                origin_val,
            ),
        )
        conn.execute(
            f"UPDATE shopping_list SET purchase_logged = 1 WHERE {where}",
            params,
        )

def delete_shopping_item(item_id):
    uid = get_current_user_id()
    if uid is None:
        return
    with get_connection() as conn:
        where, params = _id_and_family(conn, item_id, uid)
        conn.execute(f"DELETE FROM shopping_list WHERE {where}", params)

def remove_shopping_items_matching_name(ingredient_name):
    """在庫に入った／更新された食材と同名の未購入買い物リストを削除する"""
    uid = get_current_user_id()
    if uid is None:
        return 0
    target = clean_ingredient_name(ingredient_name) or str(ingredient_name or "").strip()
    if not target:
        return 0
    removed = 0
    with get_connection() as conn:
        clause, fparams = _in_clause(_family_user_ids(conn, uid))
        rows = conn.execute(
            f"SELECT id, item_name FROM shopping_list WHERE is_bought = 0 AND {clause}",
            fparams,
        ).fetchall()
        for item_id, item_name in rows:
            if names_match_ingredient(target, item_name):
                where, params = _id_and_family(conn, item_id, uid)
                conn.execute(f"DELETE FROM shopping_list WHERE {where}", params)
                removed += 1
    return removed

def deduct_inventory_for_recipe(recipe):
    """調理完了時、必要量を在庫単位に換算して減算する。0以下は削除して在庫切れリストを返す。"""
    uid = get_current_user_id()
    if uid is None:
        return []
    depleted = []
    with get_connection() as conn:
        clause, fparams = _in_clause(_family_user_ids(conn, uid))
        inv_rows = conn.execute(
            f"SELECT id, name, quantity, unit, category FROM inventory WHERE {clause}",
            fparams,
        ).fetchall()
        for ing in collect_required_ingredients(recipe):
            need = parse_recipe_need(ing)
            used_qty = need["qty"]
            used_unit = need["unit"]
            item_id = ing.get("id") if isinstance(ing, dict) else None
            row = None
            if item_id is not None:
                for r in inv_rows:
                    if r[0] == item_id:
                        row = r
                        break
            if row is None:
                for r in inv_rows:
                    if names_match_ingredient(r[1], need["name"]):
                        row = r
                        break
            if row is None:
                continue
            rid, item_name, current_qty, inv_unit, item_cat = row
            if inventory_quantity_is_unspecified(current_qty):
                # 数量未定の在庫は減算も削除もしない
                continue
            converted = convert_qty(used_qty, used_unit, inv_unit or used_unit)
            deduct = converted if converted is not None else used_qty
            new_qty = float(current_qty) - float(deduct or 0)
            if new_qty <= 0.05:
                depleted.append(
                    {
                        "name": clean_ingredient_name(item_name) or item_name,
                        "category": item_cat or "加工食品・その他",
                        "unit": inv_unit or used_unit,
                    }
                )
                where, params = _id_and_family(conn, rid, uid)
                conn.execute(f"DELETE FROM inventory WHERE {where}", params)
                inv_rows = [r for r in inv_rows if r[0] != rid]
            else:
                where, params = _id_and_family(conn, rid, uid)
                conn.execute(
                    f"UPDATE inventory SET quantity = ? WHERE {where}",
                    (new_qty, *params),
                )
                inv_rows = [
                    (rid, item_name, new_qty, inv_unit, item_cat) if r[0] == rid else r
                    for r in inv_rows
                ]
        conn.commit()
    return depleted

def restock_depleted_to_shopping(depleted):
    for item in depleted:
        pkg = to_shopping_package(item["name"], 1, item.get("unit") or "")
        add_shopping_item(
            pkg["name"],
            category=item.get("category") or "加工食品・その他",
            added_reason="在庫切れ",
            quantity=pkg["quantity"],
            unit=pkg["unit"],
            package_label=pkg["package_label"],
        )


def _scale_ingredient_list(items, factor):
    out = []
    for item in items or []:
        if isinstance(item, dict):
            row = dict(item)
            qty = row.get("quantity")
            if qty not in (None, "", "少々", "適量"):
                try:
                    row["quantity"] = round(float(qty) * float(factor), 2)
                except (TypeError, ValueError):
                    pass
            out.append(row)
        else:
            out.append(item)
    return out


def _scale_recipe_for_servings(recipe, servings_total):
    payload = json.loads(json.dumps(recipe or {}, ensure_ascii=False))
    current = _intake_people_count(payload) or 2
    try:
        total = max(1, int(float(servings_total or current)))
    except (TypeError, ValueError):
        total = max(1, int(current or 2))
    factor = float(total) / float(current or 1)
    payload["servings"] = f"{total}人分"
    payload["ingredients"] = _scale_ingredient_list(payload.get("ingredients"), factor)
    dishes = []
    for dish in payload.get("dishes") or []:
        if not isinstance(dish, dict):
            dishes.append(dish)
            continue
        row = dict(dish)
        row["used_ingredients"] = _scale_ingredient_list(row.get("used_ingredients"), factor)
        dishes.append(row)
    payload["dishes"] = dishes
    return payload, total


def save_prepared_meal(recipe, servings_total=4, master_id=""):
    """調理した料理を作り置きとして保存し、材料在庫を減算する。"""
    uid = get_current_user_id()
    if uid is None:
        return None, "ログインしてください。"
    payload, total = _scale_recipe_for_servings(recipe, servings_total)
    name = str(payload.get("recipe_name") or payload.get("name") or "").strip() or "作り置き"
    mid = str(master_id or payload.get("master_id") or "").strip()
    payload["recipe_name"] = name
    payload["master_id"] = mid
    facts = estimate_recipe_nutrition_facts(payload, people=total)
    depleted = deduct_inventory_for_recipe(payload)
    restock_depleted_to_shopping(depleted)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO prepared_meals (
                user_id, recipe_name, master_id, servings_total, servings_left, unit,
                calories_per_serving, protein_g, fat_g, carbohydrate_g, details_json,
                has_stock, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, '食分', ?, ?, ?, ?, ?, 1, ?, ?)
            """,
            (
                int(uid),
                name,
                mid,
                float(total),
                float(total),
                float(facts.get("calories") or 0),
                float(facts.get("protein_g") or 0),
                float(facts.get("fat_g") or 0),
                float(facts.get("carbohydrate_g") or 0),
                json.dumps(payload, ensure_ascii=False),
                now,
                now,
            ),
        )
        meal_id = int(cur.lastrowid)
    return {
        "id": meal_id,
        "recipe_name": name,
        "servings_total": total,
        "servings_left": total,
        "depleted": depleted,
    }, None


def list_prepared_meals():
    """残りがある作り置きだけ返す。0食分は出さない。"""
    uid = get_current_user_id()
    if uid is None:
        return []
    with get_connection() as conn:
        clause, params = _in_clause(_family_user_ids(conn, uid))
        rows = conn.execute(
            f"""
            SELECT id, recipe_name, master_id, servings_total, servings_left, unit,
                   calories_per_serving, protein_g, fat_g, carbohydrate_g, created_at
            FROM prepared_meals
            WHERE {clause}
              AND COALESCE(has_stock, 1) = 1
              AND servings_left > 0.05
            ORDER BY id DESC
            """,
            params,
        ).fetchall()
    out = []
    for row in rows:
        out.append(
            {
                "id": int(row[0]),
                "recipe_name": row[1] or "作り置き",
                "master_id": row[2] or "",
                "servings_total": float(row[3] or 0),
                "servings_left": float(row[4] or 0),
                "unit": row[5] or "食分",
                "calories_per_serving": float(row[6] or 0),
                "protein_g": float(row[7] or 0),
                "fat_g": float(row[8] or 0),
                "carbohydrate_g": float(row[9] or 0),
                "created_at": row[10] or "",
            }
        )
    return out


def eat_prepared_meal(meal_id, servings=1):
    """作り置きを1食分食べて栄養ログへ反映する。材料在庫は再減算しない。"""
    uid = get_current_user_id()
    if uid is None:
        return None, "ログインしてください。"
    try:
        eat_n = max(1, int(float(servings or 1)))
    except (TypeError, ValueError):
        eat_n = 1
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        clause, params = _in_clause(_family_user_ids(conn, uid))
        row = conn.execute(
            f"""
            SELECT id, recipe_name, master_id, servings_left, calories_per_serving,
                   protein_g, fat_g, carbohydrate_g, details_json
            FROM prepared_meals
            WHERE id = ? AND {clause}
            """,
            (int(meal_id), *params),
        ).fetchone()
        if not row:
            return None, "作り置きが見つかりません。"
        left = float(row[3] or 0)
        if left <= 0.05:
            return None, "残りがありません。"
        eat_n = min(eat_n, int(math.ceil(left)))
        new_left = max(0.0, round(left - eat_n, 2))
        has_stock = 1 if new_left > 0.05 else 0
        conn.execute(
            """
            UPDATE prepared_meals
            SET servings_left = ?, has_stock = ?, updated_at = ?
            WHERE id = ?
            """,
            (new_left, has_stock, now, int(row[0])),
        )
        details = {}
        try:
            parsed = json.loads(row[8] or "{}")
            if isinstance(parsed, dict):
                details = parsed
        except (TypeError, json.JSONDecodeError):
            details = {}
        details["recipe_name"] = row[1] or details.get("recipe_name") or "作り置き"
        details["master_id"] = row[2] or details.get("master_id") or ""
        details["source"] = "prepared"
        facts = {
            "calories": int(round(float(row[4] or 0) * eat_n)),
            "protein_g": round(float(row[5] or 0) * eat_n, 1),
            "fat_g": round(float(row[6] or 0) * eat_n, 1),
            "carbohydrate_g": round(float(row[7] or 0) * eat_n, 1),
        }
        facts, staple_meta = apply_implied_staple_to_facts(
            facts, details, user_id=uid, conn=conn
        )
        if staple_meta:
            details["implied_staple"] = staple_meta
        details["nutrition_facts"] = facts
        add_daily_nutrition_log(
            facts,
            recipe=details,
            slot="",
            source="prepared",
            conn=conn,
            user_id=uid,
        )
    return {
        "id": int(row[0]),
        "recipe_name": details.get("recipe_name"),
        "servings_left": new_left,
        "has_stock": has_stock,
        "eaten": eat_n,
    }, None


def count_unbought_shopping_items():
    uid = get_current_user_id()
    if uid is None:
        return 0
    with get_connection() as conn:
        clause, params = _in_clause(_family_user_ids(conn, uid))
        row = conn.execute(
            f"SELECT COUNT(*) FROM shopping_list WHERE is_bought = 0 AND {clause}",
            params,
        ).fetchone()
    return int(row[0] or 0) if row else 0

def collect_missing_ingredient_entries(recipe):
    """レシピ全体と各品目の missing_ingredients から name/quantity/unit/category を集める"""
    entries = []
    seen = set()

    def _push(raw):
        parsed = parse_shopping_ingredient_entry(raw)
        name = parsed.get("name") or ""
        key = _normalize_shopping_name(name)
        if not name or key in seen:
            return
        seen.add(key)
        entries.append(parsed)

    for item in recipe.get("missing_ingredients") or []:
        _push(item)
    for dish in recipe.get("dishes") or []:
        if isinstance(dish, dict):
            for item in dish.get("missing_ingredients") or []:
                _push(item)
    return entries

def collect_missing_ingredient_names(recipe):
    """レシピ全体と各品目の missing_ingredients を名前リストにまとめる"""
    return [x["name"] for x in collect_missing_ingredient_entries(recipe)]

def add_missing_ingredients_to_shopping(items, added_reason="レシピ不足"):
    """不足リスト（文字列または照合結果dict）を数量・単位付きで買い物リストへ追加"""
    added = 0
    for item in items or []:
        parsed = parse_shopping_ingredient_entry(item)
        name = parsed["name"]
        if isinstance(item, dict):
            if item.get("need_qty") not in (None, ""):
                parsed["quantity"] = parse_shopping_quantity(item.get("need_qty"))
            if item.get("need_unit"):
                parsed["unit"] = normalize_unit(item.get("need_unit")) or parsed["unit"]
            incoming = item.get("category") or ""
            if incoming in CATEGORY_LIST or incoming in SHOPPING_AISLE_ORDER:
                parsed["category"] = incoming
        if not name or is_owned_seasoning(name):
            continue
        pkg = to_shopping_package(name, parsed["quantity"], parsed["unit"])
        category = parsed.get("category") or ""
        if name in RETAIL_PACKAGES or name in BASIC_SEASONING_OPTIONS:
            category = category or "常温・調味料"
        category = to_shopping_aisle(pkg["name"], category)
        if add_shopping_item(
            pkg["name"],
            category=category,
            added_reason=added_reason,
            quantity=pkg["quantity"],
            unit=pkg["unit"],
            package_label=pkg["package_label"],
        ):
            added += 1
    return added

def add_or_merge_inventory(
    name,
    quantity,
    unit,
    category,
    expiry_date,
    price=0,
    record_purchase=True,
    origin="",
):
    """同名・同単位・同じ産地の在庫があれば数量を加算し、なければ新規追加する"""
    uid = get_current_user_id()
    if uid is None:
        return
    name, origin_val = split_ingredient_origin(name, origin)
    try:
        qty_val = float(Fraction(str(quantity)))
    except Exception:
        qty_val = 1.0
    unit_val = unit or "個"
    price_val = parse_price(price)
    purchased_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    merged = False
    with get_connection() as conn:
        clause, fparams = _in_clause(_family_user_ids(conn, uid))
        try:
            rows = conn.execute(
                f"SELECT id, name, quantity, unit, COALESCE(origin, '') FROM inventory WHERE {clause}",
                fparams,
            ).fetchall()
        except sqlite3.Error:
            rows = [
                (*row, "")
                for row in conn.execute(
                    f"SELECT id, name, quantity, unit FROM inventory WHERE {clause}",
                    fparams,
                ).fetchall()
            ]
        for rid, existing_name, existing_qty, existing_unit, existing_origin in rows:
            if not names_match_ingredient(existing_name, name):
                continue
            if not produce_origins_comparable(existing_origin, origin_val):
                continue
            converted = convert_qty(qty_val, unit_val, existing_unit or unit_val)
            if converted is None:
                continue
            where, params = _id_and_family(conn, rid, uid)
            conn.execute(
                f"UPDATE inventory SET quantity = ? WHERE {where}",
                (float(existing_qty) + converted, *params),
            )
            if record_purchase:
                conn.execute(
                    """
                    INSERT INTO purchase_history
                        (name, price, category, purchased_at, user_id, quantity, unit, unit_price, origin)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        name,
                        price_val,
                        category,
                        purchased_at,
                        uid,
                        qty_val,
                        unit_val,
                        _stored_unit_price(price_val, qty_val, unit_val),
                        origin_val,
                    ),
                )
            merged = True
            break
    if merged:
        remove_shopping_items_matching_name(name)
        return
    add_item(
        name,
        qty_val,
        unit_val,
        category,
        expiry_date,
        price_val,
        record_purchase=record_purchase,
        origin=origin_val,
    )

def move_bought_shopping_items_to_inventory():
    """購入済みの買い物リストを在庫へ登録し、リストから削除する"""
    df = get_shopping_list()
    if df.empty:
        return 0
    bought = df[df["is_bought"].astype(int) == 1]
    moved = 0
    expiry = date.today() + timedelta(days=7)
    for _, row in bought.iterrows():
        qty = row.get("quantity") if "quantity" in row else 1
        unit = row.get("unit") if "unit" in row else "個"
        already_logged = False
        if "purchase_logged" in row.index:
            try:
                already_logged = int(row.get("purchase_logged") or 0) == 1
            except (TypeError, ValueError):
                already_logged = False
        add_or_merge_inventory(
            clean_ingredient_name(row["item_name"]),
            qty if pd.notna(qty) else 1,
            unit if pd.notna(unit) and str(unit).strip() else "個",
            row.get("category") or "加工食品・その他",
            expiry,
            shopping_row_estimated_price(row),
            record_purchase=not already_logged,
        )
        delete_shopping_item(row["id"])
        moved += 1
    return moved

def save_recipe(recipe_dict, is_favorite=0):
    """レシピを履歴・お気に入りに保存"""
    uid = get_current_user_id()
    if uid is None:
        return
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO recipes (recipe_name, category, time, details_json, is_favorite, created_at, user_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                recipe_dict.get("recipe_name", "無題レシピ"),
                recipe_dict.get("category", "指定なし"),
                recipe_dict.get("time", "不明"),
                json.dumps(recipe_dict, ensure_ascii=False),
                is_favorite,
                datetime.now().strftime("%Y-%m-%d %H:%M"),
                uid,
            ),
        )

def get_recipes(favorite_only=False):
    """レシピ履歴・お気に入り一覧の取得"""
    uid = get_current_user_id()
    cols = ["id", "recipe_name", "category", "time", "details_json", "is_favorite", "created_at"]
    if uid is None:
        return pd.DataFrame(columns=cols)
    query = "SELECT id, recipe_name, category, time, details_json, is_favorite, created_at FROM recipes WHERE user_id = ?"
    params = [uid]
    if favorite_only:
        query += " AND is_favorite = 1"
    query += " ORDER BY id DESC"
    
    with get_connection() as conn:
        df = pd.read_sql_query(query, conn, params=params)
    return df

def toggle_favorite(recipe_id, current_status):
    """お気に入りフラグの切り替え"""
    uid = get_current_user_id()
    if uid is None:
        return
    new_status = 0 if current_status == 1 else 1
    with get_connection() as conn:
        conn.execute(
            "UPDATE recipes SET is_favorite = ? WHERE id = ? AND user_id = ?",
            (new_status, recipe_id, uid),
        )

def delete_recipe(recipe_id):
    """レシピ履歴の削除"""
    uid = get_current_user_id()
    if uid is None:
        return
    with get_connection() as conn:
        conn.execute("DELETE FROM recipes WHERE id = ? AND user_id = ?", (recipe_id, uid))

def _ingredient_names_from_recipe(recipe):
    names = []
    seen = set()
    for ing in collect_required_ingredients(recipe or {}):
        if isinstance(ing, dict):
            raw = ing.get("name") or ""
        else:
            raw = ing
        name = clean_ingredient_name(raw) or str(raw or "").strip()
        key = _normalize_shopping_name(name)
        if name and key not in seen:
            seen.add(key)
            names.append(name)
    return names

def _intake_people_count(recipe):
    """摂取ログに使う人数。指定がなければ servings の数字、なければ 1。"""
    recipe = recipe or {}
    raw = recipe.get("_intake_people")
    if raw not in (None, ""):
        try:
            n = int(raw)
            if n > 0:
                return n
        except (TypeError, ValueError):
            pass
    found = re.search(r"(\d+)", str(recipe.get("servings") or ""))
    if not found:
        return 1
    try:
        n = int(found.group(1))
    except (TypeError, ValueError):
        return 1
    return n if n > 0 else 1


def _coerce_bool_flag(value):
    if isinstance(value, bool):
        return value
    if value in (1, "1", "true", "True", "yes"):
        return True
    if value in (0, "0", "false", "False", "no", None, ""):
        return False
    return bool(value)


def _recipe_kcal_value(recipe):
    recipe = recipe or {}
    raw = recipe.get("total_calories")
    if raw in (None, ""):
        raw = recipe.get("calories")
    try:
        return float(raw or 0)
    except (TypeError, ValueError):
        return 0.0


def _infer_cook_flags(recipe):
    """時短・ヘルシー・冒険フラグをレシピ属性から推定する。"""
    recipe = recipe or {}
    mid = str(recipe.get("master_id") or "")
    source = str(recipe.get("source") or "")
    category = str(recipe.get("category") or recipe.get("genre") or "")
    name = str(recipe.get("recipe_name") or "")
    minutes = None
    raw_time = recipe.get("cooking_time")
    if raw_time in (None, ""):
        raw_time = recipe.get("time")
    try:
        if raw_time not in (None, ""):
            minutes = int(raw_time)
    except (TypeError, ValueError):
        found = re.search(r"(\d+)", str(raw_time or ""))
        if found:
            minutes = int(found.group(1))
    if minutes is not None and minutes > 180:
        minutes = None
    kcal = _recipe_kcal_value(recipe)
    people = _intake_people_count(recipe)
    per_kcal = kcal / max(1, people) if kcal else 0
    blob = " ".join(
        [name, category, source, mid] + _ingredient_names_from_recipe(recipe)
    )
    included = " ".join(str(x) for x in (recipe.get("included_nutrients") or []))
    blob = blob + " " + included

    is_quick = recipe.get("is_quick")
    if is_quick is None:
        is_quick = (
            (minutes is not None and minutes <= 20)
            or mid.startswith("quick-")
            or mid.startswith("set-")
            or source in {"quick_meal", "breakfast_set"}
            or "時短" in blob
        )
    is_healthy = recipe.get("is_healthy")
    if is_healthy is None:
        is_healthy = bool(
            (per_kcal and per_kcal <= 400)
            or any(
                token in blob
                for token in ("サラダ", "おひたし", "減塩", "ヘルシー", "ブロッコリー", "食物繊維")
            )
        )
    is_adventurous = recipe.get("is_adventurous")
    if is_adventurous is None:
        is_adventurous = source in {"ai", "leftover", "rescue"} or any(
            token in blob
            for token in ("アレンジ", "エスニック", "残り物", "レスキュー", "冒険")
        )
    return {
        "is_quick": _coerce_bool_flag(is_quick),
        "is_healthy": _coerce_bool_flag(is_healthy),
        "is_adventurous": _coerce_bool_flag(is_adventurous),
        "cooking_time": minutes,
        "calories": per_kcal,
    }


def estimate_recipe_nutrition_facts(recipe, people=None):
    """1人分の推定栄養素（kcal / PFC / 食物繊維 / 食塩）。"""
    recipe = recipe or {}
    kcal_total = _recipe_kcal_value(recipe)
    n = people if people not in (None, "") else _intake_people_count(recipe)
    try:
        n = max(1, int(n))
    except (TypeError, ValueError):
        n = 1
    kcal = kcal_total / n if kcal_total else 0.0
    names = _ingredient_names_from_recipe(recipe)
    name = str(recipe.get("recipe_name") or "")
    included = [str(x) for x in (recipe.get("included_nutrients") or [])]
    blob = " ".join([name] + names + included)
    protein_w, fat_w, carb_w = 0.16, 0.26, 0.58
    if any(token in blob for token in ("鶏", "卵", "たまご", "豆腐", "納豆", "鮭", "サバ", "ヨーグルト")):
        protein_w, fat_w, carb_w = 0.22, 0.24, 0.54
    if any(token in blob for token in ("ご飯", "ごはん", "米", "パスタ", "パン", "麺", "トースト")):
        carb_w = max(carb_w, 0.55)
        protein_w = min(protein_w, 0.18)
        fat_w = max(0.12, 1.0 - protein_w - carb_w)
    if any(token in blob for token in ("サラダ", "おひたし", "野菜", "ブロッコリー")):
        protein_w, fat_w, carb_w = 0.12, 0.18, 0.70
    if kcal <= 0:
        kcal = 320.0
    protein = round(kcal * protein_w / 4.0, 1)
    fat = round(kcal * fat_w / 9.0, 1)
    carb = round(kcal * carb_w / 4.0, 1)
    if "たんぱく質" in included:
        protein = max(protein, round(kcal * 0.20 / 4.0, 1))
    salt = 2.2
    if any(token in blob for token in ("減塩",)):
        salt = 1.4
    if any(token in blob for token in ("しょうゆ", "醤油", "味噌", "みそ", "丼", "麺", "スープ")):
        salt = max(salt, 2.6)
    if "塩" in included or "食塩" in included:
        salt = min(salt, 1.8)
    fiber = 2.5
    if any(token in blob for token in ("野菜", "きのこ", "サラダ", "ほうれん草", "キャベツ", "納豆", "ごぼう")):
        fiber = 4.5
    if "食物繊維" in included:
        fiber = max(fiber, 5.0)
    facts = {
        "calories": int(round(kcal)),
        "protein_g": protein,
        "fat_g": fat,
        "carbohydrate_g": carb,
        "fiber_g": round(fiber, 1),
        "salt_g": round(salt, 1),
    }
    preset = recipe.get("nutrition_facts") if isinstance(recipe.get("nutrition_facts"), dict) else {}
    for key in facts:
        if preset.get(key) not in (None, ""):
            try:
                facts[key] = float(preset[key]) if key != "calories" else int(round(float(preset[key])))
            except (TypeError, ValueError):
                pass
    return facts


def _empty_nutrition_totals():
    return {
        "calories": 0.0,
        "protein_g": 0.0,
        "fat_g": 0.0,
        "carbohydrate_g": 0.0,
        "fiber_g": 0.0,
        "salt_g": 0.0,
        "count": 0,
    }


def add_daily_nutrition_log(
    nutrition,
    recipe=None,
    slot="",
    source="",
    meal_date="",
    conn=None,
    user_id=None,
):
    """当日の摂取栄養ログに1食分を加算する。"""
    uid = user_id if user_id is not None else get_current_user_id()
    if uid is None:
        return False
    recipe = recipe or {}
    facts = dict(nutrition or {}) if isinstance(nutrition, dict) else {}
    if not facts:
        facts = estimate_recipe_nutrition_facts(recipe)
    log_date = str(meal_date or date.today())[:10]
    if len(log_date) != 10:
        log_date = date.today().isoformat()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    payload = {
        "recipe_name": recipe.get("recipe_name") or "無題レシピ",
        "master_id": recipe.get("master_id") or "",
        "slot": slot or recipe.get("slot") or "",
        "source": source or recipe.get("source") or "",
        "nutrition": facts,
        "implied_staple": recipe.get("implied_staple")
        or (facts.get("implied_staple") if isinstance(facts, dict) else None),
    }
    values = (
        log_date,
        payload["recipe_name"],
        float(facts.get("calories") or 0),
        float(facts.get("protein_g") or 0),
        float(facts.get("fat_g") or 0),
        float(facts.get("carbohydrate_g") or 0),
        float(facts.get("fiber_g") or 0),
        float(facts.get("salt_g") or 0),
        payload["slot"],
        payload["source"],
        json.dumps(payload, ensure_ascii=False),
        now,
        uid,
    )
    sql = (
        "INSERT INTO daily_nutrition_logs ("
        "log_date, recipe_name, calories, protein_g, fat_g, carbohydrate_g, "
        "fiber_g, salt_g, slot, source, nutrients_json, created_at, user_id"
        ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
    )
    if conn is not None:
        conn.execute(sql, values)
        return True
    with get_connection() as owned:
        owned.execute(sql, values)
    return True


def get_daily_nutrition_entries(log_date=None, limit=40):
    """指定日の摂取ログ明細。"""
    uid = get_current_user_id()
    if uid is None:
        return []
    day = str(log_date or date.today())[:10]
    try:
        cap = max(1, int(limit or 40))
    except (TypeError, ValueError):
        cap = 40
    with get_connection() as conn:
        cols = [
            row[1] for row in conn.execute("PRAGMA table_info(daily_nutrition_logs)").fetchall()
        ]
        if "log_date" not in cols:
            return []
        json_col = ", nutrients_json" if "nutrients_json" in cols else ""
        rows = conn.execute(
            f"""
            SELECT recipe_name, calories, protein_g, fat_g, carbohydrate_g,
                   fiber_g, salt_g, slot, source, created_at{json_col}
            FROM daily_nutrition_logs
            WHERE user_id = ? AND log_date = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (uid, day, cap),
        ).fetchall()
    entries = []
    for row in rows:
        implied = None
        try:
            parsed = json.loads(row[10] or "{}") if len(row) > 10 else {}
            if isinstance(parsed, dict):
                implied = parsed.get("implied_staple")
                if not implied and isinstance(parsed.get("nutrition"), dict):
                    implied = parsed["nutrition"].get("implied_staple")
        except (TypeError, json.JSONDecodeError, IndexError):
            implied = None
        entries.append(
            {
                "recipe_name": row[0] or "無題レシピ",
                "calories": float(row[1] or 0),
                "protein_g": float(row[2] or 0),
                "fat_g": float(row[3] or 0),
                "carbohydrate_g": float(row[4] or 0),
                "fiber_g": float(row[5] or 0),
                "salt_g": float(row[6] or 0),
                "slot": row[7] or "",
                "source": row[8] or "",
                "created_at": row[9] or "",
                "implied_staple": implied if isinstance(implied, dict) else None,
            }
        )
    return entries


def get_daily_nutrition_totals(log_date=None):
    """指定日の摂取栄養合計。"""
    empty = _empty_nutrition_totals()
    uid = get_current_user_id()
    if uid is None:
        return empty
    day = str(log_date or date.today())[:10]
    with get_connection() as conn:
        cols = [
            row[1] for row in conn.execute("PRAGMA table_info(daily_nutrition_logs)").fetchall()
        ]
        if "log_date" not in cols:
            return empty
        row = conn.execute(
            """
            SELECT COALESCE(SUM(calories), 0), COALESCE(SUM(protein_g), 0),
                   COALESCE(SUM(fat_g), 0), COALESCE(SUM(carbohydrate_g), 0),
                   COALESCE(SUM(fiber_g), 0), COALESCE(SUM(salt_g), 0),
                   COUNT(*)
            FROM daily_nutrition_logs
            WHERE user_id = ? AND log_date = ?
            """,
            (uid, day),
        ).fetchone()
    if not row:
        return empty
    return {
        "calories": float(row[0] or 0),
        "protein_g": float(row[1] or 0),
        "fat_g": float(row[2] or 0),
        "carbohydrate_g": float(row[3] or 0),
        "fiber_g": float(row[4] or 0),
        "salt_g": float(row[5] or 0),
        "count": int(row[6] or 0),
    }


def log_cooked_recipe(
    recipe,
    conn=None,
    cooked_by_user_id=None,
    eater_user_ids=None,
    group_id=None,
):
    """「作った」押下時の調理ログを保存する"""
    recipe = recipe or {}
    flags = _infer_cook_flags(recipe)
    facts = recipe.get("nutrition_facts") if isinstance(recipe.get("nutrition_facts"), dict) else {}
    if not facts:
        facts = estimate_recipe_nutrition_facts(recipe)
    payload = {
        "recipe_name": recipe.get("recipe_name") or "無題レシピ",
        "ingredients": _ingredient_names_from_recipe(recipe),
        "composition": recipe.get("composition") or [],
        "category": recipe.get("category") or "",
        "genre": recipe.get("genre") or recipe.get("category") or "",
        "master_id": recipe.get("master_id") or "",
        "calories": flags.get("calories") or facts.get("calories") or 0,
        "cooking_time": flags.get("cooking_time") if flags.get("cooking_time") is not None else recipe.get("cooking_time") or recipe.get("time") or "",
        "source": recipe.get("source") or "",
        "slot": recipe.get("slot") or "",
        "is_quick": flags["is_quick"],
        "is_healthy": flags["is_healthy"],
        "is_adventurous": flags["is_adventurous"],
        "nutrition": facts,
        "included_nutrients": list(recipe.get("included_nutrients") or []),
        "stamp": str(recipe.get("stamp") or "").strip(),
        "quick_comment": str(recipe.get("quick_comment") or "").strip(),
        "difficulty": str(recipe.get("difficulty") or "").strip(),
        "memo": str(recipe.get("memo") or "").strip(),
        "mbti_type": str(recipe.get("mbti_type") or "").strip().upper(),
    }
    stamp = payload["stamp"]
    comment = payload["quick_comment"]
    if stamp == "⏱時短" or "簡単" in comment:
        payload["is_quick"] = True
        flags["is_quick"] = True
    if stamp == "🥦ヘルシー":
        payload["is_healthy"] = True
        flags["is_healthy"] = True
    uid = get_current_user_id()
    cook_id = int(cooked_by_user_id or uid or 0) or uid
    if uid is None and cook_id is None:
        return payload
    cook_id = int(cook_id or uid)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    eaters = []
    for raw in eater_user_ids if eater_user_ids is not None else [cook_id]:
        try:
            eater_id = int(raw)
        except (TypeError, ValueError):
            continue
        if eater_id not in eaters:
            eaters.append(eater_id)
    if not eaters:
        eaters = [cook_id]
    payload["cooked_by_user_id"] = cook_id
    payload["eater_user_ids"] = eaters
    sql = (
        "INSERT INTO cooking_logs (recipe_name, used_ingredients_json, cooked_at, user_id) "
        "VALUES (?, ?, ?, ?)"
    )
    target = conn
    owned = None
    if target is None:
        owned = get_connection()
        target = owned
    try:
        _ensure_group_schema(target)
        gid = group_id or _get_user_group_id(target, cook_id)
        if not gid:
            gid = ensure_personal_group(target, cook_id)
        payload["group_id"] = gid
        payload["cooked_by_name"] = _user_display_name(target, cook_id)
        payload["eater_names"] = [_user_display_name(target, eater_id) for eater_id in eaters]
        values = (
                payload["recipe_name"],
                json.dumps(payload, ensure_ascii=False),
            now,
            cook_id,
        )
        cur = target.execute(sql, values)
        log_id = cur.lastrowid
        cols = [row[1] for row in _pragma_table_info(target, "cooking_logs")]
        sets = []
        args = []
        if "stamp" in cols:
            sets.extend(["stamp = ?", "quick_comment = ?", "difficulty = ?"])
            args.extend([payload["stamp"], payload["quick_comment"], payload["difficulty"]])
        if "memo" in cols:
            sets.append("memo = ?")
            args.append(payload.get("memo") or "")
        if "cooked_by_user_id" in cols:
            sets.append("cooked_by_user_id = ?")
            args.append(cook_id)
        if "group_id" in cols and gid:
            sets.append("group_id = ?")
            args.append(gid)
        if sets:
            args.append(log_id)
            target.execute(
                f"UPDATE cooking_logs SET {', '.join(sets)} WHERE id = ?",
                tuple(args),
            )
        for eater_id in eaters:
            target.execute(
                """
                INSERT OR IGNORE INTO meal_eaters (cooking_log_id, user_id, created_at)
                VALUES (?, ?, ?)
                """,
                (log_id, eater_id, now),
            )
        payload["cooking_log_id"] = log_id
    finally:
        if owned is not None:
            owned.commit()
            owned.close()
    return payload


# 精白米めし（成分表）100g あたり。みなし主食の加算に使う。
COOKED_WHITE_RICE_PER_100G = {
    "calories": 168.0,
    "protein_g": 2.5,
    "fat_g": 0.3,
    "carbohydrate_g": 37.1,
    "fiber_g": 0.3,
    "salt_g": 0.0,
}
STAPLE_SLOT_LABELS = ("主食",)
STAPLE_MASTER_IDS = frozenset(
    {
        "tomato-pasta",
        "curry-rice",
        "fried-rice",
        "oyakodon",
        "quick-rice",
        "quick-natto-rice",
        "quick-tamago-kake",
        "quick-fried-egg-rice",
        "quick-toast",
        "quick-egg-toast",
        "quick-milk-toast",
        "quick-toast-yogurt",
    }
)
STAPLE_NAME_KEYS = (
    "丼",
    "うどん",
    "そば",
    "パスタ",
    "ラーメン",
    "チャーハン",
    "カレー",
    "ライス",
    "ご飯",
    "ごはん",
    "おにぎり",
    "寿司",
    "すし",
    "ピラフ",
    "トースト",
    "食パン",
    "麺",
    "パン",
)
STAPLE_CATEGORY_KEYS = ("主食", "ご飯もの", "麺類", "めん類")


def implied_cooked_rice_grams(gender="", age_group="", activity_level=""):
    """プロフィールから、1食あたりの白米（めし）目安 g を返す。"""
    age_base = {
        "10代": 200,
        "20代": 180,
        "30代": 170,
        "40代": 160,
        "50代": 150,
        "60代以上": 140,
    }
    grams = age_base.get(str(age_group or "").strip(), 160)
    sex = str(gender or "").strip()
    if sex == "男性":
        grams += 20
    elif sex == "女性":
        grams -= 10
    activity = str(activity_level or "")
    if "高い" in activity:
        grams += 20
    elif "低い" in activity:
        grams -= 20
    return int(min(220, max(120, grams)))


def cooked_rice_nutrition(grams):
    """白米（めし）grams 分の栄養。0g なら空。"""
    try:
        qty = float(grams or 0)
    except (TypeError, ValueError):
        qty = 0.0
    if qty <= 0:
        return {
            "calories": 0,
            "protein_g": 0.0,
            "fat_g": 0.0,
            "carbohydrate_g": 0.0,
            "fiber_g": 0.0,
            "salt_g": 0.0,
        }
    factor = qty / 100.0
    return {
        "calories": int(round(COOKED_WHITE_RICE_PER_100G["calories"] * factor)),
        "protein_g": round(COOKED_WHITE_RICE_PER_100G["protein_g"] * factor, 1),
        "fat_g": round(COOKED_WHITE_RICE_PER_100G["fat_g"] * factor, 1),
        "carbohydrate_g": round(COOKED_WHITE_RICE_PER_100G["carbohydrate_g"] * factor, 1),
        "fiber_g": round(COOKED_WHITE_RICE_PER_100G["fiber_g"] * factor, 1),
        "salt_g": round(COOKED_WHITE_RICE_PER_100G["salt_g"] * factor, 1),
    }


def _text_has_staple_marker(text):
    blob = str(text or "")
    if any(label in blob for label in STAPLE_CATEGORY_KEYS):
        return True
    return any(key in blob for key in STAPLE_NAME_KEYS)


def recipe_is_staple_meal(recipe):
    """主食（ご飯もの・麺類など）なら True。みなし白米は足さない。"""
    recipe = recipe or {}
    source = str(recipe.get("source") or "")
    if source == "breakfast_set" or recipe.get("set_parts") or recipe.get("set_part_ids"):
        return True
    mid = str(recipe.get("master_id") or recipe.get("id") or "").strip()
    if mid in STAPLE_MASTER_IDS:
        return True
    if mid.startswith("quick-") and any(
        token in mid for token in ("rice", "toast", "pasta", "udon", "noodle")
    ):
        return True
    slot = str(recipe.get("slot") or "")
    if any(label in slot for label in STAPLE_SLOT_LABELS) and slot not in (
        "朝食",
        "朝",
        "昼食",
        "昼",
        "夕食",
        "晩",
    ):
        return True
    composition = recipe.get("composition") or []
    if any(_text_has_staple_marker(item) for item in composition):
        return True
    for dish in recipe.get("dishes") or []:
        if not isinstance(dish, dict):
            continue
        if _text_has_staple_marker(dish.get("slot")) or _text_has_staple_marker(
            dish.get("recipe_name")
        ):
            return True
    if _text_has_staple_marker(recipe.get("category")):
        return True
    if _text_has_staple_marker(recipe.get("recipe_name") or recipe.get("name")):
        return True
    return False


def _profile_for_implied_staple(user_id=None, conn=None):
    """みなし主食用に、性別・年代・活動量と糖質オフ可否だけ読む。"""
    empty = {
        "gender": "",
        "age_group": "",
        "activity_level": "",
        "low_carb": False,
    }
    uid = user_id if user_id is not None else get_current_user_id()
    if uid is None:
        return empty

    def _read(handle):
        gender = age_group = activity = ""
        custom = []
        try:
            row = handle.execute(
                """
                SELECT gender, age_group, activity_level, diet_prefs_json
                FROM user_profiles WHERE user_id = ?
                """,
                (int(uid),),
            ).fetchone()
        except sqlite3.Error:
            row = None
        if row:
            gender = row[0] or ""
            age_group = row[1] or ""
            activity = row[2] or ""
            try:
                diet = json.loads(row[3] or "{}") if len(row) > 3 else {}
                if isinstance(diet, dict):
                    custom = list(diet.get("household_custom") or [])
            except (TypeError, json.JSONDecodeError):
                custom = []
        try:
            gid = _get_user_group_id(handle, uid)
            if gid:
                prow = handle.execute(
                    "SELECT household_prefs_json FROM groups WHERE id = ?",
                    (gid,),
                ).fetchone()
                if prow and prow[0]:
                    data = json.loads(prow[0])
                    if isinstance(data, dict) and data.get("household_custom"):
                        custom = list(data.get("household_custom") or [])
        except (sqlite3.Error, TypeError, json.JSONDecodeError):
            pass
        blob = " ".join(str(x) for x in custom)
        return {
            "gender": gender,
            "age_group": age_group,
            "activity_level": activity,
            "low_carb": "糖質" in blob or "ロカボ" in blob,
        }

    if conn is not None:
        return _read(conn)
    with get_connection() as owned:
        return _read(owned)


def implied_staple_for_eaten_recipe(recipe, user_id=None, conn=None):
    """
    主食以外を食べたときに足す、みなし白米。
    糖質オフなら小盛り（半分）。主食カテゴリなら None。
    """
    if recipe_is_staple_meal(recipe):
        return None
    profile = _profile_for_implied_staple(user_id, conn=conn)
    grams = implied_cooked_rice_grams(
        profile.get("gender") or "",
        profile.get("age_group") or "",
        profile.get("activity_level") or "",
    )
    low_carb = bool(profile.get("low_carb"))
    mode = "half" if low_carb else "full"
    if low_carb:
        grams = int(round(grams * 0.5))
    if grams <= 0:
        return None
    nutrition = cooked_rice_nutrition(grams)
    return {
        "name": "白米（めし）",
        "grams": grams,
        "mode": mode,
        "low_carb": low_carb,
        "reason": (
            "糖質オフのため主食は小盛りでみなし加算"
            if low_carb
            else "主食以外の料理のため白米をみなし加算"
        ),
        **nutrition,
    }


def apply_implied_staple_to_facts(facts, recipe, user_id=None, conn=None):
    """レシピ栄養にみなし主食を加算した facts とメタを返す。"""
    base = dict(facts or {})
    staple = implied_staple_for_eaten_recipe(recipe, user_id=user_id, conn=conn)
    if not staple:
        return base, None
    merged = dict(base)
    merged["calories"] = int(
        round(float(base.get("calories") or 0) + float(staple.get("calories") or 0))
    )
    for key in ("protein_g", "fat_g", "carbohydrate_g", "fiber_g", "salt_g"):
        merged[key] = round(
            float(base.get(key) or 0) + float(staple.get(key) or 0), 1
        )
    merged["implied_staple"] = {
        "name": staple.get("name"),
        "grams": staple.get("grams"),
        "mode": staple.get("mode"),
        "low_carb": staple.get("low_carb"),
        "reason": staple.get("reason"),
        "calories": staple.get("calories"),
        "carbohydrate_g": staple.get("carbohydrate_g"),
    }
    return merged, staple


def apply_cook_complete(
    recipe,
    nutrition=None,
    slot="",
    source="",
    meal_date="",
    stamp="",
    quick_comment="",
    difficulty="",
    mbti_type="",
    cooked_by_user_id=None,
    eater_user_ids=None,
    food_waste_g=0,
    saved_yen=None,
):
    """在庫減算・買い物リスト補充・調理ログ・当日栄養ログを一連で記録する。"""
    depleted = deduct_inventory_for_recipe(recipe)
    restock_depleted_to_shopping(depleted)
    try:
        recipe = dict(recipe or {})
        if slot:
            recipe["slot"] = slot
        if source:
            recipe["source"] = recipe.get("source") or source
        if stamp:
            recipe["stamp"] = stamp
        if quick_comment:
            recipe["quick_comment"] = quick_comment
        if difficulty:
            recipe["difficulty"] = difficulty
        if mbti_type:
            recipe["mbti_type"] = mbti_type
        base_facts = (
            nutrition if isinstance(nutrition, dict) else estimate_recipe_nutrition_facts(recipe)
        )
        recipe["nutrition_facts"] = base_facts
        uid = get_current_user_id()
        cook_id = cooked_by_user_id or uid
        eaters = list(eater_user_ids or [])
        if not eaters and uid is not None:
            eaters = [int(uid)]
        if saved_yen is None:
            try:
                saved_yen = int(float(recipe.get("estimated_cost") or 0))
            except (TypeError, ValueError):
                saved_yen = 0
        if cook_id is not None:
            with get_connection() as conn:
                logged = log_cooked_recipe(
                    recipe,
                    conn=conn,
                    cooked_by_user_id=cook_id,
                    eater_user_ids=eaters,
                )
                _create_pending_cook_evaluations(conn, logged, eaters)
                _bump_cook_achievements(
                    conn,
                    cook_id,
                    food_waste_g=food_waste_g,
                    saved_yen=saved_yen,
                )
                for eater_id in eaters:
                    eater_facts, staple_meta = apply_implied_staple_to_facts(
                        dict(base_facts), recipe, user_id=eater_id, conn=conn
                    )
                    log_recipe = dict(recipe)
                    log_recipe["nutrition_facts"] = eater_facts
                    if staple_meta:
                        log_recipe["implied_staple"] = staple_meta
                    add_daily_nutrition_log(
                        eater_facts,
                        recipe=log_recipe,
                        slot=slot or recipe.get("slot") or "",
                        source=source or recipe.get("source") or "",
                        meal_date=meal_date,
                        conn=conn,
                        user_id=eater_id,
                    )
                    _bump_nutrition_badge(conn, eater_id)
    except Exception:
        pass
    return depleted


def _create_pending_cook_evaluations(conn, logged, eater_user_ids):
    """食べた人それぞれに、後から入力できる調理後評価を用意する。"""
    logged = logged if isinstance(logged, dict) else {}
    log_id = logged.get("cooking_log_id")
    if not log_id:
        return
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    recipe_name = str(logged.get("recipe_name") or "").strip() or "料理"
    master_id = str(logged.get("master_id") or "").strip()
    cook_id = logged.get("cooked_by_user_id")
    cook_name = str(logged.get("cooked_by_name") or "").strip()
    seen = set()
    for raw in eater_user_ids or []:
        try:
            eater_id = int(raw)
        except (TypeError, ValueError):
            continue
        if eater_id in seen:
            continue
        seen.add(eater_id)
        conn.execute(
            """
            INSERT OR IGNORE INTO cook_evaluations (
                cooking_log_id, user_id, recipe_name, master_id,
                cooked_by_user_id, cooked_by_name, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?)
            """,
            (
                int(log_id),
                eater_id,
                recipe_name,
                master_id,
                int(cook_id) if cook_id is not None else None,
                cook_name,
                now,
                now,
            ),
        )


def list_pending_cook_evaluations(user_id=None):
    """ログイン中ユーザーがまだ書いていない調理後評価。"""
    uid = user_id if user_id is not None else get_current_user_id()
    if uid is None:
        return []
    try:
        with get_connection() as conn:
            _ensure_group_schema(conn)
            rows = conn.execute(
                """
                SELECT id, cooking_log_id, recipe_name, master_id,
                       cooked_by_user_id, cooked_by_name, created_at
                FROM cook_evaluations
                WHERE user_id = ? AND status = 'pending'
                ORDER BY id DESC
                LIMIT 20
                """,
                (int(uid),),
            ).fetchall()
    except sqlite3.Error:
        return []
    out = []
    for row in rows:
        out.append(
            {
                "id": int(row[0]),
                "cooking_log_id": int(row[1]) if row[1] is not None else None,
                "recipe_name": row[2] or "料理",
                "master_id": row[3] or "",
                "cooked_by_user_id": int(row[4]) if row[4] is not None else None,
                "cooked_by_name": row[5] or "",
                "created_at": row[6] or "",
            }
        )
    return out


def _pending_eval_row(conn, eval_id, user_id):
    return conn.execute(
        """
        SELECT id, cooking_log_id, recipe_name, master_id, status
        FROM cook_evaluations
        WHERE id = ? AND user_id = ?
        """,
        (int(eval_id), int(user_id)),
    ).fetchone()


def complete_cook_evaluation(
    eval_id,
    portion="",
    taste_intensity="",
    rating=None,
    comment="",
    difficulty="",
):
    """食べた人アカウントの調理後評価を保存する。"""
    uid = get_current_user_id()
    if uid is None or eval_id in (None, ""):
        return False
    label = str(difficulty or "").strip()
    if label not in DIFFICULTY_CHOICES:
        label = ""
    try:
        rating_n = int(rating) if rating not in (None, "") else None
    except (TypeError, ValueError):
        rating_n = None
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        with get_connection() as conn:
            _ensure_group_schema(conn)
            row = _pending_eval_row(conn, eval_id, uid)
            if not row or str(row[4] or "") != "pending":
                return False
            conn.execute(
                """
                UPDATE cook_evaluations
                SET status = 'done',
                    portion = ?,
                    taste_intensity = ?,
                    rating = ?,
                    comment = ?,
                    difficulty = ?,
                    updated_at = ?
                WHERE id = ? AND user_id = ?
                """,
                (
                    str(portion or "").strip(),
                    str(taste_intensity or "").strip(),
                    rating_n,
                    str(comment or "").strip(),
                    label,
                    now,
                    int(eval_id),
                    int(uid),
                ),
            )
        return True
    except sqlite3.Error:
        return False


def skip_cook_evaluation(eval_id):
    uid = get_current_user_id()
    if uid is None or eval_id in (None, ""):
        return False
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        with get_connection() as conn:
            _ensure_group_schema(conn)
            cur = conn.execute(
                """
                UPDATE cook_evaluations
                SET status = 'skipped', updated_at = ?
                WHERE id = ? AND user_id = ? AND status = 'pending'
                """,
                (now, int(eval_id), int(uid)),
            )
            return cur.rowcount > 0
    except sqlite3.Error:
        return False


def find_pending_cook_evaluation(master_id="", recipe_name="", cooking_log_id=None):
    """直近の未入力評価を、レシピまたは調理ログから探す。"""
    uid = get_current_user_id()
    if uid is None:
        return None
    mid = str(master_id or "").strip()
    name = str(recipe_name or "").strip()
    try:
        log_id = int(cooking_log_id) if cooking_log_id not in (None, "") else None
    except (TypeError, ValueError):
        log_id = None
    try:
        with get_connection() as conn:
            _ensure_group_schema(conn)
            if log_id is not None:
                row = conn.execute(
                    """
                    SELECT id, cooking_log_id, recipe_name, master_id,
                           cooked_by_user_id, cooked_by_name, created_at
                    FROM cook_evaluations
                    WHERE user_id = ? AND status = 'pending' AND cooking_log_id = ?
                    ORDER BY id DESC LIMIT 1
                    """,
                    (int(uid), log_id),
                ).fetchone()
            elif mid:
                row = conn.execute(
                    """
                    SELECT id, cooking_log_id, recipe_name, master_id,
                           cooked_by_user_id, cooked_by_name, created_at
                    FROM cook_evaluations
                    WHERE user_id = ? AND status = 'pending' AND master_id = ?
                    ORDER BY id DESC LIMIT 1
                    """,
                    (int(uid), mid),
                ).fetchone()
            elif name:
                row = conn.execute(
                    """
                    SELECT id, cooking_log_id, recipe_name, master_id,
                           cooked_by_user_id, cooked_by_name, created_at
                    FROM cook_evaluations
                    WHERE user_id = ? AND status = 'pending' AND recipe_name = ?
                    ORDER BY id DESC LIMIT 1
                    """,
                    (int(uid), name),
                ).fetchone()
            else:
                row = None
    except sqlite3.Error:
        return None
    if not row:
        return None
    return {
        "id": int(row[0]),
        "cooking_log_id": int(row[1]) if row[1] is not None else None,
        "recipe_name": row[2] or "料理",
        "master_id": row[3] or "",
        "cooked_by_user_id": int(row[4]) if row[4] is not None else None,
        "cooked_by_name": row[5] or "",
        "created_at": row[6] or "",
    }


def _parse_log_payload(recipe_name, raw_json, cooked_at, source):
    ingredients = []
    extra = {}
    try:
        data = json.loads(raw_json) if raw_json else {}
        if isinstance(data, dict):
            extra = data
            ingredients = data.get("ingredients") or [
                (x.get("name") if isinstance(x, dict) else x)
                for x in (data.get("used_ingredients") or [])
            ]
            recipe_name = data.get("recipe_name") or recipe_name
        elif isinstance(data, list):
            ingredients = [
                (x.get("name") if isinstance(x, dict) else x) for x in data
            ]
    except Exception:
        ingredients = []
        extra = {}
    cleaned = []
    for n in ingredients:
        name = clean_ingredient_name(n) or str(n or "").strip()
        if name:
            cleaned.append(name)
    minutes = extra.get("cooking_time")
    try:
        if minutes not in (None, ""):
            minutes = int(minutes)
        else:
            minutes = None
    except (TypeError, ValueError):
        found = re.search(r"(\d+)", str(minutes or ""))
        minutes = int(found.group(1)) if found else None
    return {
        "recipe_name": recipe_name or "無題レシピ",
        "ingredients": cleaned,
        "cooked_at": cooked_at,
        "source": extra.get("source") or source,
        "master_id": extra.get("master_id") or "",
        "calories": extra.get("calories"),
        "category": extra.get("category") or extra.get("genre") or "",
        "genre": extra.get("genre") or extra.get("category") or "",
        "cooking_time": minutes,
        "slot": extra.get("slot") or "",
        "is_quick": extra.get("is_quick"),
        "is_healthy": extra.get("is_healthy"),
        "is_adventurous": extra.get("is_adventurous"),
        "nutrition": extra.get("nutrition") if isinstance(extra.get("nutrition"), dict) else {},
        "included_nutrients": list(extra.get("included_nutrients") or []),
        "stamp": extra.get("stamp") or "",
        "quick_comment": extra.get("quick_comment") or "",
        "difficulty": extra.get("difficulty") or "",
        "memo": extra.get("memo") or extra.get("comment") or extra.get("quick_comment") or "",
        "portion": extra.get("portion") or "",
        "taste_intensity": extra.get("taste_intensity") or "",
        "rating": extra.get("rating"),
        "comment": extra.get("comment") or extra.get("memo") or "",
        "mbti_type": extra.get("mbti_type") or "",
        "cooked_by_user_id": extra.get("cooked_by_user_id"),
        "eater_user_ids": list(extra.get("eater_user_ids") or []),
        "cooked_by_name": extra.get("cooked_by_name") or "",
        "eater_names": list(extra.get("eater_names") or []),
        "composition": list(extra.get("composition") or []),
        "dishes": list(extra.get("dishes") or []),
        "set_parts": list(extra.get("set_parts") or []),
        "set_part_ids": list(extra.get("set_part_ids") or []),
    }


def _flags_from_history_item(item):
    item = item or {}
    if item.get("is_quick") is not None or item.get("is_healthy") is not None:
        return {
            "is_quick": _coerce_bool_flag(item.get("is_quick")),
            "is_healthy": _coerce_bool_flag(item.get("is_healthy")),
            "is_adventurous": _coerce_bool_flag(item.get("is_adventurous")),
        }
    return _infer_cook_flags(
        {
            "recipe_name": item.get("recipe_name"),
            "master_id": item.get("master_id"),
            "category": item.get("category"),
            "source": item.get("source"),
            "cooking_time": item.get("cooking_time"),
            "calories": item.get("calories"),
            "used_ingredients": [{"name": n} for n in (item.get("ingredients") or [])],
            "included_nutrients": item.get("included_nutrients") or [],
        }
    )


def get_recent_cooking_history(days=7, limit=10):
    """「この料理を作った！」で記録された調理完了ログのみを返す"""
    uid = get_current_user_id()
    if uid is None:
        return []
    history = []
    cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    try:
        cap = max(1, int(limit or 10))
    except (TypeError, ValueError):
        cap = 10
    with get_connection() as conn:
        log_cols = [
            row[1] for row in conn.execute("PRAGMA table_info(cooking_logs)").fetchall()
        ]
        if not log_cols:
            return []
        has_eval_cols = all(
            col in log_cols for col in ("stamp", "quick_comment", "difficulty")
        )
        has_memo = "memo" in log_cols
        select_parts = ["id", "recipe_name", "used_ingredients_json", "cooked_at"]
        if has_eval_cols:
            select_parts.extend(
                [
                    "COALESCE(stamp, '')",
                    "COALESCE(quick_comment, '')",
                    "COALESCE(difficulty, '')",
                ]
            )
        if has_memo:
            select_parts.append("COALESCE(memo, '')")
        select_sql = "SELECT " + ", ".join(select_parts) + " FROM cooking_logs"
        has_eaters = True
        try:
            conn.execute("SELECT 1 FROM meal_eaters LIMIT 1")
        except sqlite3.Error:
            has_eaters = False
        has_cooked_by = "cooked_by_user_id" in log_cols
        if has_eaters and has_cooked_by:
            where_sql = (
                " WHERE (user_id = ? OR cooked_by_user_id = ? OR id IN "
                "(SELECT cooking_log_id FROM meal_eaters WHERE user_id = ?))"
            )
            where_params = (uid, uid, uid)
        else:
            where_sql = " WHERE user_id = ?"
            where_params = (uid,)
        rows = conn.execute(
            select_sql + where_sql + " AND cooked_at >= ? ORDER BY id DESC",
            where_params + (cutoff,),
        ).fetchall()
        if not rows:
            rows = conn.execute(
                select_sql + where_sql + " ORDER BY id DESC LIMIT ?",
                where_params + (cap,),
            ).fetchall()
        for row in rows:
            log_id, name, payload, cooked_at = row[0], row[1], row[2], row[3]
            item = _parse_log_payload(name, payload, cooked_at, "調理完了")
            try:
                item["id"] = int(log_id)
                item["cooking_log_id"] = int(log_id)
            except (TypeError, ValueError):
                item["id"] = log_id
                item["cooking_log_id"] = log_id
            idx = 4
            if has_eval_cols and len(row) > idx + 2:
                if not item.get("stamp"):
                    item["stamp"] = str(row[idx] or "")
                if not item.get("quick_comment"):
                    item["quick_comment"] = str(row[idx + 1] or "")
                if not item.get("difficulty"):
                    item["difficulty"] = str(row[idx + 2] or "")
                idx += 3
            if has_memo and len(row) > idx:
                col_memo = str(row[idx] or "").strip()
                if col_memo or not item.get("memo"):
                    item["memo"] = col_memo
            note = str(item.get("memo") or "").strip() or str(
                item.get("quick_comment") or ""
            ).strip()
            item["memo"] = note
            if note and not item.get("quick_comment"):
                item["quick_comment"] = note
            history.append(item)
    return history[:cap]


def list_recipe_cook_logs(master_id="", recipe_name="", limit=8):
    """同じレシピの調理ログを新しい順で返す。メモの表示・編集用。"""
    try:
        cap = max(1, int(limit or 8))
    except (TypeError, ValueError):
        cap = 8
    history = get_recent_cooking_history(days=365, limit=120)
    mid = str(master_id or "").strip()
    name = str(recipe_name or "").strip()
    out = []
    for item in history:
        item_mid = str(item.get("master_id") or "").strip()
        item_name = str(item.get("recipe_name") or "").strip()
        same_id = bool(mid) and item_mid == mid
        same_name = bool(name) and item_name == name
        if same_id or (not mid and same_name) or (mid and not item_mid and same_name):
            out.append(item)
        if len(out) >= cap:
            break
    return out


def _clamp_last_servings(value, default=2):
    try:
        n = int(value)
    except (TypeError, ValueError):
        n = int(default or 2)
    if n not in (1, 2, 3, 4):
        return int(default or 2)
    return n


def get_latest_cook_log_for_recipe(
    master_id="",
    recipe_name="",
    exclude_cooking_log_id=None,
):
    """同じレシピの直近の完了評価。今入力中の pending 行は含めない。"""
    uid = get_current_user_id()
    if uid is None:
        return None
    mid = str(master_id or "").strip()
    name = str(recipe_name or "").strip()
    try:
        skip = int(exclude_cooking_log_id) if exclude_cooking_log_id not in (None, "") else None
    except (TypeError, ValueError):
        skip = None

    def _pack(portion, taste, rating, comment, difficulty, cooked_at, log_id, source_mid, source_name):
        try:
            rating_n = int(rating) if rating not in (None, "") else 3
        except (TypeError, ValueError):
            rating_n = 3
        if rating_n < 1 or rating_n > 5:
            rating_n = 3
        note = str(comment or "").strip()
        return {
            "cooking_log_id": log_id,
            "recipe_name": source_name or name,
            "master_id": source_mid or mid,
            "portion": str(portion or "").strip(),
            "taste_intensity": str(taste or "").strip(),
            "rating": rating_n,
            "comment": note,
            "memo": note,
            "difficulty": str(difficulty or "").strip(),
            "cooked_at": cooked_at or "",
        }

    try:
        with get_connection() as conn:
            _ensure_group_schema(conn)
            clauses = ["user_id = ?", "status = 'done'"]
            params = [int(uid)]
            if mid:
                clauses.append("master_id = ?")
                params.append(mid)
            elif name:
                clauses.append("recipe_name = ?")
                params.append(name)
            else:
                return None
            if skip is not None:
                clauses.append("cooking_log_id != ?")
                params.append(skip)
            row = conn.execute(
                f"""
                SELECT cooking_log_id, recipe_name, master_id, portion, taste_intensity,
                       rating, comment, difficulty, updated_at, created_at
                FROM cook_evaluations
                WHERE {' AND '.join(clauses)}
                ORDER BY id DESC
                LIMIT 1
                """,
                tuple(params),
            ).fetchone()
            if row:
                return _pack(
                    row[3],
                    row[4],
                    row[5],
                    row[6],
                    row[7],
                    row[8] or row[9],
                    row[0],
                    row[2],
                    row[1],
                )
    except sqlite3.Error:
        pass
    history = list_recipe_cook_logs(master_id=mid, recipe_name=name, limit=8)
    for item in history:
        log_id = item.get("cooking_log_id") or item.get("id")
        try:
            if skip is not None and int(log_id) == skip:
                continue
        except (TypeError, ValueError):
            pass
        portion = str(item.get("portion") or "").strip()
        taste = str(item.get("taste_intensity") or "").strip()
        comment = str(item.get("memo") or item.get("comment") or item.get("quick_comment") or "").strip()
        rating = item.get("rating")
        difficulty = str(item.get("difficulty") or "").strip()
        if not (portion or taste or comment or rating not in (None, "") or difficulty):
            continue
        return _pack(
            portion,
            taste,
            rating,
            comment,
            difficulty,
            item.get("cooked_at"),
            log_id,
            item.get("master_id"),
            item.get("recipe_name"),
        )
    return None


def _user_can_access_cooking_log(conn, log_id, uid):
    try:
        wanted = int(log_id)
        user_id = int(uid)
    except (TypeError, ValueError):
        return False
    cols = [row[1] for row in _pragma_table_info(conn, "cooking_logs")]
    cook_col = "cooked_by_user_id" if "cooked_by_user_id" in cols else "user_id"
    row = conn.execute(
        f"SELECT user_id, {cook_col} FROM cooking_logs WHERE id = ?",
        (wanted,),
    ).fetchone()
    if not row:
        return False
    owner, cooker = row[0], row[1]
    try:
        if int(owner) == user_id:
            return True
        if cooker is not None and int(cooker) == user_id:
            return True
    except (TypeError, ValueError):
        pass
    try:
        eater = conn.execute(
            "SELECT 1 FROM meal_eaters WHERE cooking_log_id = ? AND user_id = ?",
            (wanted, user_id),
        ).fetchone()
        if eater:
            return True
    except sqlite3.Error:
        pass
    family = set(_family_user_ids(conn, user_id) or [])
    try:
        if owner is not None and int(owner) in family:
            return True
        if cooker is not None and int(cooker) in family:
            return True
    except (TypeError, ValueError):
        pass
    return False


def update_cooking_log_memo(log_id, memo=""):
    """作った料理のメモを、調理ログへ保存する。"""
    uid = get_current_user_id()
    if uid is None or log_id in (None, ""):
        return False
    text = str(memo or "").strip()
    try:
        wanted = int(log_id)
    except (TypeError, ValueError):
        return False
    try:
        with get_connection() as conn:
            if not _user_can_access_cooking_log(conn, wanted, uid):
                return False
            row = conn.execute(
                "SELECT used_ingredients_json FROM cooking_logs WHERE id = ?",
                (wanted,),
            ).fetchone()
            if not row:
                return False
            try:
                payload = json.loads(row[0]) if row[0] else {}
            except (TypeError, json.JSONDecodeError, ValueError):
                payload = {}
            if not isinstance(payload, dict):
                payload = {}
            payload["memo"] = text
            cols = [col[1] for col in _pragma_table_info(conn, "cooking_logs")]
            encoded = json.dumps(payload, ensure_ascii=False)
            if "memo" in cols:
                conn.execute(
                    "UPDATE cooking_logs SET used_ingredients_json = ?, memo = ? WHERE id = ?",
                    (encoded, text, wanted),
                )
            else:
                conn.execute(
                    "UPDATE cooking_logs SET used_ingredients_json = ? WHERE id = ?",
                    (encoded, wanted),
                )
        return True
    except sqlite3.Error:
        return False


def get_cooking_logs_summary(days=365, limit=500):
    """味覚プロファイル / calculate-mbti 用の調理回数サマリー。"""
    history = get_recent_cooking_history(days=days, limit=limit)
    total = 0
    quick = 0
    healthy = 0
    adventurous = 0
    for item in history:
        total += 1
        flags = _flags_from_history_item(item)
        if flags.get("is_quick"):
            quick += 1
        if flags.get("is_healthy"):
            healthy += 1
        if flags.get("is_adventurous"):
            adventurous += 1
    return {
        "total_cooked": total,
        "quick_recipes_count": quick,
        "healthy_recipes_count": healthy,
        "adventurous_recipes_count": adventurous,
    }

def format_qty(val):
    """数値表示を整形（例: 1.0 -> 1, 0.5 -> 0.5）"""
    try:
        f_val = float(val)
        if f_val.is_integer():
            return str(int(f_val))
        return f"{f_val:.2f}".rstrip("0").rstrip(".")
    except Exception:
        return str(val)

def parse_expiry_date(val):
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    s = str(val).strip()[:10].replace("/", "-")
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except Exception:
        return None


def normalize_inventory_expiry(value):
    """空・なしは期限なし。それ以外は YYYY-MM-DD。"""
    if value is None:
        return ""
    if isinstance(value, float) and pd.isna(value):
        return ""
    if isinstance(value, str):
        text = value.strip()
        if not text or text.casefold() in {
            "なし",
            "期限なし",
            "未設定",
            "-",
            "none",
            "nan",
            "null",
        }:
            return ""
    parsed = parse_expiry_date(value)
    return parsed.isoformat() if parsed else ""


def clear_unspecified_qty_placeholder_expiry():
    """数量未定のクイック登録に付いていた仮の賞味期限を消す。"""
    uid = get_current_user_id()
    if uid is None:
        return 0
    cleared = 0
    with get_connection() as conn:
        clause, fparams = _in_clause(_family_user_ids(conn, uid))
        try:
            rows = conn.execute(
                f"SELECT id, quantity, expiry_date, created_at FROM inventory WHERE {clause}",
                fparams,
            ).fetchall()
        except sqlite3.Error:
            return 0
        for rid, qty, exp, created_at in rows:
            if not inventory_quantity_is_unspecified(qty):
                continue
            parsed = parse_expiry_date(exp)
            if parsed is None:
                continue
            created = parse_expiry_date(created_at)
            if created is not None:
                if (parsed - created).days != QUICK_PLACEHOLDER_EXPIRY_DAYS:
                    continue
            where, params = _id_and_family(conn, rid, uid)
            conn.execute(
                f"UPDATE inventory SET expiry_date = '' WHERE {where}",
                params,
            )
            cleared += 1
    return cleared

def get_expiry_alert_items(df=None, within_days=3):
    """賞味期限切れ、および今日〜within_days 日以内の食材を返す"""
    if df is None:
        df = get_inventory()
    expired, soon = [], []
    if df is None or df.empty:
        return expired, soon
    today = date.today()
    for _, row in df.iterrows():
        exp = parse_expiry_date(row.get("expiry_date"))
        if exp is None:
            continue
        days_left = (exp - today).days
        item = {
            "id": int(row["id"]) if pd.notna(row.get("id")) else None,
            "name": row["name"],
            "quantity": row["quantity"],
            "unit": row.get("unit") or "",
            "category": row.get("category") or "",
            "expiry_date": str(exp),
            "days_left": int(days_left),
        }
        if days_left < 0:
            expired.append(item)
        elif days_left <= within_days:
            soon.append(item)
    return expired, soon


def load_user_profile(user_id=None):
    """栄養診断用プロフィール。未設定なら空文字。user_id 省略時はログイン中ユーザー。"""
    uid = user_id if user_id is not None else get_current_user_id()
    empty = {
        "gender": "",
        "age_group": "",
        "activity_level": "",
        "cooking_skill": "普通",
        "daily_calorie_limit": None,
        "calorie_target_is_manual": 0,
        "recipe_feedback": [],
        "owned_seasonings": None,
        "diet_prefs": {},
        "last_servings": 2,
    }
    if uid is None:
        return empty
    _ensure_user_profile_columns()
    query_new = """
            SELECT gender, age_group, activity_level, cooking_skill,
                   daily_calorie_limit, recipe_feedback_json, owned_seasonings_json,
                   diet_prefs_json, calorie_target_is_manual, last_servings
            FROM user_profiles WHERE user_id = ?
            """
    query_mid = """
            SELECT gender, age_group, activity_level, cooking_skill,
                   daily_calorie_limit, recipe_feedback_json, owned_seasonings_json,
                   diet_prefs_json, calorie_target_is_manual
            FROM user_profiles WHERE user_id = ?
            """
    query_old = """
            SELECT gender, age_group, activity_level, cooking_skill,
                   daily_calorie_limit, recipe_feedback_json, owned_seasonings_json
            FROM user_profiles WHERE user_id = ?
            """
    with get_connection() as conn:
        try:
            row = conn.execute(query_new, (uid,)).fetchone()
        except sqlite3.Error:
            try:
                row = conn.execute(query_mid, (uid,)).fetchone()
            except sqlite3.Error:
                row = conn.execute(query_old, (uid,)).fetchone()
    if not row:
        return empty
    feedback = []
    try:
        parsed = json.loads(row[5] or "[]")
        if isinstance(parsed, list):
            feedback = parsed
    except (TypeError, json.JSONDecodeError):
        feedback = []
    owned = None
    try:
        parsed_owned = json.loads(row[6]) if row[6] else None
        if isinstance(parsed_owned, list):
            owned = parsed_owned
    except (TypeError, json.JSONDecodeError):
        owned = None
    diet_prefs = {}
    try:
        parsed_diet = json.loads(row[7]) if len(row) > 7 and row[7] else None
        if isinstance(parsed_diet, dict):
            diet_prefs = parsed_diet
    except (TypeError, json.JSONDecodeError, IndexError):
        diet_prefs = {}
    limit = row[4]
    try:
        limit = int(limit) if limit not in (None, "") else None
    except (TypeError, ValueError):
        limit = None
    return {
        "gender": row[0] or "",
        "age_group": row[1] or "",
        "activity_level": row[2] or "",
        "cooking_skill": row[3] or "普通",
        "daily_calorie_limit": limit,
        "calorie_target_is_manual": int(row[8] or 0) if len(row) > 8 else 0,
        "recipe_feedback": feedback,
        "owned_seasonings": owned,
        "diet_prefs": sanitize_diet_prefs(diet_prefs),
        "last_servings": _clamp_last_servings(row[9] if len(row) > 9 else 2),
    }


def save_user_profile(
    gender,
    age_group,
    activity_level,
    cooking_skill="普通",
    daily_calorie_limit=None,
    recipe_feedback=None,
    owned_seasonings=None,
    diet_prefs=None,
    calorie_target_is_manual=None,
    last_servings=None,
    **_unused,
):
    """ログイン中ユーザーのプロフィールを upsert する。

    cooking_skill / daily_calorie_limit / recipe_feedback / owned_seasonings も保存する。
    未知のキーワードは無視する（呼び出し側の拡張に耐える）。
    """
    uid = get_current_user_id()
    if uid is None:
        return
    _ensure_user_profile_columns()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    feedback_json = json.dumps(recipe_feedback or [], ensure_ascii=False)
    owned_json = (
        json.dumps(list(owned_seasonings), ensure_ascii=False)
        if owned_seasonings is not None
        else None
    )
    if isinstance(diet_prefs, dict):
        diet_prefs = sanitize_diet_prefs(diet_prefs)
    diet_json = (
        json.dumps(diet_prefs, ensure_ascii=False) if isinstance(diet_prefs, dict) else None
    )
    limit_val = None
    if daily_calorie_limit not in (None, "", 0, "0"):
        try:
            limit_val = int(daily_calorie_limit)
        except (TypeError, ValueError):
            limit_val = None
    manual_flag = 1 if calorie_target_is_manual else 0
    servings_val = _clamp_last_servings(last_servings)
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO user_profiles (
                user_id, gender, age_group, activity_level, updated_at,
                cooking_skill, daily_calorie_limit, recipe_feedback_json,
                owned_seasonings_json, diet_prefs_json, calorie_target_is_manual,
                last_servings
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                gender = excluded.gender,
                age_group = excluded.age_group,
                activity_level = excluded.activity_level,
                updated_at = excluded.updated_at,
                cooking_skill = excluded.cooking_skill,
                daily_calorie_limit = excluded.daily_calorie_limit,
                recipe_feedback_json = excluded.recipe_feedback_json,
                owned_seasonings_json = excluded.owned_seasonings_json,
                diet_prefs_json = excluded.diet_prefs_json,
                calorie_target_is_manual = excluded.calorie_target_is_manual,
                last_servings = excluded.last_servings
            """,
            (
                uid,
                str(gender or ""),
                str(age_group or ""),
                str(activity_level or ""),
                now,
                str(cooking_skill or "普通"),
                limit_val,
                feedback_json,
                owned_json,
                diet_json,
                manual_flag,
                servings_val,
            ),
        )


def record_recipe_mbti_stamp(recipe_id, stamp_type, mbti_type="", conn=None):
    """同じ食のMBTIユーザーのスタンプをレシピ推薦用に残す。"""
    recipe = str(recipe_id or "").strip()
    stamp = str(stamp_type or "").strip()
    if not recipe or not stamp:
        return False
    uid = get_current_user_id()
    if uid is None:
        return False
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    sql = """
        INSERT INTO recipe_mbti_stamps (recipe_id, user_id, mbti_type, stamp_type, created_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(recipe_id, user_id, stamp_type) DO UPDATE SET
            mbti_type = excluded.mbti_type,
            created_at = excluded.created_at
    """
    values = (recipe, uid, str(mbti_type or "").strip().upper(), stamp, now)
    if conn is not None:
        try:
            conn.execute(sql, values)
        except sqlite3.Error:
            return False
        return True
    try:
        with get_connection() as owned:
            owned.execute(sql, values)
        return True
    except sqlite3.Error:
        return False


def mbti_stamp_counts_by_recipe(mbti_type=""):
    """指定MBTIのスタンプ件数を recipe_id ごとに返す。"""
    code = str(mbti_type or "").strip().upper()
    if not code:
        return {}
    try:
        with get_connection() as conn:
            rows = conn.execute(
                """
                SELECT recipe_id, COUNT(*)
                FROM recipe_mbti_stamps
                WHERE UPPER(mbti_type) = ?
                GROUP BY recipe_id
                """,
                (code,),
            ).fetchall()
    except sqlite3.Error:
        return {}
    return {str(row[0]): int(row[1] or 0) for row in rows}


def _is_public_stamp_label(stamp_type):
    return str(stamp_type or "").strip() in FEEDBACK_STAMP_LABELS


def recipe_public_stamp_counts(recipe_id=None):
    """公開スタンプの件数。他ユーザーにも見える集計。"""
    rid = str(recipe_id or "").strip()
    try:
        with get_connection() as conn:
            if rid:
                rows = conn.execute(
                    """
                    SELECT stamp_type, COUNT(*)
                    FROM recipe_mbti_stamps
                    WHERE recipe_id = ?
                    GROUP BY stamp_type
                    """,
                    (rid,),
                ).fetchall()
                return {
                    str(row[0]): int(row[1] or 0)
                    for row in rows
                    if _is_public_stamp_label(row[0])
                }
            rows = conn.execute(
                """
                SELECT recipe_id, stamp_type, COUNT(*)
                FROM recipe_mbti_stamps
                GROUP BY recipe_id, stamp_type
                """
            ).fetchall()
    except sqlite3.Error:
        return {}
    out = {}
    for recipe, stamp, count in rows:
        if not _is_public_stamp_label(stamp):
            continue
        bucket = out.setdefault(str(recipe or ""), {})
        bucket[str(stamp)] = int(count or 0)
    return out


def user_recipe_stamps(recipe_id):
    """いまのユーザーがこのレシピに付けた公開スタンプ。"""
    rid = str(recipe_id or "").strip()
    uid = get_current_user_id()
    if not rid or uid is None:
        return []
    try:
        with get_connection() as conn:
            rows = conn.execute(
                """
                SELECT stamp_type FROM recipe_mbti_stamps
                WHERE recipe_id = ? AND user_id = ?
                """,
                (rid, uid),
            ).fetchall()
    except sqlite3.Error:
        return []
    return [str(row[0]) for row in rows if _is_public_stamp_label(row[0])]


def toggle_recipe_public_stamp(recipe_id, stamp_type, mbti_type=""):
    """公開スタンプを付ける／外す。全員の件数にすぐ反映する。"""
    recipe = str(recipe_id or "").strip()
    stamp = str(stamp_type or "").strip()
    if not recipe or not _is_public_stamp_label(stamp):
        return {"ok": False, "on": False}
    uid = get_current_user_id()
    if uid is None:
        return {"ok": False, "on": False}
    try:
        with get_connection() as conn:
            row = conn.execute(
                """
                SELECT id FROM recipe_mbti_stamps
                WHERE recipe_id = ? AND user_id = ? AND stamp_type = ?
                """,
                (recipe, uid, stamp),
            ).fetchone()
            if row:
                conn.execute("DELETE FROM recipe_mbti_stamps WHERE id = ?", (row[0],))
                return {"ok": True, "on": False}
            saved = record_recipe_mbti_stamp(
                recipe, stamp, mbti_type=mbti_type, conn=conn
            )
            return {"ok": bool(saved), "on": bool(saved)}
    except sqlite3.Error:
        return {"ok": False, "on": False}


def difficulty_counts_by_recipe():
    """調理後評価の難易度を、レシピごとに全ユーザー分集計する。"""
    out = {}
    counted_logs = set()
    try:
        with get_connection() as conn:
            _ensure_group_schema(conn)
            eval_rows = conn.execute(
                """
                SELECT cooking_log_id, master_id, difficulty
                FROM cook_evaluations
                WHERE status = 'done' AND difficulty IN ('簡単', '普通', '難しい')
                """
            ).fetchall()
            for log_id, master_id, difficulty in eval_rows:
                label = str(difficulty or "").strip()
                mid = str(master_id or "").strip()
                if label not in DIFFICULTY_CHOICES or not mid:
                    continue
                bucket = out.setdefault(mid, {"簡単": 0, "普通": 0, "難しい": 0})
                bucket[label] = int(bucket.get(label) or 0) + 1
                if log_id is not None:
                    counted_logs.add(int(log_id))
            cols = [row[1] for row in _pragma_table_info(conn, "cooking_logs")]
            if "difficulty" not in cols:
                return out
            rows = conn.execute(
                """
                SELECT id, used_ingredients_json, difficulty
                FROM cooking_logs
                WHERE difficulty IN ('簡単', '普通', '難しい')
                """
            ).fetchall()
    except sqlite3.Error:
        return out
    for log_id, raw, difficulty in rows:
        try:
            if int(log_id) in counted_logs:
                continue
        except (TypeError, ValueError):
            pass
        label = str(difficulty or "").strip()
        if label not in DIFFICULTY_CHOICES:
            continue
        master_id = ""
        try:
            data = json.loads(raw) if raw else {}
        except (TypeError, json.JSONDecodeError, ValueError):
            data = {}
        if isinstance(data, dict):
            master_id = str(data.get("master_id") or "").strip()
        if not master_id:
            continue
        bucket = out.setdefault(master_id, {"簡単": 0, "普通": 0, "難しい": 0})
        bucket[label] = int(bucket.get(label) or 0) + 1
    return out


def update_latest_cook_feedback(
    master_id="",
    recipe_name="",
    difficulty="",
    extra=None,
    cooking_log_id=None,
):
    """直近の調理ログへ、作った人の調理後評価（難易度など）を書き戻す。"""
    uid = get_current_user_id()
    if uid is None:
        return False
    label = str(difficulty or "").strip()
    if label not in DIFFICULTY_CHOICES:
        label = ""
    extra = extra if isinstance(extra, dict) else {}
    mid = str(master_id or "").strip()
    name = str(recipe_name or "").strip()
    try:
        wanted_log = int(cooking_log_id) if cooking_log_id not in (None, "") else None
    except (TypeError, ValueError):
        wanted_log = None
    try:
        with get_connection() as conn:
            cols = [row[1] for row in _pragma_table_info(conn, "cooking_logs")]
            cook_col = "cooked_by_user_id" if "cooked_by_user_id" in cols else "user_id"
            if wanted_log is not None:
                rows = conn.execute(
                    f"""
                    SELECT id, used_ingredients_json, user_id, {cook_col}
                    FROM cooking_logs
                    WHERE id = ?
                    LIMIT 1
                    """,
                    (wanted_log,),
                ).fetchall()
            else:
                rows = conn.execute(
                    f"""
                    SELECT id, used_ingredients_json, user_id, {cook_col}
                    FROM cooking_logs
                    WHERE user_id = ? OR {cook_col} = ?
                    ORDER BY id DESC
                    LIMIT 40
                    """,
                    (uid, uid),
                ).fetchall()
            target_id = None
            payload = {}
            for row in rows:
                log_id, raw = row[0], row[1]
                owner = row[2]
                cooker = row[3] if len(row) > 3 else owner
                is_cook = False
                try:
                    is_cook = int(owner) == int(uid) or (
                        cooker is not None and int(cooker) == int(uid)
                    )
                except (TypeError, ValueError):
                    is_cook = False
                if not is_cook:
                    continue
                parsed = {}
                try:
                    parsed = json.loads(raw) if raw else {}
                except (TypeError, json.JSONDecodeError, ValueError):
                    parsed = {}
                if not isinstance(parsed, dict):
                    parsed = {}
                if wanted_log is not None:
                    target_id = log_id
                    payload = parsed
                    break
                same_id = mid and str(parsed.get("master_id") or "").strip() == mid
                same_name = name and str(parsed.get("recipe_name") or "").strip() == name
                if same_id or (not mid and same_name):
                    target_id = log_id
                    payload = parsed
                    break
            if target_id is None:
                return False
            if label:
                payload["difficulty"] = label
            for key in ("portion", "taste_intensity", "rating", "comment"):
                if extra.get(key) not in (None, ""):
                    payload[key] = extra[key]
            memo_text = str(extra.get("memo") or extra.get("comment") or "").strip()
            if memo_text:
                payload["memo"] = memo_text
                payload["quick_comment"] = memo_text
                payload["comment"] = memo_text
            conn.execute(
                "UPDATE cooking_logs SET used_ingredients_json = ? WHERE id = ?",
                (json.dumps(payload, ensure_ascii=False), target_id),
            )
            if "difficulty" in cols:
                conn.execute(
                    "UPDATE cooking_logs SET difficulty = ? WHERE id = ?",
                    (label, target_id),
                )
            if "memo" in cols and memo_text:
                conn.execute(
                    "UPDATE cooking_logs SET memo = ? WHERE id = ?",
                    (memo_text, target_id),
                )
        return True
    except sqlite3.Error:
        return False


def get_nutrition_calorie_trend(days=7):
    """日付ごとの摂取カロリー推移。折れ線グラフ用。"""
    uid = get_current_user_id()
    span = 30 if int(days or 7) >= 30 else 7
    end = date.today()
    start = end - timedelta(days=span - 1)
    empty = [
        {"date": (start + timedelta(offset)).isoformat(), "calories": 0.0}
        for offset in range(span)
    ]
    if uid is None:
        return empty
    try:
        with get_connection() as conn:
            rows = conn.execute(
                """
                SELECT log_date, COALESCE(SUM(calories), 0)
                FROM daily_nutrition_logs
                WHERE user_id = ? AND log_date >= ? AND log_date <= ?
                GROUP BY log_date
                """,
                (uid, start.isoformat(), end.isoformat()),
            ).fetchall()
    except sqlite3.Error:
        return empty
    by_date = {str(row[0]): float(row[1] or 0) for row in rows}
    return [
        {
            "date": (start + timedelta(offset)).isoformat(),
            "calories": round(float(by_date.get((start + timedelta(offset)).isoformat()) or 0), 1),
        }
        for offset in range(span)
    ]


def get_nutrition_range_totals(days=7):
    """期間合計のカロリーとPFC。総合スコア用。"""
    empty = {
        "calories": 0.0,
        "protein_g": 0.0,
        "fat_g": 0.0,
        "carbohydrate_g": 0.0,
        "days": 7 if int(days or 7) < 30 else 30,
        "days_with_intake": 0,
    }
    uid = get_current_user_id()
    if uid is None:
        return empty
    span = empty["days"]
    start = (date.today() - timedelta(days=span - 1)).isoformat()
    try:
        with get_connection() as conn:
            row = conn.execute(
                """
                SELECT COALESCE(SUM(calories), 0), COALESCE(SUM(protein_g), 0),
                       COALESCE(SUM(fat_g), 0), COALESCE(SUM(carbohydrate_g), 0),
                       COUNT(DISTINCT CASE WHEN calories > 0 THEN log_date END)
                FROM daily_nutrition_logs
                WHERE user_id = ? AND log_date >= ?
                """,
                (uid, start),
            ).fetchone()
    except sqlite3.Error:
        return empty
    return {
        "calories": float(row[0] or 0),
        "protein_g": float(row[1] or 0),
        "fat_g": float(row[2] or 0),
        "carbohydrate_g": float(row[3] or 0),
        "days": span,
        "days_with_intake": int(row[4] or 0),
    }


# init_db() はアプリのアクセスゲート通過後に呼ぶ。インポート時点では実行しない。
