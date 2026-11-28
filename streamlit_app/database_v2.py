# -*- coding: utf-8 -*-
"""Smart Kitchen AI — 独立した v2 データベース設計。

現行の稼働ファイル（inventory.db やその接続コード、画面コード）は
import しない・接続しない・書き換えない。このモジュールだけを実行しても
新規ファイル smart_kitchen_v2.db が作られる。

【要件定義リスト】
1. 既存DBとファイル・テーブル名を完全に分離する（専用ファイル + v2_ プレフィックス）。
2. 個人データは user_id、在庫・買い物・世帯設定は group_id で所有する。ユーザー削除時の個人データは CASCADE。
3. シングルトンプロフィールとユーザー別プロフィールを 1:1 に統合する。
4. 巨大JSON（献立詳細・世帯設定・調理ログ材料）を関連テーブルへ正規化する。
5. 食材はマスタ＋別名で一意化し、在庫・買い物・購入履歴から参照する。
6. 在庫は賞味期限ロット単位で持つ（同一食材の期限違いを許可）。
7. 定番レシピをカタログ化し、材料・手順・栄養ラベルを行データにする。
8. 調理ログと当日栄養ログを分離し、カロリーと PFC・塩分を列で持つ。
9. 献立カレンダーを永続化する（日 × 朝昼晩、食べたフラグ、買い足し目安）。
10. 世帯の絶対NG・カスタム設定・常備調味料を行データ化する。
11. レシピ評価と食のMBTI結果をプロフィールJSONから分離する。
12. API日次利用回数を (user_id, usage_date) 複合主キーで管理する。
13. 月イチ特集はユーザーデータと分離した運営テーブルにする。
14. WAL・外部キー強制・主要検索列へのインデックスを標準にする。
15. 「食べた！」時の1タップ評価（スタンプ・定型コメント）を調理ログと味覚プロファイルへ残す。
16. 同じ食のMBTIのスタンプをレシピ推薦の重みに使う。
17. 食べた！時の難易度と、世帯カスタムに応じたレシピアドバイスを残す。
18. 性別・年齢・活動量から TDEE（1日のカロリー上限）を自動算出する。
19. 全ユーザーは必ずグループに属する（初期は1人グループ）。在庫・買い物・世帯設定は group_id 所有。
20. グループ離脱・ユーザー削除でも、冷蔵庫在庫と家計データはグループに残す。
21. 調理ログは調理者（cooked_by_user_id）と喫食者（v2_meal_eaters）を分離する。
22. 調理バッジ・フードロス・節約は調理者、栄養スコアと栄養バッジは喫食者全員に加算する。
23. 暗証キー（PIN）と簡易トークンでログインする。トークンは v2_auth_tokens に保存する。
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import sys
from datetime import date, datetime, timedelta

SCHEMA_VERSION = 9
TABLE_PREFIX = "v2_"
DEFAULT_DB_FILENAME = "smart_kitchen_v2.db"
ENV_DB_PATH = "SMART_KITCHEN_V2_DB_PATH"
AUTH_TOKEN_TTL_DAYS = 30
PASSWORD_RESET_TTL_MINUTES = 60
MIN_PIN_LENGTH = 4
MAX_PIN_LENGTH = 32
PIN_PBKDF2_ROUNDS = 120_000
MAX_CALENDAR_DAYS = 5
RETURN_RESET_TOKEN_ENV = "SMART_KITCHEN_V2_RETURN_RESET_TOKEN"

MEAL_SLOTS = ("breakfast", "lunch", "dinner")
RECIPE_ROLES = ("main", "side", "staple", "soup", "dessert", "set")
RECIPE_SOURCES = ("master", "ai", "history", "quick_meal", "boost", "featured")

# 1タップ評価。code でもラベルでも受け付ける。
FEEDBACK_STAMPS = (
    ("best", "😋最高"),
    ("quick", "⏱時短"),
    ("repeat", "👍リピ決定"),
    ("healthy", "🥦ヘルシー"),
    ("kids", "👶子供に人気"),
)
FEEDBACK_QUICK_COMMENTS = (
    ("family_hit", "家族に大好評だった"),
    ("too_strong", "少し味が濃かった"),
    ("easy_steps", "工程が簡単で楽だった"),
    ("want_again", "また近いうちに作りたい"),
    ("sub_worked", "食材の代用がうまくいった"),
)
STAMP_WEIGHTS = {
    "best": {"satisfaction": 1.0, "repeat": 0.8},
    "quick": {"satisfaction": 0.4, "quick": 1.0},
    "repeat": {"satisfaction": 0.9, "repeat": 1.0},
    "healthy": {"satisfaction": 0.5, "healthy": 1.0},
    "kids": {"satisfaction": 0.7, "family": 1.0},
}
COMMENT_WEIGHTS = {
    "family_hit": {"satisfaction": 0.8, "family": 1.0, "repeat": 0.6},
    "too_strong": {"satisfaction": -0.2, "intensity": -0.8},
    "easy_steps": {"satisfaction": 0.5, "easy": 1.0, "quick": 0.4},
    "want_again": {"satisfaction": 0.9, "repeat": 1.0},
    "sub_worked": {"satisfaction": 0.5, "adventurous": 0.6},
}
DIFFICULTY_CHOICES = ("簡単", "普通", "難しい")
GROUP_ROLES = ("admin", "member")
FAVORITE_COUNT_VISIBLE_MIN = 5
ACTIVITY_FACTORS = {
    "低い": 1.2,
    "低い（座り仕事中心）": 1.2,
    "sedentary": 1.2,
    "普通": 1.55,
    "普通（立ち仕事・通勤移動あり）": 1.55,
    "moderate": 1.55,
    "高い": 1.725,
    "高い（立ち仕事・運動習慣あり）": 1.725,
    "active": 1.725,
    "非常に高い": 1.9,
    "very_active": 1.9,
}
SHARE_URL_BASE = "https://smartkitchen.app"
RECEIPT_KIND_DAILY = "日用品"
RECEIPT_KIND_TREAT = "嗜好品"
RECEIPT_KIND_INGREDIENT = "食材"
RECEIPT_KIND_LABELS = (RECEIPT_KIND_DAILY, RECEIPT_KIND_TREAT, RECEIPT_KIND_INGREDIENT)

# レシート自動仕分け。長い語を先に見る。
_RECEIPT_DAILY_KEYWORDS = (
    "トイレットペーパー",
    "キッチンペーパー",
    "ウエットティッシュ",
    "ウェットティッシュ",
    "ティッシュ",
    "洗濯洗剤",
    "柔軟剤",
    "漂白剤",
    "住居用洗剤",
    "食器用洗剤",
    "洗剤",
    "シャンプー",
    "コンディショナー",
    "リンス",
    "ボディソープ",
    "歯磨き粉",
    "歯ブラシ",
    "ゴミ袋",
    "ごみ袋",
    "アルミホイル",
    "サランラップ",
    "ラップ",
    "スポンジ",
    "たわし",
    "電池",
    "おむつ",
    "生理用",
    "せっけん",
    "石鹸",
)
_RECEIPT_TREAT_KEYWORDS = (
    "ポテトチップス",
    "ポテチ",
    "チョコレート",
    "アイスクリーム",
    "エナジードリンク",
    "清涼飲料",
    "炭酸飲料",
    "コーヒー飲料",
    "クッキー",
    "キャンデー",
    "キャンディ",
    "せんべい",
    "煎餅",
    "スナック",
    "ラムネ",
    "ガム",
    "グミ",
    "ケーキ",
    "チョコ",
    "アイス",
    "ジュース",
    "コーラ",
    "サイダー",
    "ソーダ",
    "お菓子",
    "おかし",
)
_RECEIPT_COOKING_EXCEPTIONS = (
    "料理酒",
    "みりん",
    "牛乳",
    "ミルク",
    "生クリーム",
    "ワイン",
    "日本酒",
    "調理酒",
)
_ITEM_NAME_ALIASES = {
    "しょうゆ": "醤油",
    "こいくちしょうゆ": "醤油",
    "うすくちしょうゆ": "醤油",
    "醤油": "醤油",
    "たまねぎ": "玉ねぎ",
    "玉葱": "玉ねぎ",
    "玉ねぎ": "玉ねぎ",
    "ポテチ": "ポテトチップス",
    "ポテトチップス": "ポテトチップス",
}
_PACK_GRAMS_BY_NAME = {
    "醤油": 500.0,
    "玉ねぎ": 200.0,
    "ポテトチップス": 90.0,
}
_PACK_GRAMS_BY_UNIT = {
    "g": 1.0,
    "グラム": 1.0,
    "kg": 1000.0,
    "キロ": 1000.0,
    "ml": 1.0,
    "ミリリットル": 1.0,
    "cc": 1.0,
    "l": 1000.0,
    "リットル": 1000.0,
    "本": 500.0,
    "個": 150.0,
    "袋": 100.0,
    "パック": 150.0,
    "缶": 350.0,
}

RECEIPT_CLASSIFY_LLM_PROMPT = """あなたは買い物レシートの1行を、次の3種類のどれかに分類します。
必ず JSON だけを返してください。形式: {{"kind":"日用品"|"嗜好品"|"食材","reason":"短い理由"}}

分類ルール:
- 日用品: 洗剤・ティッシュ・トイレットペーパーなど、料理に使わない消耗品。データベースには記録しない。
- 嗜好品: お菓子・清涼飲料水など。家計（支出）にだけ記録し、冷蔵庫在庫には入れない。
- 食材: 肉・野菜・調味料など。家計と冷蔵庫在庫の両方に記録する。
- 例外: 料理に使う牛乳・ワイン・料理酒・みりんは嗜好品ではなく食材。

品目名: {name}
カテゴリ欄: {category}
"""

HOUSEHOLD_CUSTOM_OPTIONS = (
    ("reduce_salt", "減塩", "reduce_salt"),
    ("high_protein", "高タンパク", "high_protein"),
    ("low_carb", "糖質オフ（ロカボ）", "low_carb"),
    ("kids_mild", "子供向け（マイルド）", "kids_mild"),
)
HOUSEHOLD_CUSTOM_CODES = tuple(row[0] for row in HOUSEHOLD_CUSTOM_OPTIONS)
HOUSEHOLD_ADVICE = {
    "reduce_salt": "減塩アドバイス：醤油を半分に！",
    "減塩": "減塩アドバイス：醤油を半分に！",
    "減塩意識": "減塩アドバイス：醤油を半分に！",
    "減塩意識（塩分控えめ）": "減塩アドバイス：醤油を半分に！",
    "high_protein": "高タンパクアドバイス：卵や鶏むね肉を足してたんぱく質を補強！",
    "高タンパク": "高タンパクアドバイス：卵や鶏むね肉を足してたんぱく質を補強！",
    "筋トレ・高タンパク": "高タンパクアドバイス：卵や鶏むね肉を足してたんぱく質を補強！",
    "筋トレ/高タンパク": "高タンパクアドバイス：卵や鶏むね肉を足してたんぱく質を補強！",
    "low_carb": "糖質オフ（ロカボ）：主食は控えめ、おかず中心で組み立てて！",
    "糖質オフ": "糖質オフ（ロカボ）：主食は控えめ、おかず中心で組み立てて！",
    "糖質オフ（ロカボ）": "糖質オフ（ロカボ）：主食は控えめ、おかず中心で組み立てて！",
    "kids_mild": "子供向け（マイルド）：辛み・刺激を抑えて食べやすく！",
    "子供向け": "子供向け（マイルド）：辛み・刺激を抑えて食べやすく！",
    "子供向け（マイルド）": "子供向け（マイルド）：辛み・刺激を抑えて食べやすく！",
}
QUICK_STAPLE_INGREDIENTS = (
    {"id": "onion", "name": "玉ねぎ", "emoji": "🧅", "unit": "個", "category": "農産物（野菜・果物）"},
    {"id": "potato", "name": "じゃがいも", "emoji": "🥔", "unit": "個", "category": "農産物（野菜・果物）"},
    {"id": "carrot", "name": "にんじん", "emoji": "🥕", "unit": "本", "category": "農産物（野菜・果物）"},
    {"id": "cabbage", "name": "キャベツ", "emoji": "🥬", "unit": "個", "category": "農産物（野菜・果物）"},
    {"id": "garlic", "name": "にんにく", "emoji": "🧄", "unit": "片", "category": "農産物（野菜・果物）"},
    {"id": "negi", "name": "ねぎ", "emoji": "🌿", "unit": "本", "category": "農産物（野菜・果物）"},
    {"id": "moyashi", "name": "もやし", "emoji": "🌱", "unit": "袋", "category": "農産物（野菜・果物）"},
    {"id": "mushroom", "name": "きのこ", "emoji": "🍄", "unit": "袋", "category": "農産物（野菜・果物）"},
    {"id": "egg", "name": "卵", "emoji": "🥚", "unit": "個", "category": "畜産物（肉・卵・乳製品）"},
    {"id": "milk", "name": "牛乳", "emoji": "🥛", "unit": "本", "category": "畜産物（肉・卵・乳製品）"},
    {"id": "minced_meat", "name": "ひき肉（牛・豚・鶏）", "emoji": "🍖", "unit": "g", "category": "畜産物（肉・卵・乳製品）", "split": False},
    {"id": "pork", "name": "豚肉", "emoji": "🐷", "unit": "g", "category": "畜産物（肉・卵・乳製品）"},
    {"id": "chicken", "name": "鶏肉", "emoji": "🐔", "unit": "g", "category": "畜産物（肉・卵・乳製品）"},
    {"id": "beef", "name": "牛肉", "emoji": "🐮", "unit": "g", "category": "畜産物（肉・卵・乳製品）"},
    {"id": "ginger", "name": "しょうが", "emoji": "🫚", "unit": "かけ", "category": "農産物（野菜・果物）"},
    {"id": "tofu", "name": "豆腐", "emoji": "🫘", "unit": "丁", "category": "加工食品・その他"},
    {"id": "rice", "name": "米", "emoji": "🍚", "unit": "合", "category": "加工食品・その他"},
    {"id": "pasta", "name": "パスタ", "emoji": "🍝", "unit": "袋", "category": "加工食品・その他"},
    {"id": "bread", "name": "食パン", "emoji": "🍞", "unit": "斤", "category": "加工食品・その他"},
    {"id": "salmon", "name": "鮭", "emoji": "🐟", "unit": "切れ", "category": "水産物（魚介類）"},
)
RESET_MAIL_LOG = []


def default_db_path():
    """v2 専用SQLiteファイル。現行 inventory.db とは別パス。"""
    override = os.environ.get(ENV_DB_PATH, "").strip()
    if override:
        return os.path.abspath(override)
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), DEFAULT_DB_FILENAME)


def connect_v2(db_path=None):
    """v2 DB へ接続する。現行DBのパスは使わない。"""
    path = os.path.abspath(db_path or default_db_path())
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    conn = sqlite3.connect(path, timeout=20, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=20000")
    return conn


# ---------------------------------------------------------------------------
# DDL（sqlite3 の単一ソース。SQLAlchemy モデルも同じ名前・列に揃える）
# ---------------------------------------------------------------------------
V2_TABLE_DDL = (
    """
    CREATE TABLE IF NOT EXISTS v2_schema_meta (
        schema_key TEXT PRIMARY KEY,
        schema_value TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT NOT NULL COLLATE NOCASE UNIQUE,
        passcode_salt TEXT NOT NULL DEFAULT '',
        passcode_hash TEXT NOT NULL DEFAULT '',
        password_hash TEXT NOT NULL DEFAULT '',
        is_anonymous INTEGER NOT NULL DEFAULT 0 CHECK (is_anonymous IN (0, 1)),
        email TEXT NOT NULL DEFAULT '',
        nickname TEXT NOT NULL DEFAULT '',
        gender TEXT NOT NULL DEFAULT '',
        age INTEGER,
        activity_level TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_groups (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_group_members (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        group_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        role TEXT NOT NULL DEFAULT 'member' CHECK (role IN ('admin', 'member')),
        joined_at TEXT NOT NULL,
        UNIQUE (group_id, user_id),
        FOREIGN KEY (group_id) REFERENCES v2_groups(id) ON DELETE CASCADE,
        FOREIGN KEY (user_id) REFERENCES v2_users(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_user_profiles (
        user_id INTEGER PRIMARY KEY,
        gender TEXT NOT NULL DEFAULT '',
        age INTEGER,
        age_group TEXT NOT NULL DEFAULT '',
        activity_level TEXT NOT NULL DEFAULT '',
        height_cm REAL,
        weight_kg REAL,
        cooking_skill TEXT NOT NULL DEFAULT '普通',
        daily_calorie_limit INTEGER,
        daily_calorie_target INTEGER,
        calorie_target_is_manual INTEGER NOT NULL DEFAULT 0 CHECK (calorie_target_is_manual IN (0, 1)),
        monthly_food_budget INTEGER NOT NULL DEFAULT 20000,
        default_servings INTEGER NOT NULL DEFAULT 2,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES v2_users(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_household_ng (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        group_id INTEGER NOT NULL,
        allergen_code TEXT NOT NULL,
        created_at TEXT NOT NULL,
        UNIQUE (group_id, allergen_code),
        FOREIGN KEY (group_id) REFERENCES v2_groups(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_household_custom (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        group_id INTEGER NOT NULL,
        pref_code TEXT NOT NULL,
        created_at TEXT NOT NULL,
        UNIQUE (group_id, pref_code),
        FOREIGN KEY (group_id) REFERENCES v2_groups(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_household_settings (
        group_id INTEGER PRIMARY KEY,
        reduce_salt INTEGER NOT NULL DEFAULT 0 CHECK (reduce_salt IN (0, 1)),
        high_protein INTEGER NOT NULL DEFAULT 0 CHECK (high_protein IN (0, 1)),
        low_carb INTEGER NOT NULL DEFAULT 0 CHECK (low_carb IN (0, 1)),
        kids_mild INTEGER NOT NULL DEFAULT 0 CHECK (kids_mild IN (0, 1)),
        notes TEXT NOT NULL DEFAULT '',
        updated_at TEXT NOT NULL,
        FOREIGN KEY (group_id) REFERENCES v2_groups(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_ingredients (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        canonical_name TEXT NOT NULL COLLATE NOCASE UNIQUE,
        category TEXT NOT NULL DEFAULT 'その他',
        aisle TEXT NOT NULL DEFAULT 'その他',
        default_unit TEXT NOT NULL DEFAULT '',
        package_qty REAL,
        package_unit TEXT NOT NULL DEFAULT '',
        typical_price INTEGER,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_ingredient_aliases (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ingredient_id INTEGER NOT NULL,
        alias TEXT NOT NULL COLLATE NOCASE UNIQUE,
        FOREIGN KEY (ingredient_id) REFERENCES v2_ingredients(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_owned_seasonings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        ingredient_id INTEGER NOT NULL,
        UNIQUE (user_id, ingredient_id),
        FOREIGN KEY (user_id) REFERENCES v2_users(id) ON DELETE CASCADE,
        FOREIGN KEY (ingredient_id) REFERENCES v2_ingredients(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_inventory (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        group_id INTEGER NOT NULL,
        name TEXT NOT NULL DEFAULT '冷蔵庫',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (group_id) REFERENCES v2_groups(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_inventory_lots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        group_id INTEGER NOT NULL,
        inventory_id INTEGER,
        user_id INTEGER,
        ingredient_id INTEGER,
        display_name TEXT NOT NULL,
        quantity REAL NOT NULL DEFAULT 1,
        unit TEXT NOT NULL DEFAULT '',
        expiry_date TEXT,
        has_stock INTEGER NOT NULL DEFAULT 1 CHECK (has_stock IN (0, 1)),
        purchase_price INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        FOREIGN KEY (group_id) REFERENCES v2_groups(id) ON DELETE CASCADE,
        FOREIGN KEY (inventory_id) REFERENCES v2_inventory(id) ON DELETE SET NULL,
        FOREIGN KEY (user_id) REFERENCES v2_users(id) ON DELETE SET NULL,
        FOREIGN KEY (ingredient_id) REFERENCES v2_ingredients(id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_shopping_lists (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        group_id INTEGER NOT NULL,
        name TEXT NOT NULL DEFAULT '買い物リスト',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (group_id) REFERENCES v2_groups(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_shopping_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        group_id INTEGER NOT NULL,
        shopping_list_id INTEGER,
        user_id INTEGER,
        ingredient_id INTEGER,
        display_name TEXT NOT NULL,
        quantity REAL NOT NULL DEFAULT 1,
        unit TEXT NOT NULL DEFAULT '個',
        package_label TEXT NOT NULL DEFAULT '',
        aisle TEXT NOT NULL DEFAULT 'その他',
        added_reason TEXT NOT NULL DEFAULT '',
        is_bought INTEGER NOT NULL DEFAULT 0 CHECK (is_bought IN (0, 1)),
        purchase_logged INTEGER NOT NULL DEFAULT 0 CHECK (purchase_logged IN (0, 1)),
        created_at TEXT NOT NULL,
        FOREIGN KEY (group_id) REFERENCES v2_groups(id) ON DELETE CASCADE,
        FOREIGN KEY (shopping_list_id) REFERENCES v2_shopping_lists(id) ON DELETE SET NULL,
        FOREIGN KEY (user_id) REFERENCES v2_users(id) ON DELETE SET NULL,
        FOREIGN KEY (ingredient_id) REFERENCES v2_ingredients(id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_purchases (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        group_id INTEGER,
        user_id INTEGER,
        ingredient_id INTEGER,
        display_name TEXT NOT NULL,
        quantity REAL,
        unit TEXT NOT NULL DEFAULT '',
        price INTEGER NOT NULL DEFAULT 0,
        unit_price REAL,
        aisle TEXT NOT NULL DEFAULT 'その他',
        purchased_at TEXT NOT NULL,
        FOREIGN KEY (group_id) REFERENCES v2_groups(id) ON DELETE CASCADE,
        FOREIGN KEY (user_id) REFERENCES v2_users(id) ON DELETE SET NULL,
        FOREIGN KEY (ingredient_id) REFERENCES v2_ingredients(id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_master_recipes (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        genre TEXT NOT NULL DEFAULT '',
        role TEXT NOT NULL DEFAULT 'main',
        cooking_minutes INTEGER,
        calories INTEGER NOT NULL DEFAULT 0,
        servings_base INTEGER NOT NULL DEFAULT 2,
        wash_up_score INTEGER,
        tool_count INTEGER,
        favorite_count INTEGER NOT NULL DEFAULT 0,
        calendar_only INTEGER NOT NULL DEFAULT 0 CHECK (calendar_only IN (0, 1)),
        point TEXT NOT NULL DEFAULT '',
        prep_tips TEXT NOT NULL DEFAULT '',
        image_path TEXT NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_master_recipe_ingredients (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        master_recipe_id TEXT NOT NULL,
        ingredient_id INTEGER,
        display_name TEXT NOT NULL,
        quantity REAL,
        unit TEXT NOT NULL DEFAULT '',
        sort_order INTEGER NOT NULL DEFAULT 0,
        FOREIGN KEY (master_recipe_id) REFERENCES v2_master_recipes(id) ON DELETE CASCADE,
        FOREIGN KEY (ingredient_id) REFERENCES v2_ingredients(id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_master_recipe_steps (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        master_recipe_id TEXT NOT NULL,
        step_no INTEGER NOT NULL,
        instruction TEXT NOT NULL,
        UNIQUE (master_recipe_id, step_no),
        FOREIGN KEY (master_recipe_id) REFERENCES v2_master_recipes(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_master_recipe_nutrients (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        master_recipe_id TEXT NOT NULL,
        nutrient_label TEXT NOT NULL,
        is_included INTEGER NOT NULL DEFAULT 1 CHECK (is_included IN (0, 1)),
        UNIQUE (master_recipe_id, nutrient_label, is_included),
        FOREIGN KEY (master_recipe_id) REFERENCES v2_master_recipes(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_user_master_favorites (
        user_id INTEGER NOT NULL,
        master_recipe_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        PRIMARY KEY (user_id, master_recipe_id),
        FOREIGN KEY (user_id) REFERENCES v2_users(id) ON DELETE CASCADE,
        FOREIGN KEY (master_recipe_id) REFERENCES v2_master_recipes(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_saved_recipes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        category TEXT NOT NULL DEFAULT '',
        time_text TEXT NOT NULL DEFAULT '',
        source TEXT NOT NULL DEFAULT 'ai',
        master_recipe_id TEXT,
        is_favorite INTEGER NOT NULL DEFAULT 0 CHECK (is_favorite IN (0, 1)),
        servings INTEGER NOT NULL DEFAULT 2,
        total_calories INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES v2_users(id) ON DELETE CASCADE,
        FOREIGN KEY (master_recipe_id) REFERENCES v2_master_recipes(id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_saved_recipe_dishes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        saved_recipe_id INTEGER NOT NULL,
        slot_label TEXT NOT NULL DEFAULT '主菜',
        dish_name TEXT NOT NULL DEFAULT '',
        sort_order INTEGER NOT NULL DEFAULT 0,
        FOREIGN KEY (saved_recipe_id) REFERENCES v2_saved_recipes(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_saved_recipe_ingredients (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        saved_recipe_id INTEGER NOT NULL,
        dish_id INTEGER,
        ingredient_id INTEGER,
        display_name TEXT NOT NULL,
        quantity REAL,
        unit TEXT NOT NULL DEFAULT '',
        sort_order INTEGER NOT NULL DEFAULT 0,
        FOREIGN KEY (saved_recipe_id) REFERENCES v2_saved_recipes(id) ON DELETE CASCADE,
        FOREIGN KEY (dish_id) REFERENCES v2_saved_recipe_dishes(id) ON DELETE CASCADE,
        FOREIGN KEY (ingredient_id) REFERENCES v2_ingredients(id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_saved_recipe_steps (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        saved_recipe_id INTEGER NOT NULL,
        dish_id INTEGER,
        step_no INTEGER NOT NULL,
        instruction TEXT NOT NULL,
        FOREIGN KEY (saved_recipe_id) REFERENCES v2_saved_recipes(id) ON DELETE CASCADE,
        FOREIGN KEY (dish_id) REFERENCES v2_saved_recipe_dishes(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_cooking_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        cooked_by_user_id INTEGER,
        group_id INTEGER,
        saved_recipe_id INTEGER,
        master_recipe_id TEXT,
        recipe_name TEXT NOT NULL,
        cooked_at TEXT NOT NULL,
        slot TEXT NOT NULL DEFAULT '',
        source TEXT NOT NULL DEFAULT '',
        calories REAL NOT NULL DEFAULT 0,
        cooking_minutes INTEGER,
        is_quick INTEGER NOT NULL DEFAULT 0 CHECK (is_quick IN (0, 1)),
        is_healthy INTEGER NOT NULL DEFAULT 0 CHECK (is_healthy IN (0, 1)),
        is_adventurous INTEGER NOT NULL DEFAULT 0 CHECK (is_adventurous IN (0, 1)),
        stamp TEXT NOT NULL DEFAULT '',
        stamp_code TEXT NOT NULL DEFAULT '',
        quick_comment TEXT NOT NULL DEFAULT '',
        quick_comment_code TEXT NOT NULL DEFAULT '',
        satisfaction_score REAL NOT NULL DEFAULT 0,
        difficulty TEXT NOT NULL DEFAULT '' CHECK (difficulty IN ('', '簡単', '普通', '難しい')),
        FOREIGN KEY (user_id) REFERENCES v2_users(id) ON DELETE SET NULL,
        FOREIGN KEY (cooked_by_user_id) REFERENCES v2_users(id) ON DELETE SET NULL,
        FOREIGN KEY (group_id) REFERENCES v2_groups(id) ON DELETE CASCADE,
        FOREIGN KEY (saved_recipe_id) REFERENCES v2_saved_recipes(id) ON DELETE SET NULL,
        FOREIGN KEY (master_recipe_id) REFERENCES v2_master_recipes(id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_meal_eaters (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        cooking_log_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        created_at TEXT NOT NULL,
        UNIQUE (cooking_log_id, user_id),
        FOREIGN KEY (cooking_log_id) REFERENCES v2_cooking_logs(id) ON DELETE CASCADE,
        FOREIGN KEY (user_id) REFERENCES v2_users(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_cooking_log_ingredients (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        cooking_log_id INTEGER NOT NULL,
        ingredient_id INTEGER,
        display_name TEXT NOT NULL,
        quantity REAL,
        unit TEXT NOT NULL DEFAULT '',
        FOREIGN KEY (cooking_log_id) REFERENCES v2_cooking_logs(id) ON DELETE CASCADE,
        FOREIGN KEY (ingredient_id) REFERENCES v2_ingredients(id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_nutrition_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        cooking_log_id INTEGER,
        log_date TEXT NOT NULL,
        recipe_name TEXT NOT NULL DEFAULT '',
        slot TEXT NOT NULL DEFAULT '',
        source TEXT NOT NULL DEFAULT '',
        calories REAL NOT NULL DEFAULT 0,
        protein_g REAL NOT NULL DEFAULT 0,
        fat_g REAL NOT NULL DEFAULT 0,
        carbohydrate_g REAL NOT NULL DEFAULT 0,
        fiber_g REAL NOT NULL DEFAULT 0,
        salt_g REAL NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES v2_users(id) ON DELETE CASCADE,
        FOREIGN KEY (cooking_log_id) REFERENCES v2_cooking_logs(id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_recipe_feedback (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        saved_recipe_id INTEGER,
        recipe_name TEXT NOT NULL,
        portion TEXT NOT NULL DEFAULT '',
        taste_intensity TEXT NOT NULL DEFAULT '',
        rating INTEGER NOT NULL DEFAULT 3 CHECK (rating BETWEEN 1 AND 5),
        used_suggestion INTEGER NOT NULL DEFAULT 0 CHECK (used_suggestion IN (0, 1)),
        cooking_log_id INTEGER,
        stamp TEXT NOT NULL DEFAULT '',
        stamp_code TEXT NOT NULL DEFAULT '',
        quick_comment TEXT NOT NULL DEFAULT '',
        quick_comment_code TEXT NOT NULL DEFAULT '',
        satisfaction_score REAL NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES v2_users(id) ON DELETE CASCADE,
        FOREIGN KEY (saved_recipe_id) REFERENCES v2_saved_recipes(id) ON DELETE SET NULL,
        FOREIGN KEY (cooking_log_id) REFERENCES v2_cooking_logs(id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_taste_profiles (
        user_id INTEGER PRIMARY KEY,
        salt_bias REAL NOT NULL DEFAULT 0,
        sweet_bias REAL NOT NULL DEFAULT 0,
        spicy_bias REAL NOT NULL DEFAULT 0,
        umami_bias REAL NOT NULL DEFAULT 0,
        satisfaction_avg REAL NOT NULL DEFAULT 0,
        feedback_count INTEGER NOT NULL DEFAULT 0,
        repeat_weight REAL NOT NULL DEFAULT 0,
        quick_weight REAL NOT NULL DEFAULT 0,
        healthy_weight REAL NOT NULL DEFAULT 0,
        family_weight REAL NOT NULL DEFAULT 0,
        easy_weight REAL NOT NULL DEFAULT 0,
        intensity_bias REAL NOT NULL DEFAULT 0,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES v2_users(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_food_mbti (
        user_id INTEGER PRIMARY KEY,
        type_code TEXT NOT NULL DEFAULT '',
        confidence TEXT NOT NULL DEFAULT '',
        sample_count INTEGER NOT NULL DEFAULT 0,
        axis_scores_json TEXT NOT NULL DEFAULT '{}',
        diagnosed_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES v2_users(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_meal_plans (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        start_date TEXT NOT NULL,
        end_date TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES v2_users(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_meal_plan_days (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        meal_plan_id INTEGER NOT NULL,
        meal_date TEXT NOT NULL,
        day_index INTEGER NOT NULL DEFAULT 0,
        request_text TEXT NOT NULL DEFAULT '',
        UNIQUE (meal_plan_id, meal_date),
        FOREIGN KEY (meal_plan_id) REFERENCES v2_meal_plans(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_meal_plan_slots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        meal_plan_day_id INTEGER NOT NULL,
        slot TEXT NOT NULL CHECK (slot IN ('breakfast', 'lunch', 'dinner')),
        master_recipe_id TEXT,
        display_name TEXT NOT NULL DEFAULT '',
        source TEXT NOT NULL DEFAULT 'master',
        coverage REAL,
        grocery_cost INTEGER NOT NULL DEFAULT 0,
        eaten INTEGER NOT NULL DEFAULT 0 CHECK (eaten IN (0, 1)),
        eaten_at TEXT,
        UNIQUE (meal_plan_day_id, slot),
        FOREIGN KEY (meal_plan_day_id) REFERENCES v2_meal_plan_days(id) ON DELETE CASCADE,
        FOREIGN KEY (master_recipe_id) REFERENCES v2_master_recipes(id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_api_usage (
        user_id INTEGER NOT NULL,
        usage_date TEXT NOT NULL,
        call_count INTEGER NOT NULL DEFAULT 0,
        image_count INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (user_id, usage_date),
        FOREIGN KEY (user_id) REFERENCES v2_users(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_monthly_featured (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        target_month TEXT NOT NULL UNIQUE,
        master_recipe_id TEXT NOT NULL,
        admin_comment TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        FOREIGN KEY (master_recipe_id) REFERENCES v2_master_recipes(id) ON DELETE RESTRICT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_feedback_stamps (
        code TEXT PRIMARY KEY,
        label TEXT NOT NULL UNIQUE,
        sort_order INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_feedback_quick_comments (
        code TEXT PRIMARY KEY,
        label TEXT NOT NULL UNIQUE,
        sort_order INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_recipe_mbti_stamps (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        recipe_id TEXT NOT NULL,
        user_id INTEGER NOT NULL,
        mbti_type TEXT NOT NULL DEFAULT '',
        stamp_type TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        UNIQUE (recipe_id, user_id, stamp_type),
        FOREIGN KEY (user_id) REFERENCES v2_users(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_user_stats (
        user_id INTEGER PRIMARY KEY,
        cook_badge_count INTEGER NOT NULL DEFAULT 0,
        nutrition_badge_count INTEGER NOT NULL DEFAULT 0,
        food_waste_g REAL NOT NULL DEFAULT 0,
        saved_yen INTEGER NOT NULL DEFAULT 0,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES v2_users(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_user_achievements (
        user_id INTEGER PRIMARY KEY,
        used_up_g REAL NOT NULL DEFAULT 0,
        used_up_yen INTEGER NOT NULL DEFAULT 0,
        food_waste_saved_g REAL NOT NULL DEFAULT 0,
        food_waste_saved_yen INTEGER NOT NULL DEFAULT 0,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES v2_users(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_daily_nutrition_logs (
        user_id INTEGER NOT NULL,
        log_date TEXT NOT NULL,
        calories REAL NOT NULL DEFAULT 0,
        protein_g REAL NOT NULL DEFAULT 0,
        fat_g REAL NOT NULL DEFAULT 0,
        carbohydrate_g REAL NOT NULL DEFAULT 0,
        meal_count INTEGER NOT NULL DEFAULT 0,
        updated_at TEXT NOT NULL,
        PRIMARY KEY (user_id, log_date),
        FOREIGN KEY (user_id) REFERENCES v2_users(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_auth_tokens (
        token TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL,
        created_at TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES v2_users(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_password_resets (
        token TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL,
        email TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        used_at TEXT,
        FOREIGN KEY (user_id) REFERENCES v2_users(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS v2_prepared_meals (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        group_id INTEGER NOT NULL,
        user_id INTEGER,
        recipe_name TEXT NOT NULL,
        master_recipe_id TEXT,
        saved_recipe_id INTEGER,
        servings_total REAL NOT NULL DEFAULT 4,
        servings_left REAL NOT NULL DEFAULT 4,
        unit TEXT NOT NULL DEFAULT '食分',
        calories_per_serving REAL NOT NULL DEFAULT 0,
        protein_g REAL NOT NULL DEFAULT 0,
        fat_g REAL NOT NULL DEFAULT 0,
        carbohydrate_g REAL NOT NULL DEFAULT 0,
        source TEXT NOT NULL DEFAULT 'meal_prep',
        notes TEXT NOT NULL DEFAULT '',
        has_stock INTEGER NOT NULL DEFAULT 1 CHECK (has_stock IN (0, 1)),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (group_id) REFERENCES v2_groups(id) ON DELETE CASCADE,
        FOREIGN KEY (user_id) REFERENCES v2_users(id) ON DELETE SET NULL,
        FOREIGN KEY (master_recipe_id) REFERENCES v2_master_recipes(id) ON DELETE SET NULL,
        FOREIGN KEY (saved_recipe_id) REFERENCES v2_saved_recipes(id) ON DELETE SET NULL
    )
    """,
)

V2_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS idx_v2_group_members_user ON v2_group_members(user_id)",
    "CREATE INDEX IF NOT EXISTS idx_v2_group_members_group ON v2_group_members(group_id, role)",
    "CREATE INDEX IF NOT EXISTS idx_v2_inventory_group ON v2_inventory(group_id)",
    "CREATE INDEX IF NOT EXISTS idx_v2_inventory_lots_group_expiry ON v2_inventory_lots(group_id, expiry_date)",
    "CREATE INDEX IF NOT EXISTS idx_v2_inventory_user_expiry ON v2_inventory_lots(user_id, expiry_date)",
    "CREATE INDEX IF NOT EXISTS idx_v2_inventory_ingredient ON v2_inventory_lots(ingredient_id)",
    "CREATE INDEX IF NOT EXISTS idx_v2_shopping_lists_group ON v2_shopping_lists(group_id)",
    "CREATE INDEX IF NOT EXISTS idx_v2_shopping_group_bought ON v2_shopping_items(group_id, is_bought, aisle)",
    "CREATE INDEX IF NOT EXISTS idx_v2_shopping_user_bought ON v2_shopping_items(user_id, is_bought, aisle)",
    "CREATE INDEX IF NOT EXISTS idx_v2_purchases_group_at ON v2_purchases(group_id, purchased_at)",
    "CREATE INDEX IF NOT EXISTS idx_v2_purchases_user_at ON v2_purchases(user_id, purchased_at)",
    "CREATE INDEX IF NOT EXISTS idx_v2_saved_recipes_user ON v2_saved_recipes(user_id, is_favorite, created_at)",
    "CREATE INDEX IF NOT EXISTS idx_v2_cooking_logs_user_at ON v2_cooking_logs(user_id, cooked_at)",
    "CREATE INDEX IF NOT EXISTS idx_v2_cooking_logs_cooked_by ON v2_cooking_logs(cooked_by_user_id, cooked_at)",
    "CREATE INDEX IF NOT EXISTS idx_v2_cooking_logs_group_at ON v2_cooking_logs(group_id, cooked_at)",
    "CREATE INDEX IF NOT EXISTS idx_v2_cooking_logs_stamp ON v2_cooking_logs(user_id, stamp_code)",
    "CREATE INDEX IF NOT EXISTS idx_v2_meal_eaters_user ON v2_meal_eaters(user_id, cooking_log_id)",
    "CREATE INDEX IF NOT EXISTS idx_v2_recipe_feedback_stamp ON v2_recipe_feedback(user_id, stamp_code)",
    "CREATE INDEX IF NOT EXISTS idx_v2_nutrition_user_date ON v2_nutrition_logs(user_id, log_date)",
    "CREATE INDEX IF NOT EXISTS idx_v2_meal_plan_days_date ON v2_meal_plan_days(meal_date)",
    "CREATE INDEX IF NOT EXISTS idx_v2_master_recipe_ings ON v2_master_recipe_ingredients(master_recipe_id)",
    "CREATE INDEX IF NOT EXISTS idx_v2_household_ng_group ON v2_household_ng(group_id)",
    "CREATE INDEX IF NOT EXISTS idx_v2_recipe_mbti_stamps_recipe ON v2_recipe_mbti_stamps(recipe_id, mbti_type)",
    "CREATE INDEX IF NOT EXISTS idx_v2_household_custom_group ON v2_household_custom(group_id, pref_code)",
    "CREATE INDEX IF NOT EXISTS idx_v2_daily_nutrition_date ON v2_daily_nutrition_logs(log_date)",
    "CREATE INDEX IF NOT EXISTS idx_v2_auth_tokens_user ON v2_auth_tokens(user_id, expires_at)",
    "CREATE INDEX IF NOT EXISTS idx_v2_password_resets_user ON v2_password_resets(user_id, expires_at)",
    "CREATE INDEX IF NOT EXISTS idx_v2_password_resets_email ON v2_password_resets(email)",
    "CREATE INDEX IF NOT EXISTS idx_v2_prepared_meals_group ON v2_prepared_meals(group_id, has_stock)",
)


EXPECTED_V2_TABLES = (
    "v2_schema_meta",
    "v2_users",
    "v2_groups",
    "v2_group_members",
    "v2_user_profiles",
    "v2_household_ng",
    "v2_household_custom",
    "v2_household_settings",
    "v2_ingredients",
    "v2_ingredient_aliases",
    "v2_owned_seasonings",
    "v2_inventory",
    "v2_inventory_lots",
    "v2_shopping_lists",
    "v2_shopping_items",
    "v2_purchases",
    "v2_master_recipes",
    "v2_master_recipe_ingredients",
    "v2_master_recipe_steps",
    "v2_master_recipe_nutrients",
    "v2_user_master_favorites",
    "v2_saved_recipes",
    "v2_saved_recipe_dishes",
    "v2_saved_recipe_ingredients",
    "v2_saved_recipe_steps",
    "v2_cooking_logs",
    "v2_meal_eaters",
    "v2_cooking_log_ingredients",
    "v2_nutrition_logs",
    "v2_recipe_feedback",
    "v2_taste_profiles",
    "v2_food_mbti",
    "v2_meal_plans",
    "v2_meal_plan_days",
    "v2_meal_plan_slots",
    "v2_api_usage",
    "v2_monthly_featured",
    "v2_feedback_stamps",
    "v2_feedback_quick_comments",
    "v2_recipe_mbti_stamps",
    "v2_user_stats",
    "v2_user_achievements",
    "v2_daily_nutrition_logs",
    "v2_auth_tokens",
    "v2_password_resets",
    "v2_prepared_meals",
)


def list_v2_tables(conn):
    rows = conn.execute(
        """
        SELECT name FROM sqlite_master
        WHERE type = 'table' AND name LIKE 'v2_%'
        ORDER BY name
        """
    ).fetchall()
    return [row[0] for row in rows]


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _table_columns(conn, table):
    return [row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()]


def _table_exists(conn, table):
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table,),
    ).fetchone()
    return bool(row)


def _ensure_column(conn, table, column, ddl):
    """既存 v2 DB を壊さず、無いカラムだけ追加する。識別子は定数のみ。"""
    if not table.startswith("v2_") or not column.replace("_", "").isalnum():
        raise ValueError("不正な識別子です")
    if column in _table_columns(conn, table):
        return
    conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")


def _drop_column_if_exists(conn, table, column):
    """後回しにした機能の列など、不要になった列だけ落とす。"""
    if not table.startswith("v2_") or not column.replace("_", "").isalnum():
        raise ValueError("不正な識別子です")
    if column not in _table_columns(conn, table):
        return
    conn.execute(f"ALTER TABLE {table} DROP COLUMN {column}")


def seed_feedback_catalogs(conn):
    for index, (code, label) in enumerate(FEEDBACK_STAMPS):
        conn.execute(
            """
            INSERT INTO v2_feedback_stamps (code, label, sort_order)
            VALUES (?, ?, ?)
            ON CONFLICT(code) DO UPDATE SET label = excluded.label, sort_order = excluded.sort_order
            """,
            (code, label, index),
        )
    for index, (code, label) in enumerate(FEEDBACK_QUICK_COMMENTS):
        conn.execute(
            """
            INSERT INTO v2_feedback_quick_comments (code, label, sort_order)
            VALUES (?, ?, ?)
            ON CONFLICT(code) DO UPDATE SET label = excluded.label, sort_order = excluded.sort_order
            """,
            (code, label, index),
        )


def get_user_group_id(conn, user_id):
    row = conn.execute(
        """
        SELECT group_id FROM v2_group_members
        WHERE user_id = ?
        ORDER BY CASE role WHEN 'admin' THEN 0 ELSE 1 END, id
        LIMIT 1
        """,
        (user_id,),
    ).fetchone()
    return int(row[0]) if row else None


def ensure_group_inventory(conn, group_id):
    now = _now()
    row = conn.execute(
        "SELECT id FROM v2_inventory WHERE group_id = ? ORDER BY id LIMIT 1",
        (group_id,),
    ).fetchone()
    if row:
        return int(row[0])
    cur = conn.execute(
        """
        INSERT INTO v2_inventory (group_id, name, created_at, updated_at)
        VALUES (?, '冷蔵庫', ?, ?)
        """,
        (group_id, now, now),
    )
    return int(cur.lastrowid)


def ensure_group_shopping_list(conn, group_id):
    now = _now()
    row = conn.execute(
        "SELECT id FROM v2_shopping_lists WHERE group_id = ? ORDER BY id LIMIT 1",
        (group_id,),
    ).fetchone()
    if row:
        return int(row[0])
    cur = conn.execute(
        """
        INSERT INTO v2_shopping_lists (group_id, name, created_at, updated_at)
        VALUES (?, '買い物リスト', ?, ?)
        """,
        (group_id, now, now),
    )
    return int(cur.lastrowid)


def ensure_group_household_settings(conn, group_id):
    now = _now()
    conn.execute(
        """
        INSERT INTO v2_household_settings (group_id, updated_at)
        VALUES (?, ?)
        ON CONFLICT(group_id) DO NOTHING
        """,
        (group_id, now),
    )
    return group_id


def ensure_personal_group(conn, user_id, username="", with_shared=True):
    """ユーザーが未所属なら 1人グループを作り、在庫・買い物・世帯設定を用意する。"""
    existing = get_user_group_id(conn, user_id)
    if existing:
        if with_shared:
            ensure_group_inventory(conn, existing)
            ensure_group_shopping_list(conn, existing)
            ensure_group_household_settings(conn, existing)
        return existing
    now = _now()
    label = str(username or "").strip() or f"user_{user_id}"
    cur = conn.execute(
        "INSERT INTO v2_groups (name, created_at) VALUES (?, ?)",
        (f"{label}のグループ", now),
    )
    group_id = int(cur.lastrowid)
    conn.execute(
        """
        INSERT INTO v2_group_members (group_id, user_id, role, joined_at)
        VALUES (?, ?, 'admin', ?)
        """,
        (group_id, user_id, now),
    )
    if with_shared:
        ensure_group_inventory(conn, group_id)
        ensure_group_shopping_list(conn, group_id)
        ensure_group_household_settings(conn, group_id)
    return group_id


def _require_existing_user(conn, user_id, label="ユーザー"):
    row = conn.execute("SELECT id FROM v2_users WHERE id = ?", (int(user_id),)).fetchone()
    if not row:
        raise ValueError(f"{label}が見つかりません: {user_id}")
    return int(row[0])


def get_user_group_info(conn, user_id):
    """所属グループ（admin 優先）。未所属なら 1人グループを作る。"""
    row = conn.execute(
        """
        SELECT g.id AS group_id, g.name AS group_name, m.role
        FROM v2_group_members m
        JOIN v2_groups g ON g.id = m.group_id
        WHERE m.user_id = ?
        ORDER BY CASE m.role WHEN 'admin' THEN 0 ELSE 1 END, m.id
        LIMIT 1
        """,
        (user_id,),
    ).fetchone()
    if row:
        return {
            "group_id": int(row["group_id"]),
            "group_name": row["group_name"],
            "role": row["role"],
        }
    username = ""
    name_row = conn.execute("SELECT username FROM v2_users WHERE id = ?", (user_id,)).fetchone()
    if name_row:
        username = name_row["username"] or ""
    ensure_personal_group(conn, user_id, username)
    return get_user_group_info(conn, user_id)


def create_v2_user_account(conn, username, is_anonymous=0):
    """新規なら 1人グループの admin として登録し、既存なら所属グループを返す。"""
    name = str(username or "").strip() or "v2_guest"
    user_id = get_or_create_v2_user(conn, name, is_anonymous=is_anonymous)
    info = get_user_group_info(conn, user_id)
    return {
        "user_id": int(user_id),
        "username": name,
        "group_id": info["group_id"],
        "group_name": info["group_name"],
        "role": info["role"],
    }


def normalize_username(username):
    from nickname_v2 import validate_public_nickname

    name = str(username or "").strip()
    if not name:
        raise ValueError("ユーザー名を入力してください")
    if len(name) > 40:
        raise ValueError("ユーザー名が長すぎます")
    return validate_public_nickname(name)


def normalize_pin(pin):
    text = str(pin or "")
    if len(text) < MIN_PIN_LENGTH or len(text) > MAX_PIN_LENGTH:
        raise ValueError(f"暗証キーは{MIN_PIN_LENGTH}〜{MAX_PIN_LENGTH}文字です")
    return text


def _hash_pin(pin, salt_hex=None):
    try:
        from password_hash import hash_passcode

        return hash_passcode(pin, salt_hex, PIN_PBKDF2_ROUNDS)
    except ImportError:
        salt = bytes.fromhex(str(salt_hex)) if salt_hex else secrets.token_bytes(16)
        digest = hashlib.pbkdf2_hmac(
            "sha256",
            str(pin or "").encode("utf-8"),
            salt,
            PIN_PBKDF2_ROUNDS,
        )
        encoded = f"pbkdf2_sha256${PIN_PBKDF2_ROUNDS}${salt.hex()}${digest.hex()}"
        return salt.hex(), encoded


def _verify_pin(pin, stored_hash, salt_hex=None):
    try:
        from password_hash import verify_passcode

        return verify_passcode(pin, stored_hash, salt_hex)
    except ImportError:
        text = str(stored_hash or "")
        parts = text.split("$")
        if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
            return False, False
        try:
            rounds = int(parts[1])
        except (TypeError, ValueError):
            return False, False
        salt_hex = parts[2]
        digest_hex = parts[3].lower()
        try:
            _salt, encoded = _hash_pin(pin, salt_hex)
        except (ValueError, TypeError):
            return False, False
        check = encoded.rsplit("$", 1)[-1].lower()
        left = digest_hex.encode("utf-8")
        right = check.encode("utf-8")
        if len(left) != len(right):
            hmac.compare_digest(left, left)
            return False, False
        return hmac.compare_digest(left, right), rounds < PIN_PBKDF2_ROUNDS


def set_user_pin(conn, user_id, pin):
    pin_text = normalize_pin(pin)
    salt_hex, encoded = _hash_pin(pin_text)
    now = _now()
    conn.execute(
        """
        UPDATE v2_users
        SET passcode_salt = ?, passcode_hash = ?, password_hash = ?, updated_at = ?
        WHERE id = ?
        """,
        (salt_hex, encoded, encoded, now, int(user_id)),
    )


def normalize_email(email, required=False):
    text = str(email or "").strip().lower()
    if not text:
        if required:
            raise ValueError("メールアドレスを入力してください")
        return ""
    if "@" not in text or "." not in text.split("@")[-1]:
        raise ValueError("メールアドレスの形式が正しくありません")
    return text


def set_user_email(conn, user_id, email):
    text = normalize_email(email, required=False)
    if text:
        taken = conn.execute(
            "SELECT id FROM v2_users WHERE email = ? AND id != ?",
            (text, int(user_id)),
        ).fetchone()
        if taken:
            raise ValueError("このメールアドレスは既に使われています")
    conn.execute(
        "UPDATE v2_users SET email = ?, updated_at = ? WHERE id = ?",
        (text, _now(), int(user_id)),
    )
    return text


def set_user_nickname(conn, user_id, nickname):
    from nickname_v2 import validate_public_nickname

    nick = validate_public_nickname(nickname)
    conn.execute(
        "UPDATE v2_users SET nickname = ?, updated_at = ? WHERE id = ?",
        (nick, _now(), int(user_id)),
    )
    return nick


def register_v2_user(conn, username, pin, email="", nickname=""):
    """ユーザー名と暗証キーで新規登録し、1人グループの admin にする。"""
    from nickname_v2 import validate_public_nickname

    name = normalize_username(username)
    nick = validate_public_nickname(nickname) if str(nickname or "").strip() else name
    pin_text = normalize_pin(pin)
    mail = normalize_email(email, required=False)
    existing = conn.execute(
        "SELECT id FROM v2_users WHERE username = ?",
        (name,),
    ).fetchone()
    if existing:
        raise ValueError("このユーザー名は既に使われています")
    user_id = get_or_create_v2_user(conn, name, is_anonymous=0)
    set_user_pin(conn, user_id, pin_text)
    if mail:
        set_user_email(conn, user_id, mail)
    set_user_nickname(conn, user_id, nick)
    info = get_user_group_info(conn, user_id)
    return {
        "user_id": int(user_id),
        "username": name,
        "nickname": nick,
        "email": mail,
        "group_id": info["group_id"],
        "group_name": info["group_name"],
        "role": info["role"],
    }


def verify_user_pin(conn, username, pin):
    name = str(username or "").strip()
    row = conn.execute(
        """
        SELECT id, passcode_salt, passcode_hash, password_hash
        FROM v2_users
        WHERE username = ?
        """,
        (name,),
    ).fetchone()
    if not row:
        return None
    stored = str(row["password_hash"] or row["passcode_hash"] or "")
    if not stored:
        return None
    ok, _needs_rehash = _verify_pin(pin, stored, row["passcode_salt"])
    if not ok:
        return None
    return int(row["id"])


def issue_auth_token(conn, user_id, ttl_days=AUTH_TOKEN_TTL_DAYS):
    token = "sk2_" + secrets.token_urlsafe(32)
    now = datetime.now()
    expires = now + timedelta(days=int(ttl_days or AUTH_TOKEN_TTL_DAYS))
    created_s = now.strftime("%Y-%m-%d %H:%M:%S")
    expires_s = expires.strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        """
        INSERT INTO v2_auth_tokens (token, user_id, created_at, expires_at)
        VALUES (?, ?, ?, ?)
        """,
        (token, int(user_id), created_s, expires_s),
    )
    return {
        "token": token,
        "token_type": "Bearer",
        "expires_at": expires_s,
        "user_id": int(user_id),
    }


def resolve_auth_token(conn, token):
    raw = str(token or "").strip()
    if raw.lower().startswith("bearer "):
        raw = raw[7:].strip()
    if not raw:
        return None
    row = conn.execute(
        "SELECT user_id, expires_at FROM v2_auth_tokens WHERE token = ?",
        (raw,),
    ).fetchone()
    if not row:
        return None
    expires = str(row["expires_at"] or "")
    if expires and expires < _now():
        conn.execute("DELETE FROM v2_auth_tokens WHERE token = ?", (raw,))
        return None
    user_id = int(row["user_id"])
    exists = conn.execute("SELECT id FROM v2_users WHERE id = ?", (user_id,)).fetchone()
    if not exists:
        return None
    name_row = conn.execute(
        "SELECT username FROM v2_users WHERE id = ?",
        (user_id,),
    ).fetchone()
    ensure_personal_group(conn, user_id, (name_row["username"] if name_row else "") or "")
    ensure_user_stats(conn, user_id)
    return user_id


def resolve_user_id_header(conn, raw_user_id):
    try:
        user_id = int(str(raw_user_id or "").strip())
    except (TypeError, ValueError):
        return None
    if user_id <= 0:
        return None
    row = conn.execute("SELECT id, username FROM v2_users WHERE id = ?", (user_id,)).fetchone()
    if not row:
        return None
    ensure_personal_group(conn, int(row["id"]), row["username"] or "")
    ensure_user_stats(conn, int(row["id"]))
    return int(row["id"])


def login_v2_user(conn, username, pin):
    user_id = verify_user_pin(conn, username, pin)
    if not user_id:
        raise ValueError("ユーザー名または暗証キーが違います")
    token = issue_auth_token(conn, user_id)
    info = get_user_group_info(conn, user_id)
    token.update(
        {
            "username": str(username or "").strip(),
            "group_id": info["group_id"],
            "group_name": info["group_name"],
            "role": info["role"],
        }
    )
    return token


def register_v2_user_with_token(conn, username, pin, email="", nickname=""):
    account = register_v2_user(conn, username, pin, email=email, nickname=nickname)
    token = issue_auth_token(conn, account["user_id"])
    account.update(token)
    return account


def _reset_token_debug_enabled():
    return str(os.environ.get(RETURN_RESET_TOKEN_ENV) or "").strip().lower() in (
        "1",
        "true",
        "yes",
    )


def mock_send_reset_email(email, token):
    """後日の本番メール連携用の枠。実際の送信はせず、ログに残すだけ。"""
    RESET_MAIL_LOG.append(
        {
            "email": email,
            "token": token,
            "sent_at": _now(),
        }
    )


def request_password_reset(conn, email):
    mail = normalize_email(email, required=True)
    row = conn.execute(
        "SELECT id, username, email FROM v2_users WHERE email = ?",
        (mail,),
    ).fetchone()
    payload = {
        "ok": True,
        "message": "登録があれば、再設定用の案内をメールしました。",
        "email": mail,
    }
    if not row:
        return payload
    token = "skrst_" + secrets.token_urlsafe(24)
    now = datetime.now()
    expires = now + timedelta(minutes=PASSWORD_RESET_TTL_MINUTES)
    conn.execute(
        """
        INSERT INTO v2_password_resets (token, user_id, email, created_at, expires_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            token,
            int(row["id"]),
            mail,
            now.strftime("%Y-%m-%d %H:%M:%S"),
            expires.strftime("%Y-%m-%d %H:%M:%S"),
        ),
    )
    mock_send_reset_email(mail, token)
    if _reset_token_debug_enabled():
        payload["reset_token"] = token
        payload["expires_at"] = expires.strftime("%Y-%m-%d %H:%M:%S")
    return payload


def reset_password_with_token(conn, token, pin):
    raw = str(token or "").strip()
    if not raw:
        raise ValueError("再設定トークンがありません")
    pin_text = normalize_pin(pin)
    row = conn.execute(
        """
        SELECT token, user_id, expires_at, used_at
        FROM v2_password_resets
        WHERE token = ?
        """,
        (raw,),
    ).fetchone()
    if not row:
        raise ValueError("再設定リンクが無効です")
    if row["used_at"]:
        raise ValueError("この再設定リンクは使用済みです")
    if str(row["expires_at"] or "") < _now():
        raise ValueError("再設定リンクの有効期限が切れています")
    user_id = int(row["user_id"])
    set_user_pin(conn, user_id, pin_text)
    conn.execute(
        "UPDATE v2_password_resets SET used_at = ? WHERE token = ?",
        (_now(), raw),
    )
    conn.execute("DELETE FROM v2_auth_tokens WHERE user_id = ?", (user_id,))
    issued = issue_auth_token(conn, user_id)
    name_row = conn.execute(
        "SELECT username, email FROM v2_users WHERE id = ?",
        (user_id,),
    ).fetchone()
    issued.update(
        {
            "username": (name_row["username"] if name_row else "") or "",
            "email": (name_row["email"] if name_row else "") or "",
        }
    )
    return issued


def list_household_options():
    return [
        {"code": code, "label": label, "key": key}
        for code, label, key in HOUSEHOLD_CUSTOM_OPTIONS
    ]


def list_quick_staples():
    return [dict(item) for item in QUICK_STAPLE_INGREDIENTS]


def clamp_calendar_days(days=None, start_date="", end_date=""):
    """自動献立は最大5日。開始・終了があれば日数を優先して切り詰める。"""
    n = None
    if days not in (None, ""):
        try:
            n = int(days)
        except (TypeError, ValueError) as exc:
            raise ValueError("献立日数は整数で指定してください") from exc
    start = str(start_date or "").strip()
    end = str(end_date or "").strip()
    if start and end:
        try:
            start_d = date.fromisoformat(start)
            end_d = date.fromisoformat(end)
        except ValueError as exc:
            raise ValueError("日付は YYYY-MM-DD で指定してください") from exc
        if end_d < start_d:
            start_d, end_d = end_d, start_d
        span = (end_d - start_d).days + 1
        if n is None:
            n = span
        n = min(n, span)
    if n is None:
        n = MAX_CALENDAR_DAYS
    if n < 1:
        raise ValueError("献立日数は1日以上です")
    if n > MAX_CALENDAR_DAYS:
        raise ValueError(f"自動献立カレンダーは最大{MAX_CALENDAR_DAYS}日です")
    return n


def ensure_user_stats(conn, user_id):
    conn.execute(
        """
        INSERT INTO v2_user_stats (user_id, updated_at)
        VALUES (?, ?)
        ON CONFLICT(user_id) DO NOTHING
        """,
        (user_id, _now()),
    )


def get_user_stats(conn, user_id):
    ensure_user_stats(conn, user_id)
    row = conn.execute(
        "SELECT * FROM v2_user_stats WHERE user_id = ?",
        (user_id,),
    ).fetchone()
    data = dict(row) if row else {}
    return {
        "user_id": int(user_id),
        "cook_badge_count": int(data.get("cook_badge_count") or 0),
        "nutrition_badge_count": int(data.get("nutrition_badge_count") or 0),
        "food_waste_g": float(data.get("food_waste_g") or 0),
        "saved_yen": int(data.get("saved_yen") or 0),
        "updated_at": data.get("updated_at") or "",
    }


def bump_cook_achievements(conn, user_id, food_waste_g=0, saved_yen=0):
    """調理バッジ・フードロス・節約金額は調理者だけに加算する。"""
    ensure_user_stats(conn, user_id)
    now = _now()
    conn.execute(
        """
        UPDATE v2_user_stats SET
            cook_badge_count = cook_badge_count + 1,
            food_waste_g = food_waste_g + ?,
            saved_yen = saved_yen + ?,
            updated_at = ?
        WHERE user_id = ?
        """,
        (float(food_waste_g or 0), int(saved_yen or 0), now, user_id),
    )
    return get_user_stats(conn, user_id)


def bump_nutrition_badge(conn, user_id):
    ensure_user_stats(conn, user_id)
    now = _now()
    conn.execute(
        """
        UPDATE v2_user_stats SET
            nutrition_badge_count = nutrition_badge_count + 1,
            updated_at = ?
        WHERE user_id = ?
        """,
        (now, user_id),
    )
    return get_user_stats(conn, user_id)


def ensure_user_achievements(conn, user_id):
    conn.execute(
        """
        INSERT INTO v2_user_achievements (user_id, updated_at)
        VALUES (?, ?)
        ON CONFLICT(user_id) DO NOTHING
        """,
        (user_id, _now()),
    )


def get_user_achievements(conn, user_id):
    ensure_user_achievements(conn, user_id)
    row = conn.execute(
        "SELECT * FROM v2_user_achievements WHERE user_id = ?",
        (user_id,),
    ).fetchone()
    data = dict(row) if row else {}
    return {
        "user_id": int(user_id),
        "used_up_g": float(data.get("used_up_g") or 0),
        "used_up_yen": int(data.get("used_up_yen") or 0),
        "food_waste_saved_g": float(data.get("food_waste_saved_g") or 0),
        "food_waste_saved_yen": int(data.get("food_waste_saved_yen") or 0),
        "updated_at": data.get("updated_at") or "",
    }


def bump_used_up_achievements(conn, user_id, used_up_g=0, used_up_yen=0):
    """使い切った在庫をフードロス削減実績へ加算する。調理バッジは動かさない。"""
    grams = float(used_up_g or 0)
    yen = int(used_up_yen or 0)
    if grams == 0 and yen == 0:
        return get_user_achievements(conn, user_id)
    ensure_user_achievements(conn, user_id)
    ensure_user_stats(conn, user_id)
    now = _now()
    conn.execute(
        """
        UPDATE v2_user_achievements SET
            used_up_g = used_up_g + ?,
            used_up_yen = used_up_yen + ?,
            food_waste_saved_g = food_waste_saved_g + ?,
            food_waste_saved_yen = food_waste_saved_yen + ?,
            updated_at = ?
        WHERE user_id = ?
        """,
        (grams, yen, grams, yen, now, user_id),
    )
    conn.execute(
        """
        UPDATE v2_user_stats SET
            food_waste_g = food_waste_g + ?,
            saved_yen = saved_yen + ?,
            updated_at = ?
        WHERE user_id = ?
        """,
        (grams, yen, now, user_id),
    )
    return get_user_achievements(conn, user_id)


def normalize_item_name(name):
    text = str(name or "").strip().replace(" ", "").replace("　", "")
    if not text:
        return ""
    aliased = _ITEM_NAME_ALIASES.get(text) or _ITEM_NAME_ALIASES.get(text.lower())
    return aliased or text


def receipt_classification_prompt(name="", category=""):
    """OCR/LLM に渡す仕分け指示。キーワード分類の補助枠。"""
    return RECEIPT_CLASSIFY_LLM_PROMPT.format(
        name=str(name or "").strip() or "(空)",
        category=str(category or "").strip() or "(なし)",
    )


def classify_receipt_item(name, category="", kind=""):
    """レシート1行を 日用品 / 嗜好品 / 食材 に分ける。"""
    forced = str(kind or "").strip()
    if forced in RECEIPT_KIND_LABELS:
        return forced
    cat = str(category or "").strip()
    if cat in RECEIPT_KIND_LABELS:
        return cat
    text = normalize_item_name(name)
    compact = text.replace("（", "").replace(")", "").replace("(", "").replace("）", "")
    if any(word in compact for word in _RECEIPT_COOKING_EXCEPTIONS):
        return RECEIPT_KIND_INGREDIENT
    if any(word in compact for word in _RECEIPT_DAILY_KEYWORDS):
        return RECEIPT_KIND_DAILY
    if any(word in compact for word in _RECEIPT_TREAT_KEYWORDS):
        return RECEIPT_KIND_TREAT
    return RECEIPT_KIND_INGREDIENT


def quantity_to_grams(quantity, unit="", name=""):
    try:
        qty = float(quantity or 0)
    except (TypeError, ValueError):
        qty = 0.0
    unit_key = str(unit or "").strip().lower()
    if unit_key in ("g", "グラム", "㌘"):
        return qty
    if unit_key in ("kg", "キロ", "キログラム"):
        return qty * 1000.0
    if unit_key in ("ml", "ミリリットル", "cc"):
        return qty
    if unit_key in ("l", "リットル"):
        return qty * 1000.0
    named = normalize_item_name(name)
    if named in _PACK_GRAMS_BY_NAME:
        return qty * _PACK_GRAMS_BY_NAME[named]
    if unit_key in _PACK_GRAMS_BY_UNIT:
        return qty * _PACK_GRAMS_BY_UNIT[unit_key]
    return qty * 100.0


def ensure_ingredient(conn, name, category="その他", aisle="その他", default_unit=""):
    label = normalize_item_name(name)
    if not label:
        return None
    now = _now()
    row = conn.execute(
        "SELECT id FROM v2_ingredients WHERE canonical_name = ? COLLATE NOCASE",
        (label,),
    ).fetchone()
    if row:
        ingredient_id = int(row["id"])
    else:
        cur = conn.execute(
            """
            INSERT INTO v2_ingredients
                (canonical_name, category, aisle, default_unit, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (label, category or "その他", aisle or "その他", default_unit or "", now),
        )
        ingredient_id = int(cur.lastrowid)
    raw = str(name or "").strip()
    if raw and raw != label:
        conn.execute(
            """
            INSERT INTO v2_ingredient_aliases (ingredient_id, alias)
            VALUES (?, ?)
            ON CONFLICT(alias) DO NOTHING
            """,
            (ingredient_id, raw),
        )
    return ingredient_id


def _lot_name_matches(lot_name, target_name, ingredient_id=None, lot_ingredient_id=None):
    left = normalize_item_name(lot_name)
    right = normalize_item_name(target_name)
    if left and right and left == right:
        return True
    if ingredient_id and lot_ingredient_id and int(ingredient_id) == int(lot_ingredient_id):
        return True
    return False


def find_unconsumed_lots(conn, group_id, name, ingredient_id=None):
    rows = conn.execute(
        """
        SELECT * FROM v2_inventory_lots
        WHERE group_id = ? AND has_stock = 1
        ORDER BY created_at, id
        """,
        (int(group_id),),
    ).fetchall()
    matched = []
    for row in rows:
        if _lot_name_matches(
            row["display_name"],
            name,
            ingredient_id=ingredient_id,
            lot_ingredient_id=row["ingredient_id"],
        ):
            matched.append(dict(row))
    return matched


def consume_inventory_lots(conn, lots, user_id):
    """古い未消費ロットを使い切り扱いにし、実績へ加算する。"""
    now = _now()
    used_up_g = 0.0
    used_up_yen = 0
    consumed = []
    lot_cols = set(_table_columns(conn, "v2_inventory_lots"))
    for lot in lots or []:
        lot_id = int(lot.get("id") or 0)
        if lot_id <= 0:
            continue
        grams = quantity_to_grams(lot.get("quantity") or 0, lot.get("unit") or "", lot.get("display_name") or "")
        yen = int(lot.get("purchase_price") or 0)
        if "consumed_at" in lot_cols:
            conn.execute(
                """
                UPDATE v2_inventory_lots
                SET has_stock = 0, consumed_at = ?
                WHERE id = ? AND has_stock = 1
                """,
                (now, lot_id),
            )
        else:
            conn.execute(
                """
                UPDATE v2_inventory_lots
                SET has_stock = 0
                WHERE id = ? AND has_stock = 1
                """,
                (lot_id,),
            )
        used_up_g += grams
        used_up_yen += yen
        consumed.append(
            {
                "id": lot_id,
                "display_name": lot.get("display_name"),
                "quantity": lot.get("quantity"),
                "unit": lot.get("unit"),
                "grams": grams,
                "purchase_price": yen,
            }
        )
    achievements = bump_used_up_achievements(conn, user_id, used_up_g, used_up_yen)
    return {
        "consumed": consumed,
        "used_up_g": used_up_g,
        "used_up_yen": used_up_yen,
        "achievements": achievements,
    }


def add_purchase_record(conn, user_id, group_id, name, quantity, unit, price, ingredient_id=None, aisle="その他"):
    now = _now()
    try:
        qty = float(quantity) if quantity not in (None, "") else None
    except (TypeError, ValueError):
        qty = None
    yen = int(price or 0)
    unit_price = None
    if qty not in (None, 0):
        unit_price = round(yen / qty, 4)
    cur = conn.execute(
        """
        INSERT INTO v2_purchases
            (group_id, user_id, ingredient_id, display_name, quantity, unit, price, unit_price, aisle, purchased_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            group_id,
            user_id,
            ingredient_id,
            normalize_item_name(name) or str(name or "").strip(),
            qty,
            str(unit or ""),
            yen,
            unit_price,
            aisle or "その他",
            now,
        ),
    )
    return int(cur.lastrowid)


def add_inventory_lot(conn, user_id, name, quantity=1, unit="", price=0, ingredient_id=None):
    """未消費の同名在庫があれば使い切り実績にしてから新しい数量で上書きする。"""
    group_id = get_user_group_id(conn, user_id) or ensure_personal_group(conn, user_id)
    inventory_id = ensure_group_inventory(conn, group_id)
    label = normalize_item_name(name) or str(name or "").strip()
    if ingredient_id is None:
        ingredient_id = ensure_ingredient(conn, label, category="食材")
    old_lots = find_unconsumed_lots(conn, group_id, label, ingredient_id=ingredient_id)
    consumed_info = consume_inventory_lots(conn, old_lots, user_id) if old_lots else {
        "consumed": [],
        "used_up_g": 0.0,
        "used_up_yen": 0,
        "achievements": get_user_achievements(conn, user_id),
    }
    now = _now()
    try:
        qty = float(quantity if quantity not in (None, "") else 1)
    except (TypeError, ValueError):
        qty = 1.0
    cur = conn.execute(
        """
        INSERT INTO v2_inventory_lots
            (group_id, inventory_id, user_id, ingredient_id, display_name, quantity, unit,
             expiry_date, has_stock, purchase_price, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, NULL, 1, ?, ?)
        """,
        (
            group_id,
            inventory_id,
            user_id,
            ingredient_id,
            label,
            qty,
            str(unit or ""),
            int(price or 0),
            now,
        ),
    )
    action = "replaced" if consumed_info["consumed"] else "added"
    return {
        "action": action,
        "inventory_lot_id": int(cur.lastrowid),
        "group_id": group_id,
        "display_name": label,
        "quantity": qty,
        "unit": str(unit or ""),
        "ingredient_id": ingredient_id,
        "consumed": consumed_info["consumed"],
        "used_up_g": consumed_info["used_up_g"],
        "used_up_yen": consumed_info["used_up_yen"],
        "achievements": consumed_info["achievements"],
    }


def list_group_inventory_lots(conn, user_id, include_consumed=False):
    group_id = get_user_group_id(conn, user_id) or ensure_personal_group(conn, user_id)
    sql = "SELECT * FROM v2_inventory_lots WHERE group_id = ?"
    params = [group_id]
    if not include_consumed:
        sql += " AND has_stock = 1"
    sql += " ORDER BY id"
    return [dict(row) for row in conn.execute(sql, params).fetchall()]


_SEASONING_COST_NAMES = {
    "塩",
    "砂糖",
    "しょうゆ",
    "醤油",
    "みりん",
    "料理酒",
    "酒",
    "酢",
    "油",
    "サラダ油",
    "こしょう",
    "胡椒",
    "水",
}
_GROCERY_UNIT_PRICES = {
    "玉ねぎ": (80, "個"),
    "たまねぎ": (80, "個"),
    "じゃがいも": (50, "個"),
    "にんじん": (40, "個"),
    "豚肉": (1.2, "g"),
    "牛肉": (2.0, "g"),
    "鶏肉": (1.1, "g"),
    "鶏もも": (1.3, "g"),
    "鶏むね": (1.1, "g"),
    "ひき肉": (1.5, "g"),
    "ひき肉（牛・豚・鶏）": (1.5, "g"),
    "豆腐": (80, "丁"),
    "卵": (25, "個"),
    "米": (0.4, "g"),
    "ご飯": (0.4, "g"),
    "しょうが": (30, "かけ"),
}
_GROCERY_UNIT_FALLBACK = {"個": 80, "本": 100, "枚": 60, "g": 1.0, "ml": 0.4, "丁": 80, "袋": 120, "パック": 150}


def _parse_need_qty(value):
    if value in (None, "", "少々", "適量"):
        return 0.0
    if isinstance(value, (int, float)):
        return max(0.0, float(value))
    text = str(value)
    match = re.search(r"(\d+(?:\.\d+)?)", text)
    if not match:
        return 0.0
    return float(match.group(1))


def estimate_v2_ingredient_price(name, quantity=1, unit="個"):
    label = normalize_item_name(name) or str(name or "").strip()
    if not label or label in _SEASONING_COST_NAMES:
        return 0
    qty = _parse_need_qty(quantity)
    unit_key = str(unit or "個").strip() or "個"
    spec = _GROCERY_UNIT_PRICES.get(label)
    if spec:
        unit_price, base_unit = spec
        amount = qty if qty > 0 else 1.0
        if base_unit in ("g", "ml") and unit_key in ("個", "本", "枚", "丁"):
            amount = max(1.0, amount) * 100.0
        return max(10, int(round(float(unit_price) * amount)))
    per = _GROCERY_UNIT_FALLBACK.get(unit_key, 100)
    amount = qty if qty > 0 else 1.0
    return max(10, int(round(per * amount)))


def _iter_meal_ingredients(meal):
    if not isinstance(meal, dict) or meal.get("skipped"):
        return
    for key in ("ingredients", "used_ingredients", "missing"):
        for raw in meal.get(key) or []:
            if isinstance(raw, dict):
                name = str(raw.get("name") or raw.get("display_name") or "").strip()
                if name:
                    yield {
                        "name": name,
                        "quantity": raw.get("quantity"),
                        "unit": raw.get("unit") or "個",
                    }
            else:
                name = str(raw or "").strip()
                if name:
                    yield {"name": name, "quantity": 1, "unit": "個"}
        if meal.get(key):
            return


def attach_calendar_grocery_costs(conn, user_id, plan):
    """献立全体で不足食材を集約してから1回だけ金額化する。同一メニューの二重計上を防ぐ。"""
    data = dict(plan or {})
    days = list(data.get("days_plan") or data.get("days") or [])
    lots = list_group_inventory_lots(conn, user_id)
    stock = {}
    for lot in lots:
        name = normalize_item_name(lot.get("display_name") or "")
        if not name:
            continue
        qty = _parse_need_qty(lot.get("quantity"))
        stock[name] = stock.get(name, 0.0) + (qty if qty > 0 else 1.0)
    needed = {}
    seen_recipes = set()
    for day in days:
        if not isinstance(day, dict):
            continue
        for slot in MEAL_SLOTS:
            meal = day.get(slot) if isinstance(day.get(slot), dict) else None
            if not meal or meal.get("skipped"):
                if isinstance(meal, dict):
                    meal["estimated_cost"] = 0
                continue
            recipe_key = str(meal.get("recipe_name") or meal.get("display_name") or "").strip()
            master_id = str(meal.get("master_recipe_id") or meal.get("id") or "").strip()
            dedupe_key = master_id or recipe_key
            if dedupe_key and dedupe_key in seen_recipes:
                meal["estimated_cost"] = 0
                meal["grocery_deduped"] = True
                continue
            if dedupe_key:
                seen_recipes.add(dedupe_key)
            ingredients = list(_iter_meal_ingredients(meal))
            if not ingredients and master_id:
                ingredients = [
                    {
                        "name": row["display_name"],
                        "quantity": row["quantity"],
                        "unit": row["unit"],
                    }
                    for row in conn.execute(
                        """
                        SELECT display_name, quantity, unit
                        FROM v2_master_recipe_ingredients
                        WHERE master_recipe_id = ?
                        ORDER BY sort_order, id
                        """,
                        (master_id,),
                    ).fetchall()
                ]
            for item in ingredients:
                name = normalize_item_name(item.get("name") or "")
                if not name or name in _SEASONING_COST_NAMES:
                    continue
                qty = _parse_need_qty(item.get("quantity"))
                if qty <= 0:
                    qty = 1.0
                unit = str(item.get("unit") or "個").strip() or "個"
                current = needed.get(name)
                if current is None:
                    needed[name] = {"name": name, "quantity": qty, "unit": unit}
                else:
                    if current["unit"] == unit:
                        current["quantity"] += qty
                    else:
                        current["quantity"] = max(current["quantity"], qty)
            meal["estimated_cost"] = 0
    extras = []
    extra_total = 0
    for name, item in needed.items():
        have = float(stock.get(name) or 0)
        shortage = max(0.0, float(item["quantity"]) - have)
        if shortage <= 0:
            continue
        price = estimate_v2_ingredient_price(name, shortage, item["unit"])
        extras.append(
            {
                "name": name,
                "quantity": shortage,
                "unit": item["unit"],
                "estimated_price": price,
            }
        )
        extra_total += price
    data["extra_ingredients"] = extras
    data["extra_total"] = int(extra_total)
    data["estimated_cost"] = int(extra_total)
    data["days_plan"] = days
    return data


def consume_named_ingredients(conn, user_id, ingredients):
    """レシピの使用量だけ生鮮在庫を減らす。足りなければそのロットを使い切りにする。"""
    group_id = get_user_group_id(conn, user_id) or ensure_personal_group(conn, user_id)
    consumed = []
    for raw in ingredients or []:
        if isinstance(raw, dict):
            name = str(raw.get("name") or raw.get("display_name") or "").strip()
            need = _parse_need_qty(raw.get("quantity"))
            unit = str(raw.get("unit") or "").strip()
        else:
            name = str(raw or "").strip()
            need = 1.0
            unit = ""
        if not name:
            continue
        if need <= 0:
            need = 1.0
        ingredient_id = ensure_ingredient(conn, name)
        lots = find_unconsumed_lots(conn, group_id, name, ingredient_id=ingredient_id)
        for lot in lots:
            if need <= 0:
                break
            try:
                have = float(lot.get("quantity") or 0)
            except (TypeError, ValueError):
                have = 0.0
            if have <= 0:
                consume_inventory_lots(conn, [lot], user_id)
                consumed.append({"name": name, "lot_id": lot.get("id"), "quantity": 0, "unit": lot.get("unit")})
                continue
            take = min(have, need)
            remain = have - take
            if remain <= 1e-9:
                consume_inventory_lots(conn, [lot], user_id)
            else:
                conn.execute(
                    "UPDATE v2_inventory_lots SET quantity = ? WHERE id = ?",
                    (remain, int(lot["id"])),
                )
            consumed.append(
                {
                    "name": name,
                    "lot_id": lot.get("id"),
                    "quantity": take,
                    "unit": lot.get("unit") or unit,
                }
            )
            need -= take
    return consumed


def _recipe_ingredients_for_prep(conn, master_recipe_id="", ingredients=None):
    rows = []
    for raw in ingredients or []:
        if isinstance(raw, dict):
            name = str(raw.get("name") or raw.get("display_name") or "").strip()
            if name:
                rows.append(
                    {
                        "name": name,
                        "quantity": raw.get("quantity"),
                        "unit": raw.get("unit") or "",
                    }
                )
        else:
            name = str(raw or "").strip()
            if name:
                rows.append({"name": name, "quantity": 1, "unit": ""})
    if rows:
        return rows
    mid = str(master_recipe_id or "").strip()
    if not mid:
        return []
    return [
        {
            "name": item["display_name"],
            "quantity": item["quantity"],
            "unit": item["unit"],
        }
        for item in conn.execute(
            """
            SELECT display_name, quantity, unit
            FROM v2_master_recipe_ingredients
            WHERE master_recipe_id = ?
            ORDER BY sort_order, id
            """,
            (mid,),
        ).fetchall()
    ]


def save_prepared_meal(
    conn,
    user_id,
    *,
    recipe_name,
    master_recipe_id="",
    saved_recipe_id=None,
    servings=4,
    calories=0,
    protein_g=None,
    fat_g=None,
    carbohydrate_g=None,
    ingredients=None,
    notes="",
):
    """作り置き: 生鮮在庫を消費し、料理在庫（食数）を追加する。"""
    name = str(recipe_name or "").strip()
    if not name:
        raise ValueError("料理名を入力してください")
    try:
        total = float(servings if servings not in (None, "") else 4)
    except (TypeError, ValueError):
        total = 4.0
    if total <= 0:
        raise ValueError("食数は1以上にしてください")
    group_id = get_user_group_id(conn, user_id) or ensure_personal_group(conn, user_id)
    used = _recipe_ingredients_for_prep(conn, master_recipe_id, ingredients)
    consumed = consume_named_ingredients(conn, user_id, used)
    kcal = float(calories or 0)
    master_id = str(master_recipe_id or "").strip() or None
    if master_id and kcal <= 0:
        row = conn.execute(
            "SELECT calories, servings_base FROM v2_master_recipes WHERE id = ?",
            (master_id,),
        ).fetchone()
        if row:
            base = float(row["servings_base"] or 1) or 1.0
            kcal = float(row["calories"] or 0)
            kcal = kcal * (total / base)
    per = kcal / total if total else 0.0
    pfc = estimate_pfc(per, protein_g, fat_g, carbohydrate_g)
    now = _now()
    cur = conn.execute(
        """
        INSERT INTO v2_prepared_meals (
            group_id, user_id, recipe_name, master_recipe_id, saved_recipe_id,
            servings_total, servings_left, unit,
            calories_per_serving, protein_g, fat_g, carbohydrate_g,
            source, notes, has_stock, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, '食分', ?, ?, ?, ?, 'meal_prep', ?, 1, ?, ?)
        """,
        (
            group_id,
            user_id,
            name,
            master_id,
            saved_recipe_id,
            total,
            total,
            per,
            pfc["protein_g"],
            pfc["fat_g"],
            pfc["carbohydrate_g"],
            str(notes or ""),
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
        "unit": "食分",
        "calories_per_serving": per,
        "consumed_ingredients": consumed,
        "has_stock": True,
    }


def list_prepared_meals(conn, user_id, include_empty=False):
    group_id = get_user_group_id(conn, user_id) or ensure_personal_group(conn, user_id)
    sql = "SELECT * FROM v2_prepared_meals WHERE group_id = ?"
    params = [group_id]
    if not include_empty:
        sql += " AND has_stock = 1 AND servings_left > 0"
    sql += " ORDER BY id DESC"
    items = []
    for row in conn.execute(sql, params).fetchall():
        item = dict(row)
        item["has_stock"] = bool(item.get("has_stock"))
        items.append(item)
    return items


def eat_prepared_meal(conn, user_id, meal_id, servings=1, eater_user_ids=None):
    """料理在庫から1食分食べ、栄養履歴へ反映する。"""
    group_id = get_user_group_id(conn, user_id) or ensure_personal_group(conn, user_id)
    row = conn.execute(
        "SELECT * FROM v2_prepared_meals WHERE id = ? AND group_id = ?",
        (int(meal_id), group_id),
    ).fetchone()
    if not row:
        raise ValueError("料理在庫が見つかりません")
    meal = dict(row)
    left = float(meal.get("servings_left") or 0)
    if left <= 0 or not int(meal.get("has_stock") or 0):
        raise ValueError("この料理在庫は残っていません")
    try:
        eat_n = float(servings if servings not in (None, "") else 1)
    except (TypeError, ValueError):
        eat_n = 1.0
    if eat_n <= 0:
        eat_n = 1.0
    eat_n = min(eat_n, left)
    remain = max(0.0, left - eat_n)
    has_stock = 1 if remain > 0 else 0
    now = _now()
    conn.execute(
        """
        UPDATE v2_prepared_meals
        SET servings_left = ?, has_stock = ?, updated_at = ?
        WHERE id = ?
        """,
        (remain, has_stock, now, int(meal_id)),
    )
    per = float(meal.get("calories_per_serving") or 0)
    eaten = record_meal_eaten(
        conn,
        user_id=user_id,
        recipe_name=meal.get("recipe_name") or "作り置き",
        master_recipe_id=meal.get("master_recipe_id") or None,
        saved_recipe_id=meal.get("saved_recipe_id"),
        slot="leftover",
        source="prepared_meal",
        calories=per * eat_n,
        protein_g=(float(meal.get("protein_g") or 0) * eat_n),
        fat_g=(float(meal.get("fat_g") or 0) * eat_n),
        carbohydrate_g=(float(meal.get("carbohydrate_g") or 0) * eat_n),
        eater_user_ids=eater_user_ids,
    )
    return {
        "id": int(meal_id),
        "recipe_name": meal.get("recipe_name"),
        "eaten_servings": eat_n,
        "servings_left": remain,
        "has_stock": bool(has_stock),
        "nutrition": eaten,
    }


def list_group_purchases(conn, user_id, limit=100):
    group_id = get_user_group_id(conn, user_id) or ensure_personal_group(conn, user_id)
    rows = conn.execute(
        """
        SELECT * FROM v2_purchases
        WHERE group_id = ?
        ORDER BY id DESC
        LIMIT ?
        """,
        (group_id, int(limit)),
    ).fetchall()
    return [dict(row) for row in rows]


def process_receipt(conn, user_id, items):
    """レシート品目を仕分けし、日用品スキップ / 嗜好品は家計のみ / 食材は家計+在庫。"""
    group_id = get_user_group_id(conn, user_id) or ensure_personal_group(conn, user_id)
    results = []
    for raw in items or []:
        item = raw if isinstance(raw, dict) else {"name": raw}
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        kind = classify_receipt_item(
            name,
            category=item.get("category") or "",
            kind=item.get("kind") or "",
        )
        quantity = item.get("quantity") if item.get("quantity") not in (None, "") else 1
        unit = item.get("unit") or ""
        price = int(item.get("price") or 0)
        entry = {
            "name": name,
            "normalized_name": normalize_item_name(name) or name,
            "kind": kind,
            "quantity": quantity,
            "unit": unit,
            "price": price,
            "classification_prompt": receipt_classification_prompt(name, item.get("category") or ""),
        }
        if kind == RECEIPT_KIND_DAILY:
            entry["action"] = "skipped"
            entry["reason"] = "日用品のため記録しません"
            results.append(entry)
            continue
        aisle = "お菓子・飲料（レジ周辺）" if kind == RECEIPT_KIND_TREAT else "その他"
        category = "嗜好品" if kind == RECEIPT_KIND_TREAT else "食材"
        ingredient_id = ensure_ingredient(conn, name, category=category, aisle=aisle, default_unit=unit)
        purchase_id = add_purchase_record(
            conn,
            user_id=user_id,
            group_id=group_id,
            name=name,
            quantity=quantity,
            unit=unit,
            price=price,
            ingredient_id=ingredient_id,
            aisle=aisle,
        )
        entry["purchase_id"] = purchase_id
        if kind == RECEIPT_KIND_TREAT:
            entry["action"] = "purchase_only"
            entry["reason"] = "嗜好品のため家計のみ記録"
            results.append(entry)
            continue
        stock = add_inventory_lot(
            conn,
            user_id=user_id,
            name=name,
            quantity=quantity,
            unit=unit,
            price=price,
            ingredient_id=ingredient_id,
        )
        entry["action"] = stock.get("action")
        entry["inventory_lot_id"] = stock.get("inventory_lot_id")
        entry["consumed"] = stock.get("consumed") or []
        entry["used_up_g"] = stock.get("used_up_g") or 0
        entry["used_up_yen"] = stock.get("used_up_yen") or 0
        entry["reason"] = (
            "既存の同名在庫を使い切り実績に加算して上書きしました"
            if stock.get("action") == "replaced"
            else "食材として家計と在庫に登録しました"
        )
        results.append(entry)
    return {
        "items": results,
        "inventory": list_group_inventory_lots(conn, user_id),
        "purchases": list_group_purchases(conn, user_id),
        "achievements": get_user_achievements(conn, user_id),
        "stats": get_user_stats(conn, user_id),
    }


def add_daily_nutrition(conn, user_id, log_date, calories, protein_g, fat_g, carbohydrate_g):
    now = _now()
    conn.execute(
        """
        INSERT INTO v2_daily_nutrition_logs
            (user_id, log_date, calories, protein_g, fat_g, carbohydrate_g, meal_count, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, 1, ?)
        ON CONFLICT(user_id, log_date) DO UPDATE SET
            calories = calories + excluded.calories,
            protein_g = protein_g + excluded.protein_g,
            fat_g = fat_g + excluded.fat_g,
            carbohydrate_g = carbohydrate_g + excluded.carbohydrate_g,
            meal_count = meal_count + 1,
            updated_at = excluded.updated_at
        """,
        (
            user_id,
            log_date,
            float(calories or 0),
            float(protein_g or 0),
            float(fat_g or 0),
            float(carbohydrate_g or 0),
            now,
        ),
    )
    row = conn.execute(
        """
        SELECT * FROM v2_daily_nutrition_logs
        WHERE user_id = ? AND log_date = ?
        """,
        (user_id, log_date),
    ).fetchone()
    return dict(row) if row else {}


def get_daily_nutrition(conn, user_id, log_date=None):
    day = log_date or date.today().isoformat()
    row = conn.execute(
        """
        SELECT * FROM v2_daily_nutrition_logs
        WHERE user_id = ? AND log_date = ?
        """,
        (user_id, day),
    ).fetchone()
    if not row:
        return {
            "user_id": int(user_id),
            "log_date": day,
            "calories": 0.0,
            "protein_g": 0.0,
            "fat_g": 0.0,
            "carbohydrate_g": 0.0,
            "meal_count": 0,
        }
    return dict(row)


def _rebuild_household_settings_to_group(conn):
    cols = set(_table_columns(conn, "v2_household_settings"))
    if not cols or ("group_id" in cols and "user_id" not in cols):
        return
    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute(
        """
        CREATE TABLE v2_household_settings_v4 (
            group_id INTEGER PRIMARY KEY,
            reduce_salt INTEGER NOT NULL DEFAULT 0 CHECK (reduce_salt IN (0, 1)),
            high_protein INTEGER NOT NULL DEFAULT 0 CHECK (high_protein IN (0, 1)),
            notes TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL,
            FOREIGN KEY (group_id) REFERENCES v2_groups(id) ON DELETE CASCADE
        )
        """
    )
    if "user_id" in cols:
        conn.execute(
            """
            INSERT OR IGNORE INTO v2_household_settings_v4
                (group_id, reduce_salt, high_protein, notes, updated_at)
            SELECT m.group_id, s.reduce_salt, s.high_protein, s.notes, s.updated_at
            FROM v2_household_settings s
            JOIN v2_group_members m ON m.user_id = s.user_id
            """
        )
    conn.execute("DROP TABLE v2_household_settings")
    conn.execute("ALTER TABLE v2_household_settings_v4 RENAME TO v2_household_settings")
    conn.execute("PRAGMA foreign_keys=ON")


def _rebuild_pref_table_to_group(conn, table, value_col):
    if not str(table).startswith("v2_") or not str(value_col).replace("_", "").isalnum():
        raise ValueError("不正な識別子です")
    cols = set(_table_columns(conn, table))
    if not cols or ("group_id" in cols and "user_id" not in cols):
        return
    tmp = table + "_v4"
    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute(
        f"""
        CREATE TABLE {tmp} (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            group_id INTEGER NOT NULL,
            {value_col} TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE (group_id, {value_col}),
            FOREIGN KEY (group_id) REFERENCES v2_groups(id) ON DELETE CASCADE
        )
        """
    )
    if "user_id" in cols:
        conn.execute(
            f"""
            INSERT OR IGNORE INTO {tmp} (group_id, {value_col}, created_at)
            SELECT m.group_id, s.{value_col}, s.created_at
            FROM {table} s
            JOIN v2_group_members m ON m.user_id = s.user_id
            """
        )
    conn.execute(f"DROP TABLE {table}")
    conn.execute(f"ALTER TABLE {tmp} RENAME TO {table}")
    conn.execute("PRAGMA foreign_keys=ON")


def _backfill_groups_and_owners(conn):
    """既存ユーザーを1人グループへ入れ、共有データの group_id を埋める。"""
    users = conn.execute("SELECT id, username FROM v2_users").fetchall()
    for row in users:
        ensure_personal_group(conn, int(row["id"]), row["username"] or "")
    lot_cols = set(_table_columns(conn, "v2_inventory_lots"))
    if "group_id" in lot_cols and "user_id" in lot_cols:
        conn.execute(
            """
            UPDATE v2_inventory_lots
            SET group_id = (
                SELECT m.group_id FROM v2_group_members m
                WHERE m.user_id = v2_inventory_lots.user_id
                ORDER BY m.id LIMIT 1
            )
            WHERE group_id IS NULL AND user_id IS NOT NULL
            """
        )
        if "inventory_id" in lot_cols:
            conn.execute(
                """
                UPDATE v2_inventory_lots
                SET inventory_id = (
                    SELECT i.id FROM v2_inventory i
                    WHERE i.group_id = v2_inventory_lots.group_id
                    ORDER BY i.id LIMIT 1
                )
                WHERE inventory_id IS NULL AND group_id IS NOT NULL
                """
            )
    item_cols = set(_table_columns(conn, "v2_shopping_items"))
    if "group_id" in item_cols and "user_id" in item_cols:
        conn.execute(
            """
            UPDATE v2_shopping_items
            SET group_id = (
                SELECT m.group_id FROM v2_group_members m
                WHERE m.user_id = v2_shopping_items.user_id
                ORDER BY m.id LIMIT 1
            )
            WHERE group_id IS NULL AND user_id IS NOT NULL
            """
        )
        if "shopping_list_id" in item_cols:
            conn.execute(
                """
                UPDATE v2_shopping_items
                SET shopping_list_id = (
                    SELECT l.id FROM v2_shopping_lists l
                    WHERE l.group_id = v2_shopping_items.group_id
                    ORDER BY l.id LIMIT 1
                )
                WHERE shopping_list_id IS NULL AND group_id IS NOT NULL
                """
            )
    purchase_cols = set(_table_columns(conn, "v2_purchases"))
    if "group_id" in purchase_cols and "user_id" in purchase_cols:
        conn.execute(
            """
            UPDATE v2_purchases
            SET group_id = (
                SELECT m.group_id FROM v2_group_members m
                WHERE m.user_id = v2_purchases.user_id
                ORDER BY m.id LIMIT 1
            )
            WHERE group_id IS NULL AND user_id IS NOT NULL
            """
        )
    cook_cols = set(_table_columns(conn, "v2_cooking_logs"))
    if "cooked_by_user_id" in cook_cols:
        conn.execute(
            """
            UPDATE v2_cooking_logs
            SET cooked_by_user_id = user_id
            WHERE cooked_by_user_id IS NULL AND user_id IS NOT NULL
            """
        )
    if "group_id" in cook_cols:
        conn.execute(
            """
            UPDATE v2_cooking_logs
            SET group_id = (
                SELECT m.group_id FROM v2_group_members m
                WHERE m.user_id = COALESCE(v2_cooking_logs.cooked_by_user_id, v2_cooking_logs.user_id)
                ORDER BY m.id LIMIT 1
            )
            WHERE group_id IS NULL
            """
        )
    if _table_exists(conn, "v2_meal_eaters"):
        conn.execute(
            """
            INSERT OR IGNORE INTO v2_meal_eaters (cooking_log_id, user_id, created_at)
            SELECT id, COALESCE(cooked_by_user_id, user_id), cooked_at
            FROM v2_cooking_logs
            WHERE COALESCE(cooked_by_user_id, user_id) IS NOT NULL
            """
        )


def migrate_v2_schema(conn):
    """CREATE IF NOT EXISTS では足らない列を ALTER で補う。"""
    cooking_cols = {
        "stamp": "TEXT NOT NULL DEFAULT ''",
        "stamp_code": "TEXT NOT NULL DEFAULT ''",
        "quick_comment": "TEXT NOT NULL DEFAULT ''",
        "quick_comment_code": "TEXT NOT NULL DEFAULT ''",
        "satisfaction_score": "REAL NOT NULL DEFAULT 0",
    }
    for column, ddl in cooking_cols.items():
        _ensure_column(conn, "v2_cooking_logs", column, ddl)
    feedback_cols = {
        "cooking_log_id": "INTEGER",
        "stamp": "TEXT NOT NULL DEFAULT ''",
        "stamp_code": "TEXT NOT NULL DEFAULT ''",
        "quick_comment": "TEXT NOT NULL DEFAULT ''",
        "quick_comment_code": "TEXT NOT NULL DEFAULT ''",
        "satisfaction_score": "REAL NOT NULL DEFAULT 0",
    }
    for column, ddl in feedback_cols.items():
        _ensure_column(conn, "v2_recipe_feedback", column, ddl)
    taste_cols = {
        "satisfaction_avg": "REAL NOT NULL DEFAULT 0",
        "feedback_count": "INTEGER NOT NULL DEFAULT 0",
        "repeat_weight": "REAL NOT NULL DEFAULT 0",
        "quick_weight": "REAL NOT NULL DEFAULT 0",
        "healthy_weight": "REAL NOT NULL DEFAULT 0",
        "family_weight": "REAL NOT NULL DEFAULT 0",
        "easy_weight": "REAL NOT NULL DEFAULT 0",
        "intensity_bias": "REAL NOT NULL DEFAULT 0",
    }
    for column, ddl in taste_cols.items():
        _ensure_column(conn, "v2_taste_profiles", column, ddl)
    for column, ddl in (
        ("gender", "TEXT NOT NULL DEFAULT ''"),
        ("age", "INTEGER"),
        ("activity_level", "TEXT NOT NULL DEFAULT ''"),
        ("password_hash", "TEXT NOT NULL DEFAULT ''"),
        ("nickname", "TEXT NOT NULL DEFAULT ''"),
    ):
        _ensure_column(conn, "v2_users", column, ddl)
    try:
        conn.execute(
            """
            UPDATE v2_users
            SET password_hash = passcode_hash
            WHERE IFNULL(password_hash, '') = ''
              AND IFNULL(passcode_hash, '') != ''
            """
        )
    except sqlite3.Error:
        pass
    _drop_column_if_exists(conn, "v2_users", "subscription_plan")
    _drop_column_if_exists(conn, "v2_users", "subscription_status")
    for column, ddl in (
        ("age", "INTEGER"),
        ("height_cm", "REAL"),
        ("weight_kg", "REAL"),
        ("daily_calorie_target", "INTEGER"),
        ("calorie_target_is_manual", "INTEGER NOT NULL DEFAULT 0"),
    ):
        _ensure_column(conn, "v2_user_profiles", column, ddl)
    _ensure_column(conn, "v2_cooking_logs", "difficulty", "TEXT NOT NULL DEFAULT ''")
    _ensure_column(conn, "v2_cooking_logs", "cooked_by_user_id", "INTEGER")
    _ensure_column(conn, "v2_cooking_logs", "group_id", "INTEGER")
    _ensure_column(conn, "v2_inventory_lots", "group_id", "INTEGER")
    _ensure_column(conn, "v2_inventory_lots", "inventory_id", "INTEGER")
    _ensure_column(conn, "v2_inventory_lots", "consumed_at", "TEXT")
    _ensure_column(conn, "v2_shopping_items", "group_id", "INTEGER")
    _ensure_column(conn, "v2_shopping_items", "shopping_list_id", "INTEGER")
    _ensure_column(conn, "v2_purchases", "group_id", "INTEGER")
    _ensure_column(conn, "v2_household_settings", "low_carb", "INTEGER NOT NULL DEFAULT 0")
    _ensure_column(conn, "v2_household_settings", "kids_mild", "INTEGER NOT NULL DEFAULT 0")
    seed_feedback_catalogs(conn)
    for row in conn.execute("SELECT id, username FROM v2_users").fetchall():
        ensure_personal_group(conn, int(row["id"]), row["username"] or "", with_shared=False)
    _rebuild_household_settings_to_group(conn)
    _rebuild_pref_table_to_group(conn, "v2_household_ng", "allergen_code")
    _rebuild_pref_table_to_group(conn, "v2_household_custom", "pref_code")
    _backfill_groups_and_owners(conn)
    seed_default_master_recipes(conn)
    try:
        conn.execute(
            """
            UPDATE v2_users
            SET nickname = username
            WHERE IFNULL(nickname, '') = '' AND IFNULL(username, '') != ''
            """
        )
    except sqlite3.Error:
        pass


def init_v2_db(db_path=None):
    """テーブルとインデックスを作成し、スキーマ版を記録する。"""
    path = os.path.abspath(db_path or default_db_path())
    with connect_v2(path) as conn:
        for ddl in V2_TABLE_DDL:
            conn.execute(ddl)
        migrate_v2_schema(conn)
        for ddl in V2_INDEX_DDL:
            conn.execute(ddl)
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            """
            INSERT INTO v2_schema_meta (schema_key, schema_value)
            VALUES ('version', ?)
            ON CONFLICT(schema_key) DO UPDATE SET schema_value = excluded.schema_value
            """,
            (str(SCHEMA_VERSION),),
        )
        conn.execute(
            """
            INSERT INTO v2_schema_meta (schema_key, schema_value)
            VALUES ('initialized_at', ?)
            ON CONFLICT(schema_key) DO UPDATE SET schema_value = excluded.schema_value
            """,
            (now,),
        )
        conn.commit()
    return path


def list_feedback_stamps(conn=None):
    rows = [
        {"code": code, "label": label, "sort_order": index}
        for index, (code, label) in enumerate(FEEDBACK_STAMPS)
    ]
    if conn is None:
        return rows
    db_rows = conn.execute(
        "SELECT code, label, sort_order FROM v2_feedback_stamps ORDER BY sort_order, code"
    ).fetchall()
    if db_rows:
        return [dict(row) for row in db_rows]
    return rows


def list_feedback_quick_comments(conn=None):
    rows = [
        {"code": code, "label": label, "sort_order": index}
        for index, (code, label) in enumerate(FEEDBACK_QUICK_COMMENTS)
    ]
    if conn is None:
        return rows
    db_rows = conn.execute(
        "SELECT code, label, sort_order FROM v2_feedback_quick_comments ORDER BY sort_order, code"
    ).fetchall()
    if db_rows:
        return [dict(row) for row in db_rows]
    return rows


def _normalize_choice(value, catalog):
    """カタログの code または label を (code, label) に揃える。空は ( '', '' )。未知は ValueError。"""
    text = str(value or "").strip()
    if not text:
        return "", ""
    for code, label in catalog:
        if text == code or text == label:
            return code, label
    raise ValueError(f"未登録の評価です: {text}")


def normalize_stamp(value):
    return _normalize_choice(value, FEEDBACK_STAMPS)


def normalize_quick_comment(value):
    return _normalize_choice(value, FEEDBACK_QUICK_COMMENTS)


def normalize_difficulty(value):
    text = str(value or "").strip()
    if not text:
        return ""
    aliases = {"easy": "簡単", "normal": "普通", "hard": "難しい", "難": "難しい"}
    text = aliases.get(text, text)
    if text not in DIFFICULTY_CHOICES:
        raise ValueError(f"未登録の難易度です: {text}")
    return text


def compute_feedback_weights(stamp_code="", comment_code=""):
    """スタンプと定型コメントから、味覚・次回提案用の重みを合成する。"""
    weights = {
        "satisfaction": 0.0,
        "repeat": 0.0,
        "quick": 0.0,
        "healthy": 0.0,
        "family": 0.0,
        "easy": 0.0,
        "intensity": 0.0,
        "adventurous": 0.0,
    }
    for source in (STAMP_WEIGHTS.get(stamp_code) or {}, COMMENT_WEIGHTS.get(comment_code) or {}):
        for key, delta in source.items():
            weights[key] = weights.get(key, 0.0) + float(delta)
    score = max(-1.0, min(1.0, weights["satisfaction"]))
    weights["satisfaction_score"] = round(score, 4)
    return weights


def _mix(old, delta, count):
    return (float(old or 0) * count + float(delta)) / (count + 1)


def apply_feedback_to_taste_profile(conn, user_id, weights):
    """食べた！評価を味覚プロファイルへ加算平均する。"""
    now = _now()
    conn.execute(
        """
        INSERT INTO v2_taste_profiles (user_id, updated_at)
        VALUES (?, ?)
        ON CONFLICT(user_id) DO NOTHING
        """,
        (user_id, now),
    )
    row = conn.execute(
        "SELECT * FROM v2_taste_profiles WHERE user_id = ?", (user_id,)
    ).fetchone()
    n = int(row["feedback_count"] or 0)
    conn.execute(
        """
        UPDATE v2_taste_profiles SET
            satisfaction_avg = ?,
            feedback_count = ?,
            repeat_weight = ?,
            quick_weight = ?,
            healthy_weight = ?,
            family_weight = ?,
            easy_weight = ?,
            intensity_bias = ?,
            salt_bias = ?,
            updated_at = ?
        WHERE user_id = ?
        """,
        (
            _mix(row["satisfaction_avg"], weights.get("satisfaction", 0), n),
            n + 1,
            _mix(row["repeat_weight"], weights.get("repeat", 0), n),
            _mix(row["quick_weight"], weights.get("quick", 0), n),
            _mix(row["healthy_weight"], weights.get("healthy", 0), n),
            _mix(row["family_weight"], weights.get("family", 0), n),
            _mix(row["easy_weight"], weights.get("easy", 0), n),
            _mix(row["intensity_bias"], weights.get("intensity", 0), n),
            _mix(row["salt_bias"], weights.get("intensity", 0), n),
            now,
            user_id,
        ),
    )
    return dict(conn.execute("SELECT * FROM v2_taste_profiles WHERE user_id = ?", (user_id,)).fetchone())


def suggestion_bias_from_profile(profile):
    """味覚プロファイルから、次回レシピ提案の重み付けに使う係数を返す。"""
    data = dict(profile or {})
    return {
        "prefer_repeat": float(data.get("repeat_weight") or 0),
        "prefer_quick": float(data.get("quick_weight") or 0),
        "prefer_healthy": float(data.get("healthy_weight") or 0),
        "prefer_family": float(data.get("family_weight") or 0),
        "prefer_easy": float(data.get("easy_weight") or 0),
        "intensity_bias": float(data.get("intensity_bias") or 0),
        "satisfaction": float(data.get("satisfaction_avg") or 0),
        "feedback_count": int(data.get("feedback_count") or 0),
    }


def get_or_create_v2_user(conn, username="v2_guest", is_anonymous=1):
    row = conn.execute(
        "SELECT id FROM v2_users WHERE username = ?", (username,)
    ).fetchone()
    if row:
        user_id = int(row[0])
        ensure_personal_group(conn, user_id, username)
        ensure_user_stats(conn, user_id)
        return user_id
    now = _now()
    cur = conn.execute(
        """
        INSERT INTO v2_users (username, passcode_salt, passcode_hash, is_anonymous, created_at, updated_at)
        VALUES (?, '', '', ?, ?, ?)
        """,
        (username, int(is_anonymous), now, now),
    )
    user_id = cur.lastrowid
    conn.execute(
        """
        INSERT INTO v2_user_profiles (user_id, cooking_skill, monthly_food_budget, updated_at)
        VALUES (?, '普通', 20000, ?)
        """,
        (user_id, now),
    )
    ensure_personal_group(conn, user_id, username)
    ensure_user_stats(conn, user_id)
    return user_id


def record_meal_eaten(
    conn,
    *,
    user_id,
    recipe_name,
    master_recipe_id=None,
    saved_recipe_id=None,
    slot="",
    source="",
    calories=0,
    protein_g=None,
    fat_g=None,
    carbohydrate_g=None,
    stamp=None,
    quick_comment=None,
    difficulty=None,
    meal_plan_slot_id=None,
    cooked_at=None,
    cooked_by_user_id=None,
    eater_user_ids=None,
    group_id=None,
    food_waste_g=0,
    saved_yen=0,
):
    """調理完了（食べた！）を調理ログ・評価・味覚プロファイルへ一連で書く。

    cooked_by_user_id は調理バッジ・フードロス・節約の対象。
    eater_user_ids は栄養スコアと栄養バッジの対象（食べた人全員）。
    省略時は呼び出しユーザーが調理者兼喫食者。
    """
    stamp_code, stamp_label = normalize_stamp(stamp)
    comment_code, comment_label = normalize_quick_comment(quick_comment)
    difficulty_label = normalize_difficulty(difficulty)
    weights = compute_feedback_weights(stamp_code, comment_code)
    now = cooked_at or _now()
    is_quick = 1 if weights.get("quick", 0) > 0 else 0
    is_healthy = 1 if weights.get("healthy", 0) > 0 else 0
    is_adventurous = 1 if weights.get("adventurous", 0) > 0 else 0
    master_id = (master_recipe_id or "").strip() or None
    kcal = float(calories or 0)
    cook_id = _require_existing_user(conn, cooked_by_user_id or user_id, "調理者")
    gid = group_id
    if gid is None:
        gid = get_user_group_id(conn, cook_id) or ensure_personal_group(conn, cook_id)
    eaters = []
    for raw in eater_user_ids if eater_user_ids is not None else [user_id]:
        try:
            eater_id = int(raw)
        except (TypeError, ValueError):
            continue
        if eater_id not in eaters:
            eaters.append(_require_existing_user(conn, eater_id, "喫食者"))
    if not eaters:
        eaters = [_require_existing_user(conn, user_id, "喫食者")]
    cur = conn.execute(
        """
        INSERT INTO v2_cooking_logs (
            user_id, cooked_by_user_id, group_id,
            saved_recipe_id, master_recipe_id, recipe_name, cooked_at,
            slot, source, calories, is_quick, is_healthy, is_adventurous,
            stamp, stamp_code, quick_comment, quick_comment_code, satisfaction_score,
            difficulty
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            cook_id,
            cook_id,
            gid,
            saved_recipe_id,
            master_id,
            recipe_name,
            now,
            slot or "",
            source or "",
            kcal,
            is_quick,
            is_healthy,
            is_adventurous,
            stamp_label,
            stamp_code,
            comment_label,
            comment_code,
            weights["satisfaction_score"],
            difficulty_label,
        ),
    )
    cooking_log_id = cur.lastrowid
    for eater_id in eaters:
        conn.execute(
            """
            INSERT OR IGNORE INTO v2_meal_eaters (cooking_log_id, user_id, created_at)
            VALUES (?, ?, ?)
            """,
            (cooking_log_id, eater_id, now),
        )
    bump_cook_achievements(
        conn,
        cook_id,
        food_waste_g=food_waste_g,
        saved_yen=saved_yen,
    )
    rating = 4
    if weights["satisfaction_score"] >= 0.8:
        rating = 5
    elif weights["satisfaction_score"] < 0:
        rating = 2
    taste_intensity = "濃いめ" if weights.get("intensity", 0) < 0 else "普通"
    cur = conn.execute(
        """
        INSERT INTO v2_recipe_feedback (
            user_id, saved_recipe_id, recipe_name, portion, taste_intensity, rating,
            used_suggestion, cooking_log_id, stamp, stamp_code, quick_comment,
            quick_comment_code, satisfaction_score, created_at
        ) VALUES (?, ?, ?, '', ?, ?, 1, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            saved_recipe_id,
            recipe_name,
            taste_intensity,
            rating,
            cooking_log_id,
            stamp_label,
            stamp_code,
            comment_label,
            comment_code,
            weights["satisfaction_score"],
            now,
        ),
    )
    feedback_id = cur.lastrowid
    pfc = estimate_pfc(kcal, protein_g, fat_g, carbohydrate_g)
    taste_profile = None
    eater_stats = []
    log_date = str(now)[:10]
    for eater_id in eaters:
        conn.execute(
            """
            INSERT INTO v2_nutrition_logs (
                user_id, cooking_log_id, log_date, recipe_name, slot, source,
                calories, protein_g, fat_g, carbohydrate_g, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                eater_id,
                cooking_log_id,
                log_date,
                recipe_name,
                slot or "",
                source or "",
                kcal,
                pfc["protein_g"],
                pfc["fat_g"],
                pfc["carbohydrate_g"],
                now,
            ),
        )
        daily = add_daily_nutrition(
            conn,
            eater_id,
            log_date,
            kcal,
            pfc["protein_g"],
            pfc["fat_g"],
            pfc["carbohydrate_g"],
        )
        stats = bump_nutrition_badge(conn, eater_id)
        eater_stats.append(
            {
                "user_id": eater_id,
                "nutrition_badge_count": stats["nutrition_badge_count"],
                "daily_nutrition": {
                    "log_date": log_date,
                    "calories": float(daily.get("calories") or 0),
                    "protein_g": float(daily.get("protein_g") or 0),
                    "fat_g": float(daily.get("fat_g") or 0),
                    "carbohydrate_g": float(daily.get("carbohydrate_g") or 0),
                    "meal_count": int(daily.get("meal_count") or 0),
                },
            }
        )
        profile = apply_feedback_to_taste_profile(conn, eater_id, weights)
        if eater_id == int(user_id) or taste_profile is None:
            taste_profile = profile
    if meal_plan_slot_id:
        conn.execute(
            """
            UPDATE v2_meal_plan_slots
            SET eaten = 1, eaten_at = ?
            WHERE id = ?
            """,
            (now, meal_plan_slot_id),
        )
    mbti_stamp = None
    if master_id and stamp_code:
        mbti_stamp = record_recipe_mbti_stamp(
            conn,
            user_id=user_id,
            recipe_id=master_id,
            stamp_type=stamp_code,
        )
    return {
        "cooking_log_id": cooking_log_id,
        "feedback_id": feedback_id,
        "stamp": stamp_label,
        "stamp_code": stamp_code,
        "quick_comment": comment_label,
        "quick_comment_code": comment_code,
        "difficulty": difficulty_label,
        "satisfaction_score": weights["satisfaction_score"],
        "weights": weights,
        "taste_profile": taste_profile,
        "suggestion_bias": suggestion_bias_from_profile(taste_profile),
        "mbti_stamp": mbti_stamp,
        "cooked_at": now,
        "cooked_by_user_id": cook_id,
        "group_id": gid,
        "eater_user_ids": eaters,
        "cook_stats": get_user_stats(conn, cook_id),
        "eater_stats": eater_stats,
        "food_waste_g": float(food_waste_g or 0),
        "saved_yen": int(saved_yen or 0),
    }


def estimate_pfc(calories, protein_g=None, fat_g=None, carbohydrate_g=None):
    kcal = max(0.0, float(calories or 0))
    protein = protein_g if protein_g is not None else round(kcal * 0.15 / 4.0, 1)
    fat = fat_g if fat_g is not None else round(kcal * 0.25 / 9.0, 1)
    carb = carbohydrate_g if carbohydrate_g is not None else round(kcal * 0.60 / 4.0, 1)
    return {
        "protein_g": float(protein or 0),
        "fat_g": float(fat or 0),
        "carbohydrate_g": float(carb or 0),
    }


def parse_age(value):
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip()
    digits = "".join(ch for ch in text if ch.isdigit())
    if digits:
        return int(digits)
    return None


def activity_factor(activity_level):
    text = str(activity_level or "").strip()
    if text in ACTIVITY_FACTORS:
        return ACTIVITY_FACTORS[text]
    for key, factor in ACTIVITY_FACTORS.items():
        if key and key in text:
            return factor
    return 1.55


def compute_tdee(gender="", age=None, activity_level="", height_cm=None, weight_kg=None):
    """Mifflin-St Jeor の BMR × 活動レベル。身長体重が無いときは日本人成人の目安を使う。"""
    sex = str(gender or "").strip()
    years = parse_age(age) or 30
    if weight_kg:
        weight = float(weight_kg)
    elif sex in ("男性", "男", "male", "M"):
        weight = 70.0
    elif sex in ("女性", "女", "female", "F"):
        weight = 53.0
    else:
        weight = 62.0
    if height_cm:
        height = float(height_cm)
    elif sex in ("男性", "男", "male", "M"):
        height = 170.0
    elif sex in ("女性", "女", "female", "F"):
        height = 157.0
    else:
        height = 164.0
    if sex in ("男性", "男", "male", "M"):
        bmr = 10 * weight + 6.25 * height - 5 * years + 5
    elif sex in ("女性", "女", "female", "F"):
        bmr = 10 * weight + 6.25 * height - 5 * years - 161
    else:
        bmr = 10 * weight + 6.25 * height - 5 * years - 78
    tdee = int(round(bmr * activity_factor(activity_level) / 10.0) * 10)
    return max(1200, min(4500, tdee)), round(bmr, 1)


def get_user_mbti(conn, user_id):
    row = conn.execute(
        "SELECT type_code FROM v2_food_mbti WHERE user_id = ?", (user_id,)
    ).fetchone()
    return str(row["type_code"] or "").strip().upper() if row else ""


def upsert_food_mbti(conn, user_id, type_code):
    now = _now()
    code = str(type_code or "").strip().upper()
    conn.execute(
        """
        INSERT INTO v2_food_mbti (user_id, type_code, confidence, sample_count, diagnosed_at)
        VALUES (?, ?, 'manual', 1, ?)
        ON CONFLICT(user_id) DO UPDATE SET
            type_code = excluded.type_code,
            diagnosed_at = excluded.diagnosed_at
        """,
        (user_id, code, now),
    )
    return code


def record_recipe_mbti_stamp(conn, *, user_id, recipe_id, stamp_type, mbti_type=None):
    recipe = str(recipe_id or "").strip()
    stamp = str(stamp_type or "").strip()
    if not recipe or not stamp:
        return None
    mbti = str(mbti_type or get_user_mbti(conn, user_id) or "").strip().upper()
    now = _now()
    conn.execute(
        """
        INSERT INTO v2_recipe_mbti_stamps (recipe_id, user_id, mbti_type, stamp_type, created_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(recipe_id, user_id, stamp_type) DO UPDATE SET
            mbti_type = excluded.mbti_type,
            created_at = excluded.created_at
        """,
        (recipe, user_id, mbti, stamp, now),
    )
    row = conn.execute(
        """
        SELECT id, recipe_id, user_id, mbti_type, stamp_type, created_at
        FROM v2_recipe_mbti_stamps
        WHERE recipe_id = ? AND user_id = ? AND stamp_type = ?
        """,
        (recipe, user_id, stamp),
    ).fetchone()
    return dict(row) if row else None


def add_recipe_favorite(conn, user_id, recipe_id):
    now = _now()
    conn.execute(
        """
        INSERT INTO v2_user_master_favorites (user_id, master_recipe_id, created_at)
        VALUES (?, ?, ?)
        ON CONFLICT(user_id, master_recipe_id) DO NOTHING
        """,
        (user_id, recipe_id, now),
    )
    count = conn.execute(
        "SELECT COUNT(*) FROM v2_user_master_favorites WHERE master_recipe_id = ?",
        (recipe_id,),
    ).fetchone()[0]
    conn.execute(
        "UPDATE v2_master_recipes SET favorite_count = ? WHERE id = ?",
        (int(count), recipe_id),
    )
    return int(count)


def _sync_household_pref(conn, group_id, column, pref_code, enabled, now):
    flag = 1 if enabled else 0
    conn.execute(
        f"UPDATE v2_household_settings SET {column} = ?, updated_at = ? WHERE group_id = ?",
        (flag, now, group_id),
    )
    if enabled:
        conn.execute(
            """
            INSERT INTO v2_household_custom (group_id, pref_code, created_at)
            VALUES (?, ?, ?)
            ON CONFLICT(group_id, pref_code) DO NOTHING
            """,
            (group_id, pref_code, now),
        )
    else:
        conn.execute(
            "DELETE FROM v2_household_custom WHERE group_id = ? AND pref_code = ?",
            (group_id, pref_code),
        )


def upsert_household_settings(
    conn,
    user_id,
    *,
    reduce_salt=None,
    high_protein=None,
    low_carb=None,
    kids_mild=None,
):
    now = _now()
    group_id = get_user_group_id(conn, user_id) or ensure_personal_group(conn, user_id)
    ensure_group_household_settings(conn, group_id)
    if reduce_salt is not None:
        _sync_household_pref(
            conn, group_id, "reduce_salt", "減塩意識（塩分控えめ）", reduce_salt, now
        )
        _sync_household_pref(conn, group_id, "reduce_salt", "reduce_salt", reduce_salt, now)
    if high_protein is not None:
        _sync_household_pref(
            conn, group_id, "high_protein", "筋トレ・高タンパク", high_protein, now
        )
        _sync_household_pref(conn, group_id, "high_protein", "high_protein", high_protein, now)
    if low_carb is not None:
        _sync_household_pref(conn, group_id, "low_carb", "糖質オフ（ロカボ）", low_carb, now)
        _sync_household_pref(conn, group_id, "low_carb", "low_carb", low_carb, now)
    if kids_mild is not None:
        _sync_household_pref(conn, group_id, "kids_mild", "子供向け（マイルド）", kids_mild, now)
        _sync_household_pref(conn, group_id, "kids_mild", "kids_mild", kids_mild, now)
    return get_household_settings(conn, user_id)


def get_household_settings(conn, user_id):
    group_id = get_user_group_id(conn, user_id) or ensure_personal_group(conn, user_id)
    ensure_group_household_settings(conn, group_id)
    row = conn.execute(
        """
        SELECT reduce_salt, high_protein, low_carb, kids_mild
        FROM v2_household_settings
        WHERE group_id = ?
        """,
        (group_id,),
    ).fetchone()
    flags = {
        "reduce_salt": bool(int((row["reduce_salt"] if row else 0) or 0)),
        "high_protein": bool(int((row["high_protein"] if row else 0) or 0)),
        "low_carb": bool(int((row["low_carb"] if row else 0) or 0)),
        "kids_mild": bool(int((row["kids_mild"] if row else 0) or 0)),
    }
    return {
        "group_id": group_id,
        **flags,
        "options": list_household_options(),
        "household_advice": household_advice_for_user(conn, user_id),
    }


def household_advice_for_user(conn, user_id):
    advice = []
    seen = set()
    group_id = get_user_group_id(conn, user_id)
    settings = None
    if group_id:
        settings = conn.execute(
            """
            SELECT reduce_salt, high_protein, low_carb, kids_mild
            FROM v2_household_settings
            WHERE group_id = ?
            """,
            (group_id,),
        ).fetchone()
    codes = []
    if settings:
        if int(settings["reduce_salt"] or 0):
            codes.append("reduce_salt")
        if int(settings["high_protein"] or 0):
            codes.append("high_protein")
        try:
            if int(settings["low_carb"] or 0):
                codes.append("low_carb")
        except (KeyError, IndexError):
            pass
        try:
            if int(settings["kids_mild"] or 0):
                codes.append("kids_mild")
        except (KeyError, IndexError):
            pass
    custom_rows = []
    if group_id:
        custom_rows = conn.execute(
            "SELECT pref_code FROM v2_household_custom WHERE group_id = ?",
            (group_id,),
        ).fetchall()
    for row in custom_rows:
        codes.append(row["pref_code"])
    for code in codes:
        text = HOUSEHOLD_ADVICE.get(str(code or "").strip())
        if text and text not in seen:
            seen.add(text)
            advice.append(text)
    return advice


def household_flags_for_user(conn, user_id):
    settings = get_household_settings(conn, user_id) if user_id else {}
    return {
        "reduce_salt": bool(settings.get("reduce_salt")),
        "high_protein": bool(settings.get("high_protein")),
        "low_carb": bool(settings.get("low_carb")),
        "kids_mild": bool(settings.get("kids_mild")),
    }


def household_advice_for_recipe(conn, user_id, recipe=None):
    """材料・工程に即した代替案。一般論のコピーは使わない。"""
    flags = household_flags_for_user(conn, user_id)
    recipe = recipe or {}
    names = []
    for ing in recipe.get("ingredients") or []:
        if isinstance(ing, dict):
            names.append(str(ing.get("display_name") or ing.get("name") or ""))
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
        if any(token in blob for token in ("ご飯", "白米", "米")):
            advice.append("糖質オフ：ご飯は茶碗半分（約75g）にし、野菜のおかずを増量してください。")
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


def favorite_visibility(count):
    n = int(count or 0)
    return n, n >= FAVORITE_COUNT_VISIBLE_MIN


def mbti_recommend_badge(mbti_type, peer_count):
    code = str(mbti_type or "").strip().upper()
    if not code or int(peer_count or 0) < 1:
        return ""
    return f"あなたと同じ【{code}】のユーザーから人気！"


def _recipe_social_stats(conn, recipe_id, mbti_type=""):
    fav = conn.execute(
        "SELECT COUNT(*) FROM v2_user_master_favorites WHERE master_recipe_id = ?",
        (recipe_id,),
    ).fetchone()[0]
    mbti = str(mbti_type or "").strip().upper()
    mbti_stamps = 0
    mbti_favs = 0
    if mbti:
        mbti_stamps = conn.execute(
            """
            SELECT COUNT(*) FROM v2_recipe_mbti_stamps
            WHERE recipe_id = ? AND UPPER(mbti_type) = ?
            """,
            (recipe_id, mbti),
        ).fetchone()[0]
        mbti_favs = conn.execute(
            """
            SELECT COUNT(*) FROM v2_user_master_favorites f
            JOIN v2_food_mbti m ON m.user_id = f.user_id
            WHERE f.master_recipe_id = ? AND UPPER(m.type_code) = ?
            """,
            (recipe_id, mbti),
        ).fetchone()[0]
    score = float(mbti_stamps) * 6.0 + float(mbti_favs) * 4.0 + float(fav) * 0.2
    count, show = favorite_visibility(fav)
    return {
        "favorite_count": count,
        "show_favorite_count": show,
        "mbti_stamp_count": int(mbti_stamps),
        "mbti_favorite_count": int(mbti_favs),
        "mbti_score": round(score, 3),
        "mbti_recommend_badge": mbti_recommend_badge(mbti, int(mbti_stamps) + int(mbti_favs)),
    }


def list_recipes_ranked(conn, user_id=None):
    mbti = get_user_mbti(conn, user_id) if user_id else ""
    rows = conn.execute(
        """
        SELECT id, name, genre, role, cooking_minutes, calories, servings_base, point
        FROM v2_master_recipes
        ORDER BY name
        """
    ).fetchall()
    recipes = []
    for row in rows:
        item = dict(row)
        stats = _recipe_social_stats(conn, item["id"], mbti)
        item.update(stats)
        recipes.append(item)
    recipes.sort(key=lambda r: (-r["mbti_score"], -r["favorite_count"], r["name"]))
    return {"mbti_type": mbti, "recipes": recipes}


def build_recipe_share_fields(conn, item, user_id=None):
    """X / LINE / Instagram 向けの共有文とURL。"""
    recipe_id = str((item or {}).get("id") or "").strip()
    name = str((item or {}).get("name") or "レシピ").strip() or "レシピ"
    mbti = get_user_mbti(conn, user_id) if user_id else ""
    peer = int((item or {}).get("mbti_stamp_count") or 0) + int(
        (item or {}).get("mbti_favorite_count") or 0
    )
    if not mbti:
        top = conn.execute(
            """
            SELECT mbti_type, COUNT(*) AS n
            FROM v2_recipe_mbti_stamps
            WHERE recipe_id = ? AND TRIM(mbti_type) != ''
            GROUP BY mbti_type
            ORDER BY n DESC
            LIMIT 1
            """,
            (recipe_id,),
        ).fetchone()
        if top:
            mbti = str(top["mbti_type"] or "").strip().upper()
            peer = int(top["n"] or 0)
    if mbti and peer:
        catch = f"【{mbti}】のユーザーに人気！"
    elif int((item or {}).get("favorite_count") or 0) >= FAVORITE_COUNT_VISIBLE_MIN:
        catch = f"みんなに人気の「{name}」"
    else:
        catch = f"Smart Kitchen AIの「{name}」"
    share_url = f"{SHARE_URL_BASE}/recipes/{recipe_id}"
    share_text = f"{catch} {name}のレシピはこちら {share_url}"
    return {
        "share_catchcopy": catch,
        "share_text": share_text,
        "share_url": share_url,
    }


def get_recipe_detail(conn, recipe_id, user_id=None):
    row = conn.execute(
        "SELECT * FROM v2_master_recipes WHERE id = ?", (recipe_id,)
    ).fetchone()
    if not row:
        return None
    mbti = get_user_mbti(conn, user_id) if user_id else ""
    item = dict(row)
    item.update(_recipe_social_stats(conn, recipe_id, mbti))
    item.update(build_recipe_share_fields(conn, item, user_id=user_id))
    item["steps"] = [
        dict(step)
        for step in conn.execute(
            """
            SELECT step_no, instruction FROM v2_master_recipe_steps
            WHERE master_recipe_id = ? ORDER BY step_no
            """,
            (recipe_id,),
        ).fetchall()
    ]
    item["ingredients"] = [
        dict(ing)
        for ing in conn.execute(
            """
            SELECT display_name, quantity, unit FROM v2_master_recipe_ingredients
            WHERE master_recipe_id = ? ORDER BY sort_order, id
            """,
            (recipe_id,),
        ).fetchall()
    ]
    item["household_advice"] = (
        household_advice_for_recipe(conn, user_id, item) if user_id else []
    )
    return item


def list_cooking_history(conn, user_id, limit=50):
    rows = conn.execute(
        """
        SELECT
            id,
            recipe_name,
            master_recipe_id,
            saved_recipe_id,
            cooked_at,
            slot,
            source,
            calories,
            stamp,
            stamp_code,
            quick_comment,
            quick_comment_code,
            difficulty,
            satisfaction_score
        FROM v2_cooking_logs
        WHERE user_id = ?
           OR cooked_by_user_id = ?
           OR id IN (SELECT cooking_log_id FROM v2_meal_eaters WHERE user_id = ?)
        ORDER BY cooked_at DESC, id DESC
        LIMIT ?
        """,
        (user_id, user_id, user_id, int(limit or 50)),
    ).fetchall()
    return [dict(row) for row in rows]


def upsert_v2_user_body(conn, user_id, **fields):
    """性別・年齢・活動量の更新。手動カロリーが無いときだけ TDEE を初期値として入れる。"""
    now = _now()
    conn.execute(
        """
        INSERT INTO v2_user_profiles (user_id, cooking_skill, monthly_food_budget, updated_at)
        VALUES (?, '普通', 20000, ?)
        ON CONFLICT(user_id) DO NOTHING
        """,
        (user_id, now),
    )
    profile = dict(conn.execute("SELECT * FROM v2_user_profiles WHERE user_id = ?", (user_id,)).fetchone())
    user = dict(conn.execute("SELECT * FROM v2_users WHERE id = ?", (user_id,)).fetchone())
    if "nickname" in fields and fields["nickname"] is not None and str(fields["nickname"]).strip():
        set_user_nickname(conn, user_id, fields["nickname"])
    gender = fields["gender"] if "gender" in fields and fields["gender"] is not None else (profile.get("gender") or user.get("gender") or "")
    age = parse_age(fields["age"]) if "age" in fields else parse_age(profile.get("age") or user.get("age"))
    activity = fields["activity_level"] if "activity_level" in fields and fields["activity_level"] is not None else (profile.get("activity_level") or user.get("activity_level") or "")
    height_cm = fields["height_cm"] if "height_cm" in fields else profile.get("height_cm")
    weight_kg = fields["weight_kg"] if "weight_kg" in fields else profile.get("weight_kg")
    manual_in = fields.get("daily_calorie_target")
    force_auto = bool(fields.get("force_auto_calorie"))
    is_manual = int(profile.get("calorie_target_is_manual") or 0)
    tdee, bmr = compute_tdee(gender, age, activity, height_cm, weight_kg)
    if manual_in is not None and str(manual_in).strip() != "":
        target = int(manual_in)
        is_manual = 1
        source = "manual"
    elif force_auto or not is_manual:
        target = tdee
        is_manual = 0
        source = "auto_tdee"
    else:
        target = int(profile.get("daily_calorie_target") or profile.get("daily_calorie_limit") or tdee)
        source = "manual_kept"
    age_group = ""
    if age is not None:
        decade = (int(age) // 10) * 10
        age_group = f"{decade}代"
    conn.execute(
        """
        UPDATE v2_users SET gender = ?, age = ?, activity_level = ?, updated_at = ?
        WHERE id = ?
        """,
        (gender or "", age, activity or "", now, user_id),
    )
    conn.execute(
        """
        UPDATE v2_user_profiles SET
            gender = ?, age = ?, age_group = ?, activity_level = ?,
            height_cm = ?, weight_kg = ?,
            daily_calorie_limit = ?, daily_calorie_target = ?,
            calorie_target_is_manual = ?, updated_at = ?
        WHERE user_id = ?
        """,
        (
            gender or "",
            age,
            age_group,
            activity or "",
            height_cm,
            weight_kg,
            target,
            target,
            is_manual,
            now,
            user_id,
        ),
    )
    saved = dict(conn.execute("SELECT * FROM v2_user_profiles WHERE user_id = ?", (user_id,)).fetchone())
    user_row = conn.execute(
        "SELECT username, nickname, email FROM v2_users WHERE id = ?",
        (user_id,),
    ).fetchone()
    saved["bmr"] = bmr
    saved["tdee_auto"] = tdee
    saved["calorie_source"] = source
    saved["username"] = (user_row["username"] if user_row else "") or ""
    saved["nickname"] = (user_row["nickname"] if user_row else "") or saved["username"]
    saved["email"] = (user_row["email"] if user_row else "") or ""
    return saved


def _ratio_score(actual, target):
    if target <= 0:
        return 100.0 if actual <= 0 else 0.0
    ratio = actual / target
    if 0.9 <= ratio <= 1.1:
        return 100.0
    if ratio < 0.9:
        return max(0.0, 100.0 * (ratio / 0.9))
    return max(0.0, 100.0 * (1.1 / ratio))


def nutrition_dashboard(conn, user_id, days=7):
    span = 30 if int(days or 7) >= 30 else 7
    end = date.today()
    start = end - timedelta(days=span - 1)
    profile = conn.execute(
        "SELECT daily_calorie_target, daily_calorie_limit FROM v2_user_profiles WHERE user_id = ?",
        (user_id,),
    ).fetchone()
    target = 2000
    if profile:
        target = int(profile["daily_calorie_target"] or profile["daily_calorie_limit"] or 2000)
    rows = conn.execute(
        """
        SELECT log_date,
               SUM(calories) AS calories,
               SUM(protein_g) AS protein_g,
               SUM(fat_g) AS fat_g,
               SUM(carbohydrate_g) AS carbohydrate_g
        FROM v2_nutrition_logs
        WHERE user_id = ? AND log_date >= ? AND log_date <= ?
        GROUP BY log_date
        """,
        (user_id, start.isoformat(), end.isoformat()),
    ).fetchall()
    by_date = {row["log_date"]: dict(row) for row in rows}
    trend = []
    total_cal = total_p = total_f = total_c = 0.0
    for offset in range(span):
        day = start + timedelta(days=offset)
        key = day.isoformat()
        item = by_date.get(key) or {}
        cal = float(item.get("calories") or 0)
        protein = float(item.get("protein_g") or 0)
        fat = float(item.get("fat_g") or 0)
        carb = float(item.get("carbohydrate_g") or 0)
        total_cal += cal
        total_p += protein
        total_f += fat
        total_c += carb
        trend.append({"date": key, "calories": round(cal, 1)})
    days_with = max(1, sum(1 for item in trend if item["calories"] > 0))
    calorie_score = _ratio_score(total_cal / days_with, target)
    if total_cal > 0:
        protein_score = _ratio_score((total_p * 4.0) / total_cal, 0.15)
        fat_score = _ratio_score((total_f * 9.0) / total_cal, 0.25)
        carb_score = _ratio_score((total_c * 4.0) / total_cal, 0.60)
    else:
        protein_score = fat_score = carb_score = 0.0
    comprehensive = round((calorie_score + protein_score + fat_score + carb_score) / 4.0)
    today_key = end.isoformat()
    today = by_date.get(today_key) or {"calories": 0, "protein_g": 0, "fat_g": 0, "carbohydrate_g": 0}
    return {
        "days": span,
        "daily_calorie_target": target,
        "comprehensive_score": int(max(0, min(100, comprehensive))),
        "score_breakdown": {
            "calorie": round(calorie_score, 1),
            "protein": round(protein_score, 1),
            "fat": round(fat_score, 1),
            "carbohydrate": round(carb_score, 1),
        },
        "calorie_trend": trend,
        "today": {
            "date": today_key,
            "calories": float(today.get("calories") or 0),
            "protein_g": float(today.get("protein_g") or 0),
            "fat_g": float(today.get("fat_g") or 0),
            "carbohydrate_g": float(today.get("carbohydrate_g") or 0),
        },
    }


def ensure_master_recipe(conn, recipe_id, name, **fields):
    conn.execute(
        """
        INSERT INTO v2_master_recipes (id, name, genre, role, cooking_minutes, calories, servings_base, point)
        VALUES (?, ?, ?, 'main', ?, ?, 2, ?)
        ON CONFLICT(id) DO UPDATE SET name = excluded.name
        """,
        (
            recipe_id,
            name,
            fields.get("genre") or "和食",
            fields.get("cooking_minutes") or 20,
            fields.get("calories") or 400,
            fields.get("point") or "",
        ),
    )
    return recipe_id


def _replace_master_ingredients(conn, recipe_id, ingredients):
    conn.execute(
        "DELETE FROM v2_master_recipe_ingredients WHERE master_recipe_id = ?",
        (recipe_id,),
    )
    for index, item in enumerate(ingredients or []):
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        ingredient_id = ensure_ingredient(conn, name, category=item.get("category") or "食材")
        conn.execute(
            """
            INSERT INTO v2_master_recipe_ingredients
                (master_recipe_id, ingredient_id, display_name, quantity, unit, sort_order)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                recipe_id,
                ingredient_id,
                name,
                item.get("quantity"),
                str(item.get("unit") or ""),
                index,
            ),
        )


def _replace_master_steps(conn, recipe_id, steps):
    conn.execute(
        "DELETE FROM v2_master_recipe_steps WHERE master_recipe_id = ?",
        (recipe_id,),
    )
    for index, text in enumerate(steps or [], start=1):
        conn.execute(
            """
            INSERT INTO v2_master_recipe_steps (master_recipe_id, step_no, instruction)
            VALUES (?, ?, ?)
            """,
            (recipe_id, index, str(text)),
        )


def seed_default_master_recipes(conn):
    """作り置き・世帯アドバイス用の定番を最低限入れておく。"""
    catalog = (
        {
            "id": "nikujaga",
            "name": "肉じゃが",
            "genre": "和食",
            "cooking_minutes": 30,
            "calories": 480,
            "point": "落し蓋で味を染み込ませる",
            "ingredients": (
                {"name": "じゃがいも", "quantity": 2, "unit": "個"},
                {"name": "玉ねぎ", "quantity": 1, "unit": "個"},
                {"name": "豚肉", "quantity": 150, "unit": "g"},
                {"name": "醤油", "quantity": 2, "unit": "ml"},
            ),
            "steps": (
                "じゃがいも・玉ねぎ・豚肉を切る。",
                "鍋で豚肉を炒め、野菜と醤油を加えて煮る。",
                "落し蓋をして中火で15分ほど煮る。",
            ),
        },
        {
            "id": "mapo-tofu",
            "name": "麻婆豆腐",
            "genre": "中華",
            "cooking_minutes": 20,
            "calories": 420,
            "point": "豆板醤の量で辛さを調整する",
            "ingredients": (
                {"name": "豆腐", "quantity": 1, "unit": "丁"},
                {"name": "豚ひき肉", "quantity": 100, "unit": "g"},
                {"name": "豆板醤", "quantity": 1, "unit": "g"},
                {"name": "にんにく", "quantity": 1, "unit": "片"},
            ),
            "steps": (
                "豆腐を角切りにし、ひき肉とにんにくを炒める。",
                "豆板醤を加えて炒め、豆腐を入れて煮絡める。",
            ),
        },
        {
            "id": "oyakodon",
            "name": "親子丼",
            "genre": "和食",
            "cooking_minutes": 20,
            "calories": 550,
            "point": "卵は半熟でとじる",
            "ingredients": (
                {"name": "鶏もも", "quantity": 150, "unit": "g"},
                {"name": "卵", "quantity": 2, "unit": "個"},
                {"name": "玉ねぎ", "quantity": 0.5, "unit": "個"},
                {"name": "ご飯", "quantity": 200, "unit": "g"},
            ),
            "steps": (
                "鶏ももと玉ねぎを切って煮汁で煮る。",
                "溶き卵を流し入れてとじ、ご飯にのせる。",
            ),
        },
    )
    for item in catalog:
        existing_ings = conn.execute(
            "SELECT COUNT(*) FROM v2_master_recipe_ingredients WHERE master_recipe_id = ?",
            (item["id"],),
        ).fetchone()[0]
        ensure_master_recipe(
            conn,
            item["id"],
            item["name"],
            genre=item["genre"],
            cooking_minutes=item["cooking_minutes"],
            calories=item["calories"],
            point=item["point"],
        )
        if int(existing_ings or 0) == 0:
            _replace_master_ingredients(conn, item["id"], item["ingredients"])
            _replace_master_steps(conn, item["id"], item["steps"])


def _smoke_insert(conn):
    """外部キーと CASCADE が効くことを確認する最小データ。"""
    now = _now()
    cur = conn.execute(
        """
        INSERT INTO v2_users (username, passcode_salt, passcode_hash, is_anonymous, created_at, updated_at)
        VALUES (?, '', '', 1, ?, ?)
        """,
        ("v2_smoke_user", now, now),
    )
    user_id = cur.lastrowid
    conn.execute(
        """
        INSERT INTO v2_user_profiles (user_id, cooking_skill, monthly_food_budget, updated_at)
        VALUES (?, '普通', 20000, ?)
        """,
        (user_id, now),
    )
    group_id = ensure_personal_group(conn, user_id, "v2_smoke_user")
    inventory_id = ensure_group_inventory(conn, group_id)
    conn.execute(
        """
        INSERT OR IGNORE INTO v2_ingredients (canonical_name, category, aisle, default_unit, created_at)
        VALUES ('玉ねぎ', '農産物（野菜・果物）', '野菜・果物', '個', ?)
        """,
        (now,),
    )
    onion_id = conn.execute(
        "SELECT id FROM v2_ingredients WHERE canonical_name = ?", ("玉ねぎ",)
    ).fetchone()[0]
    conn.execute(
        "INSERT OR IGNORE INTO v2_ingredient_aliases (ingredient_id, alias) VALUES (?, ?)",
        (onion_id, "たまねぎ"),
    )
    conn.execute(
        """
        INSERT INTO v2_inventory_lots
            (group_id, inventory_id, user_id, ingredient_id, display_name, quantity, unit, expiry_date, has_stock, created_at)
        VALUES (?, ?, ?, ?, '玉ねぎ', 2, '個', '2026-11-17', 1, ?)
        """,
        (group_id, inventory_id, user_id, onion_id, now),
    )
    conn.execute(
        """
        INSERT OR IGNORE INTO v2_master_recipes
            (id, name, genre, role, cooking_minutes, calories, servings_base, point)
        VALUES ('nikujaga', '肉じゃが', '和食', 'main', 30, 480, 2, 'メークインが扱いやすい')
        """
    )
    conn.execute(
        """
        INSERT INTO v2_master_recipe_ingredients
            (master_recipe_id, ingredient_id, display_name, quantity, unit, sort_order)
        VALUES ('nikujaga', ?, '玉ねぎ', 1, '個', 1)
        """,
        (onion_id,),
    )
    conn.execute(
        """
        INSERT INTO v2_master_recipe_steps (master_recipe_id, step_no, instruction)
        VALUES ('nikujaga', 4, '落し蓋をして中火で15分ほど煮る。')
        """
    )
    conn.execute(
        """
        INSERT INTO v2_household_ng (group_id, allergen_code, created_at)
        VALUES (?, '卵', ?)
        """,
        (group_id, now),
    )
    cur = conn.execute(
        """
        INSERT INTO v2_cooking_logs
            (user_id, cooked_by_user_id, group_id, master_recipe_id, recipe_name, cooked_at,
             slot, source, calories, is_quick,
             stamp, stamp_code, quick_comment, quick_comment_code, satisfaction_score)
        VALUES (?, ?, ?, 'nikujaga', '肉じゃが', ?, 'dinner', 'master', 240, 0,
                '😋最高', 'best', '家族に大好評だった', 'family_hit', 0.9)
        """,
        (user_id, user_id, group_id, now),
    )
    log_id = cur.lastrowid
    conn.execute(
        """
        INSERT INTO v2_meal_eaters (cooking_log_id, user_id, created_at)
        VALUES (?, ?, ?)
        """,
        (log_id, user_id, now),
    )
    conn.execute(
        """
        INSERT INTO v2_recipe_feedback
            (user_id, recipe_name, rating, cooking_log_id, stamp, stamp_code,
             quick_comment, quick_comment_code, satisfaction_score, created_at)
        VALUES (?, '肉じゃが', 5, ?, '😋最高', 'best', '家族に大好評だった', 'family_hit', 0.9, ?)
        """,
        (user_id, log_id, now),
    )
    conn.execute(
        """
        INSERT INTO v2_nutrition_logs
            (user_id, cooking_log_id, log_date, recipe_name, slot, source,
             calories, protein_g, fat_g, carbohydrate_g, salt_g, created_at)
        VALUES (?, ?, ?, '肉じゃが', 'dinner', 'master', 240, 18, 12, 22, 2.1, ?)
        """,
        (user_id, log_id, now[:10], now),
    )
    cur = conn.execute(
        """
        INSERT INTO v2_meal_plans (user_id, start_date, end_date, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (user_id, "2026-11-10", "2026-11-12", now, now),
    )
    plan_id = cur.lastrowid
    cur = conn.execute(
        """
        INSERT INTO v2_meal_plan_days (meal_plan_id, meal_date, day_index)
        VALUES (?, '2026-11-10', 0)
        """,
        (plan_id,),
    )
    day_id = cur.lastrowid
    conn.execute(
        """
        INSERT INTO v2_meal_plan_slots
            (meal_plan_day_id, slot, master_recipe_id, display_name, source, grocery_cost, eaten)
        VALUES (?, 'dinner', 'nikujaga', '肉じゃが', 'master', 0, 0)
        """,
        (day_id,),
    )
    record_meal_eaten(
        conn,
        user_id=user_id,
        recipe_name="肉じゃが",
        master_recipe_id="nikujaga",
        slot="lunch",
        source="calendar",
        calories=240,
        stamp="👍リピ決定",
        quick_comment="また近いうちに作りたい",
        difficulty="簡単",
    )
    conn.commit()
    return user_id


def verify_v2_schema(db_path=None, with_smoke=True):
    """テーブル構成・外部キー・CASCADE を検証し、結果辞書を返す。"""
    path = os.path.abspath(db_path or default_db_path())
    report = {"db_path": path, "ok": True, "errors": [], "tables": [], "notes": []}
    conn = connect_v2(path)
    try:
        fk = conn.execute("PRAGMA foreign_keys").fetchone()[0]
        if int(fk) != 1:
            report["ok"] = False
            report["errors"].append("PRAGMA foreign_keys が ON ではない")
        tables = list_v2_tables(conn)
        report["tables"] = tables
        missing = [name for name in EXPECTED_V2_TABLES if name not in tables]
        extra = [name for name in tables if name not in EXPECTED_V2_TABLES]
        if missing:
            report["ok"] = False
            report["errors"].append("不足テーブル: " + ", ".join(missing))
        if extra:
            report["notes"].append("定義外テーブル: " + ", ".join(extra))
        version = conn.execute(
            "SELECT schema_value FROM v2_schema_meta WHERE schema_key = 'version'"
        ).fetchone()
        if not version or str(version[0]) != str(SCHEMA_VERSION):
            report["ok"] = False
            report["errors"].append("schema version が一致しない")
        cooking_cols = set(_table_columns(conn, "v2_cooking_logs"))
        for needed in (
            "stamp",
            "stamp_code",
            "quick_comment",
            "quick_comment_code",
            "satisfaction_score",
            "difficulty",
            "cooked_by_user_id",
            "group_id",
        ):
            if needed not in cooking_cols:
                report["ok"] = False
                report["errors"].append(f"v2_cooking_logs に {needed} が無い")
        user_cols = set(_table_columns(conn, "v2_users"))
        for needed in (
            "gender",
            "age",
            "activity_level",
            "password_hash",
            "passcode_hash",
            "nickname",
        ):
            if needed not in user_cols:
                report["ok"] = False
                report["errors"].append(f"v2_users に {needed} が無い")
        household_cols = set(_table_columns(conn, "v2_household_settings"))
        if "group_id" not in household_cols:
            report["ok"] = False
            report["errors"].append("v2_household_settings に group_id が無い")
        for needed in ("low_carb", "kids_mild", "reduce_salt", "high_protein"):
            if needed not in household_cols:
                report["ok"] = False
                report["errors"].append(f"v2_household_settings に {needed} が無い")
        if "group_id" not in set(_table_columns(conn, "v2_inventory")):
            report["ok"] = False
            report["errors"].append("v2_inventory に group_id が無い")
        if "group_id" not in set(_table_columns(conn, "v2_shopping_lists")):
            report["ok"] = False
            report["errors"].append("v2_shopping_lists に group_id が無い")
        prepared_cols = set(_table_columns(conn, "v2_prepared_meals"))
        for needed in ("servings_left", "calories_per_serving", "group_id", "recipe_name"):
            if needed not in prepared_cols:
                report["ok"] = False
                report["errors"].append(f"v2_prepared_meals に {needed} が無い")
        eater_cols = set(_table_columns(conn, "v2_meal_eaters"))
        for needed in ("cooking_log_id", "user_id"):
            if needed not in eater_cols:
                report["ok"] = False
                report["errors"].append(f"v2_meal_eaters に {needed} が無い")
        stats_cols = set(_table_columns(conn, "v2_user_stats"))
        for needed in ("cook_badge_count", "nutrition_badge_count", "food_waste_g", "saved_yen"):
            if needed not in stats_cols:
                report["ok"] = False
                report["errors"].append(f"v2_user_stats に {needed} が無い")
        achievement_cols = set(_table_columns(conn, "v2_user_achievements"))
        for needed in ("used_up_g", "used_up_yen", "food_waste_saved_g", "food_waste_saved_yen"):
            if needed not in achievement_cols:
                report["ok"] = False
                report["errors"].append(f"v2_user_achievements に {needed} が無い")
        daily_cols = set(_table_columns(conn, "v2_daily_nutrition_logs"))
        for needed in ("user_id", "log_date", "calories", "protein_g", "meal_count"):
            if needed not in daily_cols:
                report["ok"] = False
                report["errors"].append(f"v2_daily_nutrition_logs に {needed} が無い")
        profile_cols = set(_table_columns(conn, "v2_user_profiles"))
        if "daily_calorie_target" not in profile_cols:
            report["ok"] = False
            report["errors"].append("v2_user_profiles に daily_calorie_target が無い")
        stamp_n = conn.execute("SELECT COUNT(*) FROM v2_feedback_stamps").fetchone()[0]
        comment_n = conn.execute("SELECT COUNT(*) FROM v2_feedback_quick_comments").fetchone()[0]
        if int(stamp_n) != len(FEEDBACK_STAMPS):
            report["ok"] = False
            report["errors"].append("スタンプカタログの件数が一致しない")
        if int(comment_n) != len(FEEDBACK_QUICK_COMMENTS):
            report["ok"] = False
            report["errors"].append("定型コメントカタログの件数が一致しない")

        if with_smoke:
            user_id = _smoke_insert(conn)
            group_id = get_user_group_id(conn, user_id)
            joined = conn.execute(
                """
                SELECT u.username, i.canonical_name, n.calories, s.display_name
                FROM v2_users u
                JOIN v2_group_members m ON m.user_id = u.id
                JOIN v2_inventory_lots lot ON lot.group_id = m.group_id
                JOIN v2_ingredients i ON i.id = lot.ingredient_id
                JOIN v2_nutrition_logs n ON n.user_id = u.id
                JOIN v2_meal_plan_slots s ON s.master_recipe_id = 'nikujaga'
                WHERE u.id = ?
                """,
                (user_id,),
            ).fetchone()
            if not joined:
                report["ok"] = False
                report["errors"].append("結合クエリが行を返さなかった")
            if not group_id:
                report["ok"] = False
                report["errors"].append("ユーザーがグループに所属していない")
            member_role = conn.execute(
                "SELECT role FROM v2_group_members WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            if not member_role or member_role["role"] != "admin":
                report["ok"] = False
                report["errors"].append("初期1人グループの role=admin が無い")
            stamp_row = conn.execute(
                """
                SELECT stamp, quick_comment, stamp_code, cooked_by_user_id, group_id
                FROM v2_cooking_logs
                WHERE cooked_by_user_id = ? AND stamp_code = 'repeat'
                """,
                (user_id,),
            ).fetchone()
            if not stamp_row or stamp_row["stamp"] != "👍リピ決定":
                report["ok"] = False
                report["errors"].append("食べた！のスタンプが調理ログに保存されていない")
            eater_row = conn.execute(
                "SELECT COUNT(*) FROM v2_meal_eaters WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            if not eater_row or int(eater_row[0] or 0) < 1:
                report["ok"] = False
                report["errors"].append("喫食者テーブルに行が無い")
            diff_row = conn.execute(
                "SELECT difficulty FROM v2_cooking_logs WHERE cooked_by_user_id = ? AND difficulty = '簡単'",
                (user_id,),
            ).fetchone()
            if not diff_row:
                report["ok"] = False
                report["errors"].append("食べた！の難易度が調理ログに保存されていない")
            taste_row = conn.execute(
                "SELECT feedback_count, repeat_weight FROM v2_taste_profiles WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            if not taste_row or int(taste_row["feedback_count"] or 0) < 1:
                report["ok"] = False
                report["errors"].append("スタンプ評価が味覚プロファイルに反映されていない")
            lots_before = conn.execute(
                "SELECT COUNT(*) FROM v2_inventory_lots WHERE group_id = ?",
                (group_id,),
            ).fetchone()[0]
            fridge_before = conn.execute(
                "SELECT COUNT(*) FROM v2_inventory WHERE group_id = ?",
                (group_id,),
            ).fetchone()[0]
            settings_before = conn.execute(
                "SELECT COUNT(*) FROM v2_household_settings WHERE group_id = ?",
                (group_id,),
            ).fetchone()[0]
            conn.execute("DELETE FROM v2_users WHERE id = ?", (user_id,))
            conn.commit()
            leftover_user = conn.execute(
                "SELECT COUNT(*) FROM v2_user_profiles WHERE user_id = ?", (user_id,)
            ).fetchone()[0]
            leftover_member = conn.execute(
                "SELECT COUNT(*) FROM v2_group_members WHERE user_id = ?",
                (user_id,),
            ).fetchone()[0]
            lots_after = conn.execute(
                "SELECT COUNT(*) FROM v2_inventory_lots WHERE group_id = ?",
                (group_id,),
            ).fetchone()[0]
            fridge_after = conn.execute(
                "SELECT COUNT(*) FROM v2_inventory WHERE group_id = ?",
                (group_id,),
            ).fetchone()[0]
            settings_after = conn.execute(
                "SELECT COUNT(*) FROM v2_household_settings WHERE group_id = ?",
                (group_id,),
            ).fetchone()[0]
            if leftover_user != 0 or leftover_member != 0:
                report["ok"] = False
                report["errors"].append("ユーザー削除時に個人データ / 所属が残った")
            elif lots_before < 1 or fridge_before < 1 or settings_before < 1:
                report["ok"] = False
                report["errors"].append("グループ所有の在庫・世帯設定が作られていない")
            elif lots_after != lots_before or fridge_after != fridge_before or settings_after != settings_before:
                report["ok"] = False
                report["errors"].append("ユーザー削除でグループの在庫・世帯設定が消えた")
            else:
                report["notes"].append("ユーザー削除後もグループの在庫・世帯設定が残ることを確認")
            leftover_master = conn.execute(
                "SELECT COUNT(*) FROM v2_master_recipes WHERE id = 'nikujaga'"
            ).fetchone()[0]
            if leftover_master != 1:
                report["ok"] = False
                report["errors"].append("定番レシピがユーザー削除で消えた（残すべき）")
            conn.execute("DELETE FROM v2_groups WHERE id = ?", (group_id,))
            conn.commit()
            lots_gone = conn.execute(
                "SELECT COUNT(*) FROM v2_inventory_lots WHERE group_id = ?",
                (group_id,),
            ).fetchone()[0]
            fridge_gone = conn.execute(
                "SELECT COUNT(*) FROM v2_inventory WHERE group_id = ?",
                (group_id,),
            ).fetchone()[0]
            if lots_gone != 0 or fridge_gone != 0:
                report["ok"] = False
                report["errors"].append("グループ削除時に在庫が残った")
            else:
                report["notes"].append("グループ削除で在庫が CASCADE することを確認")
            conn.execute("DELETE FROM v2_master_recipes WHERE id = 'nikujaga'")
            conn.execute("DELETE FROM v2_ingredients WHERE canonical_name = '玉ねぎ'")
            conn.commit()
    finally:
        conn.close()
    return report


def build_sqlalchemy_models():
    """SQLAlchemy が入っているときだけ Declarative モデルを返す。必須ではない。"""
    try:
        from sqlalchemy import (
            CheckConstraint,
            Column,
            Float,
            ForeignKey,
            Integer,
            String,
            Text,
            UniqueConstraint,
        )
        from sqlalchemy.orm import declarative_base, relationship
    except ImportError as exc:
        raise ImportError(
            "SQLAlchemy は任意依存です。未インストールでも sqlite3 でスキーマは作れます。"
            " pip install sqlalchemy でモデル定義も使えます。"
        ) from exc

    Base = declarative_base()

    class SchemaMeta(Base):
        __tablename__ = "v2_schema_meta"
        schema_key = Column(String, primary_key=True)
        schema_value = Column(String, nullable=False)

    class User(Base):
        __tablename__ = "v2_users"
        id = Column(Integer, primary_key=True)
        username = Column(String, nullable=False, unique=True)
        passcode_salt = Column(String, nullable=False, default="")
        passcode_hash = Column(String, nullable=False, default="")
        password_hash = Column(String, nullable=False, default="")
        is_anonymous = Column(Integer, nullable=False, default=0)
        email = Column(String, nullable=False, default="")
        nickname = Column(String, nullable=False, default="")
        gender = Column(String, nullable=False, default="")
        age = Column(Integer)
        activity_level = Column(String, nullable=False, default="")
        created_at = Column(String, nullable=False)
        updated_at = Column(String, nullable=False)
        profile = relationship("UserProfile", back_populates="user", uselist=False)
        memberships = relationship("GroupMember", back_populates="user")
        auth_tokens = relationship("AuthToken", back_populates="user")

    class Group(Base):
        __tablename__ = "v2_groups"
        id = Column(Integer, primary_key=True)
        name = Column(String, nullable=False, default="")
        created_at = Column(String, nullable=False)
        members = relationship("GroupMember", back_populates="group")
        inventory = relationship("Inventory", back_populates="group")
        shopping_lists = relationship("ShoppingList", back_populates="group")
        household_settings = relationship(
            "HouseholdSettings", back_populates="group", uselist=False
        )

    class GroupMember(Base):
        __tablename__ = "v2_group_members"
        __table_args__ = (
            UniqueConstraint("group_id", "user_id"),
            CheckConstraint("role IN ('admin', 'member')"),
        )
        id = Column(Integer, primary_key=True)
        group_id = Column(Integer, ForeignKey("v2_groups.id", ondelete="CASCADE"), nullable=False)
        user_id = Column(Integer, ForeignKey("v2_users.id", ondelete="CASCADE"), nullable=False)
        role = Column(String, nullable=False, default="member")
        joined_at = Column(String, nullable=False)
        group = relationship("Group", back_populates="members")
        user = relationship("User", back_populates="memberships")

    class UserProfile(Base):
        __tablename__ = "v2_user_profiles"
        user_id = Column(Integer, ForeignKey("v2_users.id", ondelete="CASCADE"), primary_key=True)
        gender = Column(String, nullable=False, default="")
        age = Column(Integer)
        age_group = Column(String, nullable=False, default="")
        activity_level = Column(String, nullable=False, default="")
        height_cm = Column(Float)
        weight_kg = Column(Float)
        cooking_skill = Column(String, nullable=False, default="普通")
        daily_calorie_limit = Column(Integer)
        daily_calorie_target = Column(Integer)
        calorie_target_is_manual = Column(Integer, nullable=False, default=0)
        monthly_food_budget = Column(Integer, nullable=False, default=20000)
        default_servings = Column(Integer, nullable=False, default=2)
        updated_at = Column(String, nullable=False)
        user = relationship("User", back_populates="profile")

    class HouseholdNg(Base):
        __tablename__ = "v2_household_ng"
        __table_args__ = (UniqueConstraint("group_id", "allergen_code"),)
        id = Column(Integer, primary_key=True)
        group_id = Column(Integer, ForeignKey("v2_groups.id", ondelete="CASCADE"), nullable=False)
        allergen_code = Column(String, nullable=False)
        created_at = Column(String, nullable=False)

    class HouseholdCustom(Base):
        __tablename__ = "v2_household_custom"
        __table_args__ = (UniqueConstraint("group_id", "pref_code"),)
        id = Column(Integer, primary_key=True)
        group_id = Column(Integer, ForeignKey("v2_groups.id", ondelete="CASCADE"), nullable=False)
        pref_code = Column(String, nullable=False)
        created_at = Column(String, nullable=False)

    class HouseholdSettings(Base):
        __tablename__ = "v2_household_settings"
        group_id = Column(Integer, ForeignKey("v2_groups.id", ondelete="CASCADE"), primary_key=True)
        reduce_salt = Column(Integer, nullable=False, default=0)
        high_protein = Column(Integer, nullable=False, default=0)
        low_carb = Column(Integer, nullable=False, default=0)
        kids_mild = Column(Integer, nullable=False, default=0)
        notes = Column(Text, nullable=False, default="")
        updated_at = Column(String, nullable=False)
        group = relationship("Group", back_populates="household_settings")

    class Ingredient(Base):
        __tablename__ = "v2_ingredients"
        id = Column(Integer, primary_key=True)
        canonical_name = Column(String, nullable=False, unique=True)
        category = Column(String, nullable=False, default="その他")
        aisle = Column(String, nullable=False, default="その他")
        default_unit = Column(String, nullable=False, default="")
        package_qty = Column(Float)
        package_unit = Column(String, nullable=False, default="")
        typical_price = Column(Integer)
        created_at = Column(String, nullable=False)
        aliases = relationship("IngredientAlias", back_populates="ingredient")

    class IngredientAlias(Base):
        __tablename__ = "v2_ingredient_aliases"
        id = Column(Integer, primary_key=True)
        ingredient_id = Column(
            Integer, ForeignKey("v2_ingredients.id", ondelete="CASCADE"), nullable=False
        )
        alias = Column(String, nullable=False, unique=True)
        ingredient = relationship("Ingredient", back_populates="aliases")

    class OwnedSeasoning(Base):
        __tablename__ = "v2_owned_seasonings"
        __table_args__ = (UniqueConstraint("user_id", "ingredient_id"),)
        id = Column(Integer, primary_key=True)
        user_id = Column(Integer, ForeignKey("v2_users.id", ondelete="CASCADE"), nullable=False)
        ingredient_id = Column(
            Integer, ForeignKey("v2_ingredients.id", ondelete="CASCADE"), nullable=False
        )

    class Inventory(Base):
        __tablename__ = "v2_inventory"
        id = Column(Integer, primary_key=True)
        group_id = Column(Integer, ForeignKey("v2_groups.id", ondelete="CASCADE"), nullable=False)
        name = Column(String, nullable=False, default="冷蔵庫")
        created_at = Column(String, nullable=False)
        updated_at = Column(String, nullable=False)
        group = relationship("Group", back_populates="inventory")
        lots = relationship("InventoryLot", back_populates="inventory")

    class InventoryLot(Base):
        __tablename__ = "v2_inventory_lots"
        id = Column(Integer, primary_key=True)
        group_id = Column(Integer, ForeignKey("v2_groups.id", ondelete="CASCADE"), nullable=False)
        inventory_id = Column(Integer, ForeignKey("v2_inventory.id", ondelete="SET NULL"))
        user_id = Column(Integer, ForeignKey("v2_users.id", ondelete="SET NULL"))
        ingredient_id = Column(Integer, ForeignKey("v2_ingredients.id", ondelete="SET NULL"))
        display_name = Column(String, nullable=False)
        quantity = Column(Float, nullable=False, default=1)
        unit = Column(String, nullable=False, default="")
        expiry_date = Column(String)
        has_stock = Column(Integer, nullable=False, default=1)
        purchase_price = Column(Integer, nullable=False, default=0)
        created_at = Column(String, nullable=False)
        consumed_at = Column(String)
        inventory = relationship("Inventory", back_populates="lots")

    class ShoppingList(Base):
        __tablename__ = "v2_shopping_lists"
        id = Column(Integer, primary_key=True)
        group_id = Column(Integer, ForeignKey("v2_groups.id", ondelete="CASCADE"), nullable=False)
        name = Column(String, nullable=False, default="買い物リスト")
        created_at = Column(String, nullable=False)
        updated_at = Column(String, nullable=False)
        group = relationship("Group", back_populates="shopping_lists")
        items = relationship("ShoppingItem", back_populates="shopping_list")

    class ShoppingItem(Base):
        __tablename__ = "v2_shopping_items"
        id = Column(Integer, primary_key=True)
        group_id = Column(Integer, ForeignKey("v2_groups.id", ondelete="CASCADE"), nullable=False)
        shopping_list_id = Column(Integer, ForeignKey("v2_shopping_lists.id", ondelete="SET NULL"))
        user_id = Column(Integer, ForeignKey("v2_users.id", ondelete="SET NULL"))
        ingredient_id = Column(Integer, ForeignKey("v2_ingredients.id", ondelete="SET NULL"))
        display_name = Column(String, nullable=False)
        quantity = Column(Float, nullable=False, default=1)
        unit = Column(String, nullable=False, default="個")
        package_label = Column(String, nullable=False, default="")
        aisle = Column(String, nullable=False, default="その他")
        added_reason = Column(String, nullable=False, default="")
        is_bought = Column(Integer, nullable=False, default=0)
        purchase_logged = Column(Integer, nullable=False, default=0)
        created_at = Column(String, nullable=False)
        shopping_list = relationship("ShoppingList", back_populates="items")

    class Purchase(Base):
        __tablename__ = "v2_purchases"
        id = Column(Integer, primary_key=True)
        group_id = Column(Integer, ForeignKey("v2_groups.id", ondelete="CASCADE"))
        user_id = Column(Integer, ForeignKey("v2_users.id", ondelete="SET NULL"))
        ingredient_id = Column(Integer, ForeignKey("v2_ingredients.id", ondelete="SET NULL"))
        display_name = Column(String, nullable=False)
        quantity = Column(Float)
        unit = Column(String, nullable=False, default="")
        price = Column(Integer, nullable=False, default=0)
        unit_price = Column(Float)
        aisle = Column(String, nullable=False, default="その他")
        purchased_at = Column(String, nullable=False)

    class MasterRecipe(Base):
        __tablename__ = "v2_master_recipes"
        id = Column(String, primary_key=True)
        name = Column(String, nullable=False)
        genre = Column(String, nullable=False, default="")
        role = Column(String, nullable=False, default="main")
        cooking_minutes = Column(Integer)
        calories = Column(Integer, nullable=False, default=0)
        servings_base = Column(Integer, nullable=False, default=2)
        wash_up_score = Column(Integer)
        tool_count = Column(Integer)
        favorite_count = Column(Integer, nullable=False, default=0)
        calendar_only = Column(Integer, nullable=False, default=0)
        point = Column(Text, nullable=False, default="")
        prep_tips = Column(Text, nullable=False, default="")
        image_path = Column(String, nullable=False, default="")

    class MasterRecipeIngredient(Base):
        __tablename__ = "v2_master_recipe_ingredients"
        id = Column(Integer, primary_key=True)
        master_recipe_id = Column(
            String, ForeignKey("v2_master_recipes.id", ondelete="CASCADE"), nullable=False
        )
        ingredient_id = Column(Integer, ForeignKey("v2_ingredients.id", ondelete="SET NULL"))
        display_name = Column(String, nullable=False)
        quantity = Column(Float)
        unit = Column(String, nullable=False, default="")
        sort_order = Column(Integer, nullable=False, default=0)

    class MasterRecipeStep(Base):
        __tablename__ = "v2_master_recipe_steps"
        __table_args__ = (UniqueConstraint("master_recipe_id", "step_no"),)
        id = Column(Integer, primary_key=True)
        master_recipe_id = Column(
            String, ForeignKey("v2_master_recipes.id", ondelete="CASCADE"), nullable=False
        )
        step_no = Column(Integer, nullable=False)
        instruction = Column(Text, nullable=False)

    class MasterRecipeNutrient(Base):
        __tablename__ = "v2_master_recipe_nutrients"
        id = Column(Integer, primary_key=True)
        master_recipe_id = Column(
            String, ForeignKey("v2_master_recipes.id", ondelete="CASCADE"), nullable=False
        )
        nutrient_label = Column(String, nullable=False)
        is_included = Column(Integer, nullable=False, default=1)

    class UserMasterFavorite(Base):
        __tablename__ = "v2_user_master_favorites"
        user_id = Column(Integer, ForeignKey("v2_users.id", ondelete="CASCADE"), primary_key=True)
        master_recipe_id = Column(
            String, ForeignKey("v2_master_recipes.id", ondelete="CASCADE"), primary_key=True
        )
        created_at = Column(String, nullable=False)

    class SavedRecipe(Base):
        __tablename__ = "v2_saved_recipes"
        id = Column(Integer, primary_key=True)
        user_id = Column(Integer, ForeignKey("v2_users.id", ondelete="CASCADE"), nullable=False)
        name = Column(String, nullable=False)
        category = Column(String, nullable=False, default="")
        time_text = Column(String, nullable=False, default="")
        source = Column(String, nullable=False, default="ai")
        master_recipe_id = Column(String, ForeignKey("v2_master_recipes.id", ondelete="SET NULL"))
        is_favorite = Column(Integer, nullable=False, default=0)
        servings = Column(Integer, nullable=False, default=2)
        total_calories = Column(Integer, nullable=False, default=0)
        created_at = Column(String, nullable=False)

    class SavedRecipeDish(Base):
        __tablename__ = "v2_saved_recipe_dishes"
        id = Column(Integer, primary_key=True)
        saved_recipe_id = Column(
            Integer, ForeignKey("v2_saved_recipes.id", ondelete="CASCADE"), nullable=False
        )
        slot_label = Column(String, nullable=False, default="主菜")
        dish_name = Column(String, nullable=False, default="")
        sort_order = Column(Integer, nullable=False, default=0)

    class SavedRecipeIngredient(Base):
        __tablename__ = "v2_saved_recipe_ingredients"
        id = Column(Integer, primary_key=True)
        saved_recipe_id = Column(
            Integer, ForeignKey("v2_saved_recipes.id", ondelete="CASCADE"), nullable=False
        )
        dish_id = Column(Integer, ForeignKey("v2_saved_recipe_dishes.id", ondelete="CASCADE"))
        ingredient_id = Column(Integer, ForeignKey("v2_ingredients.id", ondelete="SET NULL"))
        display_name = Column(String, nullable=False)
        quantity = Column(Float)
        unit = Column(String, nullable=False, default="")
        sort_order = Column(Integer, nullable=False, default=0)

    class SavedRecipeStep(Base):
        __tablename__ = "v2_saved_recipe_steps"
        id = Column(Integer, primary_key=True)
        saved_recipe_id = Column(
            Integer, ForeignKey("v2_saved_recipes.id", ondelete="CASCADE"), nullable=False
        )
        dish_id = Column(Integer, ForeignKey("v2_saved_recipe_dishes.id", ondelete="CASCADE"))
        step_no = Column(Integer, nullable=False)
        instruction = Column(Text, nullable=False)

    class CookingLog(Base):
        __tablename__ = "v2_cooking_logs"
        id = Column(Integer, primary_key=True)
        user_id = Column(Integer, ForeignKey("v2_users.id", ondelete="SET NULL"))
        cooked_by_user_id = Column(Integer, ForeignKey("v2_users.id", ondelete="SET NULL"))
        group_id = Column(Integer, ForeignKey("v2_groups.id", ondelete="CASCADE"))
        saved_recipe_id = Column(Integer, ForeignKey("v2_saved_recipes.id", ondelete="SET NULL"))
        master_recipe_id = Column(String, ForeignKey("v2_master_recipes.id", ondelete="SET NULL"))
        recipe_name = Column(String, nullable=False)
        cooked_at = Column(String, nullable=False)
        slot = Column(String, nullable=False, default="")
        source = Column(String, nullable=False, default="")
        calories = Column(Float, nullable=False, default=0)
        cooking_minutes = Column(Integer)
        is_quick = Column(Integer, nullable=False, default=0)
        is_healthy = Column(Integer, nullable=False, default=0)
        is_adventurous = Column(Integer, nullable=False, default=0)
        stamp = Column(String, nullable=False, default="")
        stamp_code = Column(String, nullable=False, default="")
        quick_comment = Column(String, nullable=False, default="")
        quick_comment_code = Column(String, nullable=False, default="")
        satisfaction_score = Column(Float, nullable=False, default=0)
        difficulty = Column(String, nullable=False, default="")
        eaters = relationship("MealEater", back_populates="cooking_log")

    class MealEater(Base):
        __tablename__ = "v2_meal_eaters"
        __table_args__ = (UniqueConstraint("cooking_log_id", "user_id"),)
        id = Column(Integer, primary_key=True)
        cooking_log_id = Column(
            Integer, ForeignKey("v2_cooking_logs.id", ondelete="CASCADE"), nullable=False
        )
        user_id = Column(Integer, ForeignKey("v2_users.id", ondelete="CASCADE"), nullable=False)
        created_at = Column(String, nullable=False)
        cooking_log = relationship("CookingLog", back_populates="eaters")

    class CookingLogIngredient(Base):
        __tablename__ = "v2_cooking_log_ingredients"
        id = Column(Integer, primary_key=True)
        cooking_log_id = Column(
            Integer, ForeignKey("v2_cooking_logs.id", ondelete="CASCADE"), nullable=False
        )
        ingredient_id = Column(Integer, ForeignKey("v2_ingredients.id", ondelete="SET NULL"))
        display_name = Column(String, nullable=False)
        quantity = Column(Float)
        unit = Column(String, nullable=False, default="")

    class NutritionLog(Base):
        __tablename__ = "v2_nutrition_logs"
        id = Column(Integer, primary_key=True)
        user_id = Column(Integer, ForeignKey("v2_users.id", ondelete="CASCADE"), nullable=False)
        cooking_log_id = Column(Integer, ForeignKey("v2_cooking_logs.id", ondelete="SET NULL"))
        log_date = Column(String, nullable=False)
        recipe_name = Column(String, nullable=False, default="")
        slot = Column(String, nullable=False, default="")
        source = Column(String, nullable=False, default="")
        calories = Column(Float, nullable=False, default=0)
        protein_g = Column(Float, nullable=False, default=0)
        fat_g = Column(Float, nullable=False, default=0)
        carbohydrate_g = Column(Float, nullable=False, default=0)
        fiber_g = Column(Float, nullable=False, default=0)
        salt_g = Column(Float, nullable=False, default=0)
        created_at = Column(String, nullable=False)

    class RecipeFeedback(Base):
        __tablename__ = "v2_recipe_feedback"
        id = Column(Integer, primary_key=True)
        user_id = Column(Integer, ForeignKey("v2_users.id", ondelete="CASCADE"), nullable=False)
        saved_recipe_id = Column(Integer, ForeignKey("v2_saved_recipes.id", ondelete="SET NULL"))
        recipe_name = Column(String, nullable=False)
        portion = Column(String, nullable=False, default="")
        taste_intensity = Column(String, nullable=False, default="")
        rating = Column(Integer, nullable=False, default=3)
        used_suggestion = Column(Integer, nullable=False, default=0)
        cooking_log_id = Column(Integer, ForeignKey("v2_cooking_logs.id", ondelete="SET NULL"))
        stamp = Column(String, nullable=False, default="")
        stamp_code = Column(String, nullable=False, default="")
        quick_comment = Column(String, nullable=False, default="")
        quick_comment_code = Column(String, nullable=False, default="")
        satisfaction_score = Column(Float, nullable=False, default=0)
        created_at = Column(String, nullable=False)

    class TasteProfile(Base):
        __tablename__ = "v2_taste_profiles"
        user_id = Column(Integer, ForeignKey("v2_users.id", ondelete="CASCADE"), primary_key=True)
        salt_bias = Column(Float, nullable=False, default=0)
        sweet_bias = Column(Float, nullable=False, default=0)
        spicy_bias = Column(Float, nullable=False, default=0)
        umami_bias = Column(Float, nullable=False, default=0)
        satisfaction_avg = Column(Float, nullable=False, default=0)
        feedback_count = Column(Integer, nullable=False, default=0)
        repeat_weight = Column(Float, nullable=False, default=0)
        quick_weight = Column(Float, nullable=False, default=0)
        healthy_weight = Column(Float, nullable=False, default=0)
        family_weight = Column(Float, nullable=False, default=0)
        easy_weight = Column(Float, nullable=False, default=0)
        intensity_bias = Column(Float, nullable=False, default=0)
        updated_at = Column(String, nullable=False)

    class FeedbackStamp(Base):
        __tablename__ = "v2_feedback_stamps"
        code = Column(String, primary_key=True)
        label = Column(String, nullable=False, unique=True)
        sort_order = Column(Integer, nullable=False, default=0)

    class FeedbackQuickComment(Base):
        __tablename__ = "v2_feedback_quick_comments"
        code = Column(String, primary_key=True)
        label = Column(String, nullable=False, unique=True)
        sort_order = Column(Integer, nullable=False, default=0)

    class FoodMbti(Base):
        __tablename__ = "v2_food_mbti"
        user_id = Column(Integer, ForeignKey("v2_users.id", ondelete="CASCADE"), primary_key=True)
        type_code = Column(String, nullable=False, default="")
        confidence = Column(String, nullable=False, default="")
        sample_count = Column(Integer, nullable=False, default=0)
        axis_scores_json = Column(Text, nullable=False, default="{}")
        diagnosed_at = Column(String, nullable=False)

    class MealPlan(Base):
        __tablename__ = "v2_meal_plans"
        id = Column(Integer, primary_key=True)
        user_id = Column(Integer, ForeignKey("v2_users.id", ondelete="CASCADE"), nullable=False)
        start_date = Column(String, nullable=False)
        end_date = Column(String, nullable=False)
        created_at = Column(String, nullable=False)
        updated_at = Column(String, nullable=False)

    class MealPlanDay(Base):
        __tablename__ = "v2_meal_plan_days"
        __table_args__ = (UniqueConstraint("meal_plan_id", "meal_date"),)
        id = Column(Integer, primary_key=True)
        meal_plan_id = Column(
            Integer, ForeignKey("v2_meal_plans.id", ondelete="CASCADE"), nullable=False
        )
        meal_date = Column(String, nullable=False)
        day_index = Column(Integer, nullable=False, default=0)
        request_text = Column(Text, nullable=False, default="")

    class MealPlanSlot(Base):
        __tablename__ = "v2_meal_plan_slots"
        __table_args__ = (
            UniqueConstraint("meal_plan_day_id", "slot"),
            CheckConstraint("slot IN ('breakfast', 'lunch', 'dinner')"),
        )
        id = Column(Integer, primary_key=True)
        meal_plan_day_id = Column(
            Integer, ForeignKey("v2_meal_plan_days.id", ondelete="CASCADE"), nullable=False
        )
        slot = Column(String, nullable=False)
        master_recipe_id = Column(String, ForeignKey("v2_master_recipes.id", ondelete="SET NULL"))
        display_name = Column(String, nullable=False, default="")
        source = Column(String, nullable=False, default="master")
        coverage = Column(Float)
        grocery_cost = Column(Integer, nullable=False, default=0)
        eaten = Column(Integer, nullable=False, default=0)
        eaten_at = Column(String)

    class ApiUsage(Base):
        __tablename__ = "v2_api_usage"
        user_id = Column(Integer, ForeignKey("v2_users.id", ondelete="CASCADE"), primary_key=True)
        usage_date = Column(String, primary_key=True)
        call_count = Column(Integer, nullable=False, default=0)
        image_count = Column(Integer, nullable=False, default=0)

    class MonthlyFeatured(Base):
        __tablename__ = "v2_monthly_featured"
        id = Column(Integer, primary_key=True)
        target_month = Column(String, nullable=False, unique=True)
        master_recipe_id = Column(
            String, ForeignKey("v2_master_recipes.id", ondelete="RESTRICT"), nullable=False
        )
        admin_comment = Column(Text, nullable=False, default="")
        created_at = Column(String, nullable=False)

    class RecipeMbtiStamp(Base):
        __tablename__ = "v2_recipe_mbti_stamps"
        __table_args__ = (UniqueConstraint("recipe_id", "user_id", "stamp_type"),)
        id = Column(Integer, primary_key=True)
        recipe_id = Column(String, nullable=False)
        user_id = Column(Integer, ForeignKey("v2_users.id", ondelete="CASCADE"), nullable=False)
        mbti_type = Column(String, nullable=False, default="")
        stamp_type = Column(String, nullable=False, default="")
        created_at = Column(String, nullable=False)

    class UserStats(Base):
        __tablename__ = "v2_user_stats"
        user_id = Column(Integer, ForeignKey("v2_users.id", ondelete="CASCADE"), primary_key=True)
        cook_badge_count = Column(Integer, nullable=False, default=0)
        nutrition_badge_count = Column(Integer, nullable=False, default=0)
        food_waste_g = Column(Float, nullable=False, default=0)
        saved_yen = Column(Integer, nullable=False, default=0)
        updated_at = Column(String, nullable=False)

    class UserAchievements(Base):
        __tablename__ = "v2_user_achievements"
        user_id = Column(Integer, ForeignKey("v2_users.id", ondelete="CASCADE"), primary_key=True)
        used_up_g = Column(Float, nullable=False, default=0)
        used_up_yen = Column(Integer, nullable=False, default=0)
        food_waste_saved_g = Column(Float, nullable=False, default=0)
        food_waste_saved_yen = Column(Integer, nullable=False, default=0)
        updated_at = Column(String, nullable=False)

    class DailyNutritionLog(Base):
        __tablename__ = "v2_daily_nutrition_logs"
        user_id = Column(Integer, ForeignKey("v2_users.id", ondelete="CASCADE"), primary_key=True)
        log_date = Column(String, primary_key=True)
        calories = Column(Float, nullable=False, default=0)
        protein_g = Column(Float, nullable=False, default=0)
        fat_g = Column(Float, nullable=False, default=0)
        carbohydrate_g = Column(Float, nullable=False, default=0)
        meal_count = Column(Integer, nullable=False, default=0)
        updated_at = Column(String, nullable=False)

    class AuthToken(Base):
        __tablename__ = "v2_auth_tokens"
        token = Column(String, primary_key=True)
        user_id = Column(Integer, ForeignKey("v2_users.id", ondelete="CASCADE"), nullable=False)
        created_at = Column(String, nullable=False)
        expires_at = Column(String, nullable=False)
        user = relationship("User", back_populates="auth_tokens")

    class PasswordReset(Base):
        __tablename__ = "v2_password_resets"
        token = Column(String, primary_key=True)
        user_id = Column(Integer, ForeignKey("v2_users.id", ondelete="CASCADE"), nullable=False)
        email = Column(String, nullable=False, default="")
        created_at = Column(String, nullable=False)
        expires_at = Column(String, nullable=False)
        used_at = Column(String)

    class PreparedMeal(Base):
        __tablename__ = "v2_prepared_meals"
        id = Column(Integer, primary_key=True)
        group_id = Column(Integer, ForeignKey("v2_groups.id", ondelete="CASCADE"), nullable=False)
        user_id = Column(Integer, ForeignKey("v2_users.id", ondelete="SET NULL"))
        recipe_name = Column(String, nullable=False)
        master_recipe_id = Column(String, ForeignKey("v2_master_recipes.id", ondelete="SET NULL"))
        saved_recipe_id = Column(Integer, ForeignKey("v2_saved_recipes.id", ondelete="SET NULL"))
        servings_total = Column(Float, nullable=False, default=4)
        servings_left = Column(Float, nullable=False, default=4)
        unit = Column(String, nullable=False, default="食分")
        calories_per_serving = Column(Float, nullable=False, default=0)
        protein_g = Column(Float, nullable=False, default=0)
        fat_g = Column(Float, nullable=False, default=0)
        carbohydrate_g = Column(Float, nullable=False, default=0)
        source = Column(String, nullable=False, default="meal_prep")
        notes = Column(String, nullable=False, default="")
        has_stock = Column(Integer, nullable=False, default=1)
        created_at = Column(String, nullable=False)
        updated_at = Column(String, nullable=False)

    return Base, {
        "SchemaMeta": SchemaMeta,
        "User": User,
        "Group": Group,
        "GroupMember": GroupMember,
        "UserProfile": UserProfile,
        "HouseholdNg": HouseholdNg,
        "HouseholdCustom": HouseholdCustom,
        "HouseholdSettings": HouseholdSettings,
        "Ingredient": Ingredient,
        "IngredientAlias": IngredientAlias,
        "OwnedSeasoning": OwnedSeasoning,
        "Inventory": Inventory,
        "InventoryLot": InventoryLot,
        "ShoppingList": ShoppingList,
        "ShoppingItem": ShoppingItem,
        "Purchase": Purchase,
        "MasterRecipe": MasterRecipe,
        "MasterRecipeIngredient": MasterRecipeIngredient,
        "MasterRecipeStep": MasterRecipeStep,
        "MasterRecipeNutrient": MasterRecipeNutrient,
        "UserMasterFavorite": UserMasterFavorite,
        "SavedRecipe": SavedRecipe,
        "SavedRecipeDish": SavedRecipeDish,
        "SavedRecipeIngredient": SavedRecipeIngredient,
        "SavedRecipeStep": SavedRecipeStep,
        "CookingLog": CookingLog,
        "MealEater": MealEater,
        "CookingLogIngredient": CookingLogIngredient,
        "NutritionLog": NutritionLog,
        "RecipeFeedback": RecipeFeedback,
        "TasteProfile": TasteProfile,
        "FoodMbti": FoodMbti,
        "MealPlan": MealPlan,
        "MealPlanDay": MealPlanDay,
        "MealPlanSlot": MealPlanSlot,
        "ApiUsage": ApiUsage,
        "MonthlyFeatured": MonthlyFeatured,
        "FeedbackStamp": FeedbackStamp,
        "FeedbackQuickComment": FeedbackQuickComment,
        "RecipeMbtiStamp": RecipeMbtiStamp,
        "UserStats": UserStats,
        "UserAchievements": UserAchievements,
        "DailyNutritionLog": DailyNutritionLog,
        "AuthToken": AuthToken,
        "PasswordReset": PasswordReset,
        "PreparedMeal": PreparedMeal,
    }


def _remove_v2_files(db_path):
    for suffix in ("", "-wal", "-shm"):
        path = db_path + suffix
        if os.path.isfile(path):
            os.remove(path)


def _print_schema(conn):
    print("テーブル構成:")
    for name in list_v2_tables(conn):
        cols = conn.execute(f"PRAGMA table_info({name})").fetchall()
        fks = conn.execute(f"PRAGMA foreign_key_list({name})").fetchall()
        col_bits = ", ".join(f"{row[1]} {row[2]}" for row in cols)
        print(f"  - {name} ({len(cols)}列): {col_bits}")
        for fk in fks:
            print(f"      FK {fk[3]} -> {fk[2]}.{fk[4]} ON DELETE {fk[6]}")


if __name__ == "__main__":
    db_path = default_db_path()
    print("Smart Kitchen v2 スキーマ初期化")
    print(f"  出力ファイル: {db_path}")
    print("  現行 inventory.db には接続しません。")
    _remove_v2_files(db_path)
    created = init_v2_db(db_path)
    report = verify_v2_schema(created, with_smoke=True)
    with connect_v2(created) as conn:
        _print_schema(conn)
        n_tables = len(report["tables"])
        print(f"\n作成テーブル数: {n_tables} / 期待 {len(EXPECTED_V2_TABLES)}")
        print(f"schema version: {SCHEMA_VERSION}")
        print(f"foreign_keys: {conn.execute('PRAGMA foreign_keys').fetchone()[0]}")
        print(f"journal_mode: {conn.execute('PRAGMA journal_mode').fetchone()[0]}")
    for note in report["notes"]:
        print("  note:", note)
    try:
        Base, models = build_sqlalchemy_models()
        print(f"SQLAlchemy モデル: {len(models)} クラスを定義済み（任意依存）")
        del Base
    except ImportError as exc:
        print("SQLAlchemy は未インストールのためモデル定義はスキップ（sqlite3 のみで検証済み）")
        print(" ", exc)
    if not report["ok"]:
        print("失敗:")
        for err in report["errors"]:
            print("  -", err)
        sys.exit(1)
    print("\nOK: smart_kitchen_v2.db のテーブル構成を生成・検証しました。")
