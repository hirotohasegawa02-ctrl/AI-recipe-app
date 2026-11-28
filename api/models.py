# -*- coding: utf-8 -*-
"""Flutter / FastAPI 用の確定スキーマ。

inventory.db（Streamlit 本番）には接続しない。
調理タイマー用の列・JSON キーは持たない。
"""
from __future__ import annotations

SCHEMA_VERSION = 4
IDEMPOTENCY_TTL_HOURS = 24
SCHEMA_KEY = "schema_version"

ORIGIN_UNSET = ""
ORIGIN_DOMESTIC = "国産"
ORIGIN_IMPORT = "外国産"
ORIGIN_CHOICES = (ORIGIN_UNSET, ORIGIN_DOMESTIC, ORIGIN_IMPORT)
PRICE_ORIGINS = (ORIGIN_DOMESTIC, ORIGIN_IMPORT)

WASH_LEVEL_FEW = 1
WASH_LEVEL_NORMAL = 2
WASH_LEVEL_MANY = 3
WASH_LEVELS = (WASH_LEVEL_FEW, WASH_LEVEL_NORMAL, WASH_LEVEL_MANY)

DIFFICULTY_CHOICES = ("", "簡単", "普通", "難しい")
RECIPE_SOURCES = ("master", "ai", "history", "featured", "prepared", "calendar")
RECIPE_ROLES = ("main", "side", "staple", "soup", "dessert", "set")
GROUP_ROLES = ("admin", "member")
HOUSEHOLD_CUSTOM_CODES = (
    "reduce_salt",
    "high_protein",
    "low_carb",
    "kids_mild",
)
HOUSEHOLD_CUSTOM_LABELS = {
    "reduce_salt": "減塩意識（塩分控えめ）",
    "high_protein": "筋トレ・高タンパク",
    "low_carb": "糖質オフ（ロカボ）",
    "kids_mild": "子供向け（マイルド）",
}
STAPLE_SEASONINGS = (
    "塩",
    "砂糖",
    "しょうゆ",
    "みりん",
    "料理酒",
    "酢",
    "油",
    "こしょう",
    "サラダ油",
    "オリーブオイル",
)
INVITE_EXPIRE_DAYS = 7
UNIT_PRICE_BAND = 0.15

COOKED_WHITE_RICE_PER_100G = {
    "calories": 168.0,
    "protein_g": 2.5,
    "fat_g": 0.3,
    "carbohydrate_g": 37.1,
    "fiber_g": 0.3,
    "salt_g": 0.0,
}

TIMER_JSON_KEYS = frozenset(
    {
        "timer",
        "timers",
        "timer_sec",
        "timer_seconds",
        "step_timer",
        "step_timers",
        "cook_timer",
        "cooking_timer",
        "timer_end_ts",
        "timer_total_sec",
        "timer_label",
    }
)

TABLES = (
    """
    CREATE TABLE IF NOT EXISTS schema_meta (
        schema_key TEXT PRIMARY KEY,
        schema_value TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT NOT NULL COLLATE NOCASE UNIQUE,
        device_id TEXT NOT NULL DEFAULT '',
        passcode_salt TEXT NOT NULL DEFAULT '',
        passcode_hash TEXT NOT NULL DEFAULT '',
        is_anonymous INTEGER NOT NULL DEFAULT 1 CHECK (is_anonymous IN (0, 1)),
        email TEXT NOT NULL DEFAULT '',
        nickname TEXT NOT NULL DEFAULT '',
        display_name TEXT NOT NULL DEFAULT '',
        image_url TEXT NOT NULL DEFAULT '',
        family_group_id INTEGER,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (family_group_id) REFERENCES groups(id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS groups (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL DEFAULT '',
        is_personal INTEGER NOT NULL DEFAULT 1 CHECK (is_personal IN (0, 1)),
        is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS group_members (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        group_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        role TEXT NOT NULL DEFAULT 'member' CHECK (role IN ('admin', 'member')),
        joined_at TEXT NOT NULL,
        UNIQUE (group_id, user_id),
        FOREIGN KEY (group_id) REFERENCES groups(id) ON DELETE CASCADE,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS group_invites (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        group_id INTEGER NOT NULL,
        token TEXT NOT NULL UNIQUE,
        invited_by_user_id INTEGER,
        expires_at TEXT NOT NULL,
        revoked INTEGER NOT NULL DEFAULT 0 CHECK (revoked IN (0, 1)),
        created_at TEXT NOT NULL,
        FOREIGN KEY (group_id) REFERENCES groups(id) ON DELETE CASCADE,
        FOREIGN KEY (invited_by_user_id) REFERENCES users(id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS user_profiles (
        user_id INTEGER PRIMARY KEY,
        gender TEXT NOT NULL DEFAULT '',
        age_group TEXT NOT NULL DEFAULT '',
        activity_level TEXT NOT NULL DEFAULT '',
        cooking_skill TEXT NOT NULL DEFAULT '普通',
        daily_calorie_limit INTEGER,
        monthly_food_budget INTEGER NOT NULL DEFAULT 20000,
        default_servings INTEGER NOT NULL DEFAULT 2,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS household_settings (
        group_id INTEGER PRIMARY KEY,
        reduce_salt INTEGER NOT NULL DEFAULT 0 CHECK (reduce_salt IN (0, 1)),
        high_protein INTEGER NOT NULL DEFAULT 0 CHECK (high_protein IN (0, 1)),
        low_carb INTEGER NOT NULL DEFAULT 0 CHECK (low_carb IN (0, 1)),
        kids_mild INTEGER NOT NULL DEFAULT 0 CHECK (kids_mild IN (0, 1)),
        notes TEXT NOT NULL DEFAULT '',
        updated_at TEXT NOT NULL,
        FOREIGN KEY (group_id) REFERENCES groups(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS household_ng (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        group_id INTEGER NOT NULL,
        allergen_code TEXT NOT NULL,
        created_at TEXT NOT NULL,
        UNIQUE (group_id, allergen_code),
        FOREIGN KEY (group_id) REFERENCES groups(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS owned_seasonings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        group_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        UNIQUE (group_id, name),
        FOREIGN KEY (group_id) REFERENCES groups(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS inventory_lots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        group_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        quantity REAL NOT NULL DEFAULT 0,
        unit TEXT NOT NULL DEFAULT '',
        category TEXT NOT NULL DEFAULT '',
        expiry_date TEXT NOT NULL DEFAULT '',
        origin TEXT NOT NULL DEFAULT '' CHECK (origin IN ('', '国産', '外国産')),
        unit_price REAL,
        purchase_price INTEGER NOT NULL DEFAULT 0,
        has_stock INTEGER NOT NULL DEFAULT 1 CHECK (has_stock IN (0, 1)),
        is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
        created_at TEXT NOT NULL,
        FOREIGN KEY (group_id) REFERENCES groups(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS shopping_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        group_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        quantity REAL,
        unit TEXT NOT NULL DEFAULT '',
        aisle TEXT NOT NULL DEFAULT '',
        added_reason TEXT NOT NULL DEFAULT '',
        is_bought INTEGER NOT NULL DEFAULT 0 CHECK (is_bought IN (0, 1)),
        is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
        created_at TEXT NOT NULL,
        FOREIGN KEY (group_id) REFERENCES groups(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS purchases (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        group_id INTEGER NOT NULL,
        user_id INTEGER,
        name TEXT NOT NULL,
        quantity REAL,
        unit TEXT NOT NULL DEFAULT '',
        price INTEGER NOT NULL DEFAULT 0,
        unit_price REAL,
        origin TEXT NOT NULL DEFAULT '' CHECK (origin IN ('', '国産', '外国産')),
        image_url TEXT NOT NULL DEFAULT '',
        purchased_at TEXT NOT NULL,
        FOREIGN KEY (group_id) REFERENCES groups(id) ON DELETE CASCADE,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS recipes (
        id TEXT PRIMARY KEY,
        source TEXT NOT NULL DEFAULT 'master',
        owner_user_id INTEGER,
        owner_group_id INTEGER,
        name TEXT NOT NULL,
        genre TEXT NOT NULL DEFAULT '',
        role TEXT NOT NULL DEFAULT 'main',
        difficulty TEXT NOT NULL DEFAULT '' CHECK (difficulty IN ('', '簡単', '普通', '難しい')),
        wash_level INTEGER NOT NULL DEFAULT 2 CHECK (wash_level IN (1, 2, 3)),
        cooking_minutes INTEGER,
        servings INTEGER NOT NULL DEFAULT 2,
        calories INTEGER NOT NULL DEFAULT 0,
        protein_g REAL NOT NULL DEFAULT 0,
        fat_g REAL NOT NULL DEFAULT 0,
        carbohydrate_g REAL NOT NULL DEFAULT 0,
        fiber_g REAL NOT NULL DEFAULT 0,
        salt_g REAL NOT NULL DEFAULT 0,
        included_nutrients_json TEXT NOT NULL DEFAULT '[]',
        missing_nutrients_json TEXT NOT NULL DEFAULT '[]',
        point TEXT NOT NULL DEFAULT '',
        image_path TEXT NOT NULL DEFAULT '',
        image_url TEXT NOT NULL DEFAULT '',
        is_favorite INTEGER NOT NULL DEFAULT 0 CHECK (is_favorite IN (0, 1)),
        search_keywords TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        FOREIGN KEY (owner_user_id) REFERENCES users(id) ON DELETE SET NULL,
        FOREIGN KEY (owner_group_id) REFERENCES groups(id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS recipe_ingredients (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        recipe_id TEXT NOT NULL,
        name TEXT NOT NULL,
        quantity REAL,
        unit TEXT NOT NULL DEFAULT '',
        display_amount TEXT NOT NULL DEFAULT '',
        is_seasoning INTEGER NOT NULL DEFAULT 0 CHECK (is_seasoning IN (0, 1)),
        is_required INTEGER NOT NULL DEFAULT 1 CHECK (is_required IN (0, 1)),
        sort_order INTEGER NOT NULL DEFAULT 0,
        FOREIGN KEY (recipe_id) REFERENCES recipes(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS recipe_steps (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        recipe_id TEXT NOT NULL,
        step_no INTEGER NOT NULL,
        instruction TEXT NOT NULL,
        UNIQUE (recipe_id, step_no),
        FOREIGN KEY (recipe_id) REFERENCES recipes(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cooking_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        cooked_by_user_id INTEGER,
        group_id INTEGER,
        recipe_id TEXT,
        recipe_name TEXT NOT NULL,
        cooked_at TEXT NOT NULL,
        slot TEXT NOT NULL DEFAULT '',
        source TEXT NOT NULL DEFAULT '',
        calories REAL NOT NULL DEFAULT 0,
        protein_g REAL NOT NULL DEFAULT 0,
        fat_g REAL NOT NULL DEFAULT 0,
        carbohydrate_g REAL NOT NULL DEFAULT 0,
        fiber_g REAL NOT NULL DEFAULT 0,
        salt_g REAL NOT NULL DEFAULT 0,
        implied_staple_json TEXT NOT NULL DEFAULT '',
        difficulty TEXT NOT NULL DEFAULT '',
        stamp TEXT NOT NULL DEFAULT '',
        quick_comment TEXT NOT NULL DEFAULT '',
        memo TEXT NOT NULL DEFAULT '',
        rating INTEGER NOT NULL DEFAULT 0,
        portion TEXT NOT NULL DEFAULT '',
        taste_intensity TEXT NOT NULL DEFAULT '',
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL,
        FOREIGN KEY (cooked_by_user_id) REFERENCES users(id) ON DELETE SET NULL,
        FOREIGN KEY (group_id) REFERENCES groups(id) ON DELETE SET NULL,
        FOREIGN KEY (recipe_id) REFERENCES recipes(id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS meal_eaters (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        cooking_log_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        created_at TEXT NOT NULL,
        UNIQUE (cooking_log_id, user_id),
        FOREIGN KEY (cooking_log_id) REFERENCES cooking_logs(id) ON DELETE CASCADE,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cooking_log_ingredients (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        cooking_log_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        quantity REAL,
        unit TEXT NOT NULL DEFAULT '',
        FOREIGN KEY (cooking_log_id) REFERENCES cooking_logs(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS nutrition_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        cooking_log_id INTEGER,
        log_date TEXT NOT NULL,
        recipe_name TEXT NOT NULL DEFAULT '',
        slot TEXT NOT NULL DEFAULT '',
        calories REAL NOT NULL DEFAULT 0,
        protein_g REAL NOT NULL DEFAULT 0,
        fat_g REAL NOT NULL DEFAULT 0,
        carbohydrate_g REAL NOT NULL DEFAULT 0,
        fiber_g REAL NOT NULL DEFAULT 0,
        salt_g REAL NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
        FOREIGN KEY (cooking_log_id) REFERENCES cooking_logs(id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS recipe_feedback (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        recipe_id TEXT,
        recipe_name TEXT NOT NULL,
        portion TEXT NOT NULL DEFAULT '',
        taste_intensity TEXT NOT NULL DEFAULT '',
        rating INTEGER NOT NULL DEFAULT 3,
        difficulty TEXT NOT NULL DEFAULT '',
        comment TEXT NOT NULL DEFAULT '',
        cooking_log_id INTEGER,
        created_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS taste_profiles (
        user_id INTEGER PRIMARY KEY,
        salt_scale REAL NOT NULL DEFAULT 1.0,
        sweet_scale REAL NOT NULL DEFAULT 1.0,
        learned INTEGER NOT NULL DEFAULT 0,
        confirmations INTEGER NOT NULL DEFAULT 0,
        source_label TEXT NOT NULL DEFAULT '',
        updated_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS food_mbti (
        user_id INTEGER PRIMARY KEY,
        type_code TEXT NOT NULL DEFAULT '',
        sample_count INTEGER NOT NULL DEFAULT 0,
        payload_json TEXT NOT NULL DEFAULT '{}',
        updated_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS prepared_meals (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        group_id INTEGER NOT NULL,
        recipe_id TEXT,
        recipe_name TEXT NOT NULL,
        servings_total REAL NOT NULL DEFAULT 4,
        servings_left REAL NOT NULL DEFAULT 4,
        calories_per_serving REAL NOT NULL DEFAULT 0,
        protein_g REAL NOT NULL DEFAULT 0,
        fat_g REAL NOT NULL DEFAULT 0,
        carbohydrate_g REAL NOT NULL DEFAULT 0,
        has_stock INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (group_id) REFERENCES groups(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS meal_plans (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        group_id INTEGER NOT NULL,
        start_date TEXT NOT NULL,
        days INTEGER NOT NULL DEFAULT 5,
        created_at TEXT NOT NULL,
        FOREIGN KEY (group_id) REFERENCES groups(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS meal_plan_slots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        plan_id INTEGER NOT NULL,
        day_date TEXT NOT NULL,
        slot TEXT NOT NULL,
        recipe_id TEXT,
        recipe_name TEXT NOT NULL DEFAULT '',
        eaten INTEGER NOT NULL DEFAULT 0,
        estimated_cost INTEGER NOT NULL DEFAULT 0,
        genre TEXT NOT NULL DEFAULT '',
        mood TEXT NOT NULL DEFAULT '',
        free_request TEXT NOT NULL DEFAULT '',
        FOREIGN KEY (plan_id) REFERENCES meal_plans(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS user_stats (
        user_id INTEGER PRIMARY KEY,
        cook_badge_count INTEGER NOT NULL DEFAULT 0,
        nutrition_badge_count INTEGER NOT NULL DEFAULT 0,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS auth_tokens (
        token TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL,
        expires_at TEXT NOT NULL,
        created_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS monthly_featured (
        target_month TEXT PRIMARY KEY,
        recipe_id TEXT NOT NULL,
        admin_comment TEXT NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cutting_terms (
        term TEXT PRIMARY KEY,
        explanation TEXT NOT NULL DEFAULT '',
        guide_image_url TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS user_devices (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        fcm_token TEXT NOT NULL,
        platform TEXT NOT NULL DEFAULT '',
        device_name TEXT NOT NULL DEFAULT '',
        is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
        last_seen_at TEXT NOT NULL,
        created_at TEXT NOT NULL,
        UNIQUE (user_id, fcm_token),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS idempotency_keys (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        endpoint TEXT NOT NULL,
        key TEXT NOT NULL,
        fingerprint TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'in_progress' CHECK (status IN ('in_progress', 'completed', 'failed')),
        response_json TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        UNIQUE (user_id, endpoint, key),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )
    """,
)

INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_users_family_group ON users(family_group_id)",
    "CREATE INDEX IF NOT EXISTS idx_users_device ON users(device_id)",
    "CREATE INDEX IF NOT EXISTS idx_members_user ON group_members(user_id, group_id)",
    "CREATE INDEX IF NOT EXISTS idx_invites_token ON group_invites(token)",
    "CREATE INDEX IF NOT EXISTS idx_lots_group ON inventory_lots(group_id, is_active, name)",
    "CREATE INDEX IF NOT EXISTS idx_purchases_group ON purchases(group_id, name, origin)",
    "CREATE INDEX IF NOT EXISTS idx_recipes_source ON recipes(source, name)",
    "CREATE INDEX IF NOT EXISTS idx_recipes_keywords ON recipes(search_keywords)",
    "CREATE INDEX IF NOT EXISTS idx_cook_logs_user ON cooking_logs(user_id, cooked_at)",
    "CREATE INDEX IF NOT EXISTS idx_nutrition_user_date ON nutrition_logs(user_id, log_date)",
    "CREATE INDEX IF NOT EXISTS idx_user_devices_token ON user_devices(fcm_token)",
    "CREATE INDEX IF NOT EXISTS idx_idempotency_lookup ON idempotency_keys(user_id, endpoint, key)",
    "CREATE INDEX IF NOT EXISTS idx_idempotency_expires ON idempotency_keys(expires_at)",
    "CREATE INDEX IF NOT EXISTS idx_purchases_group_time ON purchases(group_id, purchased_at)",
)


def normalize_origin(value) -> str:
    text = str(value or "").strip()
    if text in (ORIGIN_DOMESTIC, ORIGIN_IMPORT):
        return text
    return ORIGIN_UNSET


def origin_usable_for_unit_price(value) -> bool:
    """未設定（産地不明）は単価平均から必ず除外する。"""
    return normalize_origin(value) in PRICE_ORIGINS


def strip_timer_fields(payload):
    """レシピJSONから調理タイマー用キーを除去する。"""
    if isinstance(payload, list):
        return [strip_timer_fields(item) for item in payload]
    if not isinstance(payload, dict):
        return payload
    out = {}
    for key, value in payload.items():
        if str(key).strip().lower() in TIMER_JSON_KEYS:
            continue
        out[key] = strip_timer_fields(value)
    return out


def _table_columns(conn, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _add_column_if_missing(conn, table: str, column: str, ddl: str) -> None:
    if column not in _table_columns(conn, table):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {ddl}")


def migrate_schema(conn) -> None:
    """既存 DB へ image_url / 表示名 / 枠別カレンダー設定を足す。BLOB 列は作らない。"""
    _add_column_if_missing(conn, "users", "image_url", "image_url TEXT NOT NULL DEFAULT ''")
    _add_column_if_missing(conn, "users", "display_name", "display_name TEXT NOT NULL DEFAULT ''")
    _add_column_if_missing(conn, "recipes", "image_url", "image_url TEXT NOT NULL DEFAULT ''")
    _add_column_if_missing(conn, "purchases", "image_url", "image_url TEXT NOT NULL DEFAULT ''")
    _add_column_if_missing(conn, "meal_plan_slots", "genre", "genre TEXT NOT NULL DEFAULT ''")
    _add_column_if_missing(conn, "meal_plan_slots", "mood", "mood TEXT NOT NULL DEFAULT ''")
    _add_column_if_missing(conn, "meal_plan_slots", "free_request", "free_request TEXT NOT NULL DEFAULT ''")
    _add_column_if_missing(conn, "recipes", "search_keywords", "search_keywords TEXT NOT NULL DEFAULT ''")
    _add_column_if_missing(conn, "cooking_logs", "rating", "rating INTEGER NOT NULL DEFAULT 0")
    _add_column_if_missing(conn, "cooking_logs", "portion", "portion TEXT NOT NULL DEFAULT ''")
    _add_column_if_missing(conn, "cooking_logs", "taste_intensity", "taste_intensity TEXT NOT NULL DEFAULT ''")
    if "image_path" in _table_columns(conn, "recipes") and "image_url" in _table_columns(conn, "recipes"):
        conn.execute(
            "UPDATE recipes SET image_url = image_path "
            "WHERE (image_url IS NULL OR image_url = '') AND image_path IS NOT NULL AND image_path != ''"
        )
    user_cols = _table_columns(conn, "users")
    if "display_name" in user_cols:
        conn.execute(
            "UPDATE users SET display_name = CASE "
            "WHEN display_name IS NOT NULL AND display_name != '' THEN display_name "
            "WHEN nickname IS NOT NULL AND nickname != '' THEN nickname "
            "ELSE username END "
            "WHERE display_name IS NULL OR display_name = ''"
        )
    log_cols = _table_columns(conn, "cooking_logs")
    if "memo" in log_cols and "quick_comment" in log_cols:
        conn.execute(
            "UPDATE cooking_logs SET memo = quick_comment "
            "WHERE (memo IS NULL OR memo = '') AND quick_comment IS NOT NULL AND quick_comment != ''"
        )


def init_schema(conn) -> None:
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    for ddl in TABLES:
        conn.execute(ddl)
    migrate_schema(conn)
    for ddl in INDEXES:
        conn.execute(ddl)
    conn.execute(
        "INSERT INTO schema_meta (schema_key, schema_value) VALUES (?, ?) "
        "ON CONFLICT(schema_key) DO UPDATE SET schema_value = excluded.schema_value",
        (SCHEMA_KEY, str(SCHEMA_VERSION)),
    )
    try:
        from .services.cutting import seed_cutting_terms

        seed_cutting_terms(conn)
    except Exception:
        pass


from sqlalchemy import Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """履歴ページネーションとデバイス／冪等キー用の ORM 定義。"""


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String)
    display_name: Mapped[str] = mapped_column(String, default="")
    image_url: Mapped[str] = mapped_column(String, default="")
    family_group_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class UserDevice(Base):
    __tablename__ = "user_devices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    fcm_token: Mapped[str] = mapped_column(String)
    platform: Mapped[str] = mapped_column(String, default="")
    device_name: Mapped[str] = mapped_column(String, default="")
    is_active: Mapped[int] = mapped_column(Integer, default=1)
    last_seen_at: Mapped[str] = mapped_column(String)
    created_at: Mapped[str] = mapped_column(String)


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    endpoint: Mapped[str] = mapped_column(String)
    key: Mapped[str] = mapped_column(String)
    fingerprint: Mapped[str] = mapped_column(String, default="")
    status: Mapped[str] = mapped_column(String, default="in_progress")
    response_json: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[str] = mapped_column(String)
    expires_at: Mapped[str] = mapped_column(String)


class RecipeRow(Base):
    __tablename__ = "recipes"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String)
    image_url: Mapped[str] = mapped_column(String, default="")
    image_path: Mapped[str] = mapped_column(String, default="")
    search_keywords: Mapped[str] = mapped_column(String, default="")


class CookingLog(Base):
    __tablename__ = "cooking_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cooked_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    group_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    recipe_id: Mapped[str | None] = mapped_column(String, nullable=True)
    recipe_name: Mapped[str] = mapped_column(String)
    cooked_at: Mapped[str] = mapped_column(String)
    slot: Mapped[str] = mapped_column(String, default="")
    source: Mapped[str] = mapped_column(String, default="")
    calories: Mapped[float] = mapped_column(Float, default=0)
    protein_g: Mapped[float] = mapped_column(Float, default=0)
    fat_g: Mapped[float] = mapped_column(Float, default=0)
    carbohydrate_g: Mapped[float] = mapped_column(Float, default=0)
    memo: Mapped[str] = mapped_column(String, default="")
    difficulty: Mapped[str] = mapped_column(String, default="")
    rating: Mapped[int] = mapped_column(Integer, default=0)
    portion: Mapped[str] = mapped_column(String, default="")
    taste_intensity: Mapped[str] = mapped_column(String, default="")


class Purchase(Base):
    __tablename__ = "purchases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    group_id: Mapped[int] = mapped_column(Integer)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    name: Mapped[str] = mapped_column(String)
    quantity: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit: Mapped[str] = mapped_column(String, default="")
    price: Mapped[int] = mapped_column(Integer, default=0)
    unit_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    origin: Mapped[str] = mapped_column(String, default="")
    image_url: Mapped[str] = mapped_column(String, default="")
    purchased_at: Mapped[str] = mapped_column(String)
