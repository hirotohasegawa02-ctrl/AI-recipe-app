# -*- coding: utf-8 -*-
"""Gemini API 呼び出し、プロンプト組み立て、レシート/一括解析、レシピ生成。"""
from __future__ import annotations

import base64
import json
import os
import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from io import BytesIO

import pandas as pd
import streamlit as st
from google import genai
from google.genai import types
from PIL import Image, ImageOps

from database import (
    BASIC_SEASONING_OPTIONS,
    CATEGORY_LIST,
    DEFAULT_OWNED_SEASONINGS,
    ApiQuotaExceeded,
    _ingredient_names_from_recipe,
    _normalize_shopping_name,
    apply_inventory_missing,
    consume_api_quota,
    estimate_ingredient_price,
    get_current_user_id,
    get_inventory,
    get_recent_cooking_history,
    is_owned_seasoning,
    parse_price,
    parse_shopping_ingredient_entry,
    apply_origin_to_parsed_item,
    reset_owned_seasonings_override,
    sanitize_recipe_amounts,
    set_owned_seasonings_override,
)

MODEL_NAME = "gemini-3.6-flash"
IMAGE_MODEL_CANDIDATES = (
    "gemini-3.1-flash-image",
    "gemini-2.5-flash-image",
)
REALISTIC_WATERCOLOR_STYLE = (
    "warm hand-drawn watercolor food illustration, soft paper texture, "
    "gentle brush strokes, cozy cookbook sketch, plated dish on a plain cream background, "
    "not a photograph, not photorealistic, not 3D render, not anime, "
    "no text, no watermark, no logo"
)
GEMINI_API_KEY_NAME = "GEMINI_API_KEY"
LEFTOVER_ARRANGE_PROMPT_VERSION = 4
MEAL_HARMONY_PROMPT_VERSION = 1
CALENDAR_REVISE_PROMPT_VERSION = 1
CALENDAR_REVISION_FAIL_MSG = (
    "リクエストの処理に失敗しました。もう一度お試しください。"
)
LEFTOVER_BASIC_SEASONINGS = tuple(
    dict.fromkeys(
        list(DEFAULT_OWNED_SEASONINGS)
        + list(BASIC_SEASONING_OPTIONS)
        + [
            "醤油",
            "胡椒",
            "こしょう",
            "塩こしょう",
            "酒",
            "料理酒",
            "油",
            "サラダ油",
            "ごま油",
            "マヨネーズ",
            "味噌",
            "酢",
        ]
    )
)
GEMINI_KEY_MISSING_MSG = (
    "Gemini API Key が未設定です。"
    "Streamlit Secrets または環境変数 `GEMINI_API_KEY` を設定するか、サイドバーから入力してください。"
)
AI_SPINNER_DEFAULT = "AIが処理中です..."
AI_GENERIC_ERROR = (
    "AIの応答処理で一時的なエラーが発生しました。時間をおいて再度お試しください。"
)
AI_IMAGE_MAX_SIDE = 1024
_DOTENV_LOADED = False
_AI_SPINNER_DEPTH = 0


class GeminiCallError(RuntimeError):
    """Gemini 呼び出し失敗。ユーザーには生の例外文を出さない。"""


def _load_local_dotenv():
    """プロジェクト直下の `.env` を os.environ に取り込む（既存の環境変数は上書きしない）。"""
    global _DOTENV_LOADED
    if _DOTENV_LOADED:
        return
    _DOTENV_LOADED = True
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not os.path.isfile(path):
        return
    try:
        with open(path, encoding="utf-8-sig") as handle:
            for raw in handle:
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                if line.lower().startswith("export "):
                    line = line[7:].strip()
                key, _, val = line.partition("=")
                key = key.strip()
                val = val.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = val
    except OSError:
        pass


def _session_get(key, default=None):
    """Streamlit の session_state。スクリプト外（FastAPI 等）では default。"""
    try:
        return st.session_state.get(key, default)
    except Exception:
        return default


def _ui_warning(message):
    try:
        st.warning(message)
    except Exception:
        pass


def _gemini_key_from_toml_file():
    path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), ".streamlit", "secrets.toml"
    )
    if not os.path.isfile(path):
        return ""
    try:
        import tomllib

        with open(path, "rb") as handle:
            data = tomllib.load(handle)
        return str(data.get(GEMINI_API_KEY_NAME) or "").strip()
    except Exception:
        return ""


def _gemini_key_from_secrets():
    try:
        secrets = st.secrets
        if GEMINI_API_KEY_NAME in secrets:
            return str(secrets[GEMINI_API_KEY_NAME] or "").strip()
    except Exception:
        return ""
    return ""


def get_configured_gemini_key():
    """Secrets → secrets.toml → 環境変数の順でキーを返す。どちらも無ければ空文字と none。"""
    _load_local_dotenv()
    secret_key = _gemini_key_from_secrets() or _gemini_key_from_toml_file()
    if secret_key:
        return secret_key, "secrets"
    env_key = (os.environ.get(GEMINI_API_KEY_NAME) or "").strip()
    if env_key:
        return env_key, "env"
    return "", "none"


def get_gemini_api_key(manual_key=""):
    """APIキー取得: Streamlit Secrets → 環境変数 → 手動入力。"""
    configured, _source = get_configured_gemini_key()
    if configured:
        return configured
    manual = str(manual_key or "").strip()
    if manual:
        return manual
    return str(_session_get("gemini_key") or "").strip()


@contextmanager
def ai_spinner(message=None):
    """Gemini呼び出し用スピナー。入れ子では内側を出さず、二重表示を避ける。"""
    global _AI_SPINNER_DEPTH
    text = (message or AI_SPINNER_DEFAULT).strip() or AI_SPINNER_DEFAULT
    _AI_SPINNER_DEPTH += 1
    try:
        if _AI_SPINNER_DEPTH == 1:
            try:
                with st.spinner(text):
                    yield
                return
            except Exception:
                yield
                return
        yield
    finally:
        _AI_SPINNER_DEPTH -= 1


def extract_generated_image_bytes(response):
    """generate_content の応答から画像バイトを取り出す。"""
    candidates = getattr(response, "candidates", None) or []
    for cand in candidates:
        content = getattr(cand, "content", None)
        parts = getattr(content, "parts", None) or []
        for part in parts:
            raw = _part_image_bytes(part)
            if raw:
                return raw
    return b""


def _part_image_bytes(part):
    if part is None:
        return b""
    inline = getattr(part, "inline_data", None)
    if inline is not None:
        mime = str(getattr(inline, "mime_type", "") or "")
        data = getattr(inline, "data", None)
        if data and (not mime or mime.startswith("image/")):
            if isinstance(data, bytes):
                return data
            if isinstance(data, str):
                try:
                    return base64.b64decode(data)
                except Exception:
                    pass
    try:
        img = part.as_image() if hasattr(part, "as_image") else None
    except Exception:
        img = None
    if img is None:
        return b""
    raw = getattr(img, "image_bytes", None) or getattr(img, "data", None)
    if isinstance(raw, bytes) and raw:
        return raw
    if hasattr(img, "save"):
        buffer = BytesIO()
        try:
            img.save(buffer, format="PNG")
        except Exception:
            buffer = BytesIO()
            img.convert("RGB").save(buffer, format="JPEG", quality=85)
        return buffer.getvalue()
    return b""


def build_recipe_image_prompt(recipe):
    """水彩・手書きイラスト用の英語プロンプト。画面には出さない。"""
    recipe = recipe or {}
    existing = str(recipe.get("image_prompt") or "").strip()
    title = str(recipe.get("recipe_name") or "Japanese homemade meal").strip()
    if "watercolor" in title.lower() or "hand-drawn" in title.lower():
        title = "Japanese homemade meal"
    dishes = []
    for dish in recipe.get("dishes") or []:
        if not isinstance(dish, dict):
            continue
        name = str(dish.get("recipe_name") or "").strip()
        if name and "watercolor" not in name.lower():
            dishes.append(name)
    extra = f", featuring {', '.join(dishes[:4])}" if dishes else ""
    subject = f"{title}{extra}"
    stale = (
        "japanese recipe book" in existing.lower()
        or "ink outlines" in existing.lower()
        or "photorealistic photo" in existing.lower()
        or "highly detailed and lifelike" in existing.lower()
    )
    if existing and ("watercolor" in existing.lower()) and not stale:
        return existing
    return f"warm hand-drawn watercolor illustration of {subject}, {REALISTIC_WATERCOLOR_STYLE}"


def generate_recipe_illustration(recipe, api_key):
    """献立の水彩・手書き風イラスト（PNG/JPEGバイト）を返す。"""
    prompt = build_recipe_image_prompt(recipe)
    uid = None
    try:
        uid = get_current_user_id()
    except Exception:
        uid = None
    if uid is not None:
        ok, msg = consume_api_quota(is_image=True)
        if not ok:
            _ui_warning(msg)
            raise ApiQuotaExceeded(msg)
    client = genai.Client(api_key=api_key)
    last_err = None
    with ai_spinner("水彩・手書き風の料理イラストを描いています..."):
        for model in IMAGE_MODEL_CANDIDATES:
            try:
                response = client.models.generate_content(
                    model=model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_modalities=["IMAGE"],
                        image_config=types.ImageConfig(aspect_ratio="4:3"),
                    ),
                )
                raw = extract_generated_image_bytes(response)
                if raw:
                    return raw
            except ApiQuotaExceeded:
                raise
            except Exception as exc:
                last_err = exc
                continue
    raise GeminiCallError(
        "水彩イラストを生成できませんでした。時間をおいて再度お試しください。"
    ) from last_err


def _gemini_generate(
    client,
    contents,
    spinner_message=None,
    is_image=False,
    json_mode=False,
    json_schema=None,
    system_instruction=None,
    temperature=None,
):
    uid = None
    try:
        uid = get_current_user_id()
    except Exception:
        uid = None
    if uid is not None:
        ok, msg = consume_api_quota(is_image=is_image)
        if not ok:
            _ui_warning(msg)
            raise ApiQuotaExceeded(msg)
    config_kwargs = {}
    if system_instruction:
        config_kwargs["system_instruction"] = system_instruction
    if json_mode or json_schema is not None:
        config_kwargs["response_mime_type"] = "application/json"
        if json_schema is not None:
            config_kwargs["response_json_schema"] = json_schema
    if temperature is not None:
        config_kwargs["temperature"] = temperature
    config = types.GenerateContentConfig(**config_kwargs) if config_kwargs else None
    try:
        with ai_spinner(spinner_message or AI_SPINNER_DEFAULT):
            kwargs = {"model": MODEL_NAME, "contents": contents}
            if config is not None:
                kwargs["config"] = config
            return client.models.generate_content(**kwargs)
    except ApiQuotaExceeded:
        raise
    except Exception as exc:
        raise GeminiCallError(AI_GENERIC_ERROR) from exc


def prepare_image_for_ai(image, max_side=AI_IMAGE_MAX_SIDE, quality=85):
    """長辺を max_side px 以下にリサイズし、JPEG圧縮してから返す。"""
    if image is None:
        return None
    try:
        image = ImageOps.exif_transpose(image) or image
    except Exception:
        pass
    img = image.convert("RGB")
    width, height = img.size
    longest = max(width, height)
    if longest > max_side:
        scale = max_side / float(longest)
        try:
            resample = Image.Resampling.LANCZOS
        except AttributeError:
            resample = Image.LANCZOS
        img = img.resize(
            (max(1, int(width * scale)), max(1, int(height * scale))),
            resample,
        )
    buffer = BytesIO()
    img.save(buffer, format="JPEG", quality=int(quality), optimize=True)
    buffer.seek(0)
    out = Image.open(buffer)
    out.load()
    return out

DIET_RESTRICTION_OPTIONS = [
    "卵",
    "乳",
    "小麦",
    "えび",
    "かに",
    "落花生",
    "そば",
    "くるみ",
    "カシューナッツ",
    "豚肉除去",
    "牛肉除去",
    "ヴィーガン",
]
HEALTH_STYLE_OPTIONS = [
    "減塩",
    "糖質制限",
    "脂質制限",
    "ダイエット（カロリー控えめ）",
    "筋トレ（高タンパク）",
]
LIFE_STAGE_OPTIONS = []
PET_SHARE_OPTIONS = []
HOUSEHOLD_PREFS_VERSION = 5
HEALTH_STYLE_TO_MEAL_STYLE = {
    "減塩": "減塩",
    "糖質制限": "低糖質",
    "脂質制限": "低脂質",
    "ダイエット（カロリー控えめ）": "低カロリー",
    "筋トレ（高タンパク）": "高タンパク",
}
MEAL_STYLE_TO_HEALTH_STYLE = {
    "減塩": "減塩",
    "低糖質": "糖質制限",
    "低脂質": "脂質制限",
    "低カロリー": "ダイエット（カロリー控えめ）",
    "高タンパク": "筋トレ（高タンパク）",
    "糖質制限": "糖質制限",
    "脂質制限": "脂質制限",
    "ダイエット（カロリー控えめ）": "ダイエット（カロリー控えめ）",
    "筋トレ（高タンパク）": "筋トレ（高タンパク）",
}
DIET_NG_ALIASES = {
    "卵": ["卵", "たまご", "玉子", "卵黄", "卵白", "マヨネーズ"],
    "乳": ["牛乳", "ミルク", "生クリーム", "チーズ", "バター", "ヨーグルト", "脱脂粉乳", "練乳", "乳製品"],
    "小麦": ["小麦", "小麦粉", "薄力粉", "強力粉", "パン粉", "パスタ", "スパゲッティ", "うどん", "そうめん", "中華麺", "ラーメン", "パン", "餃子の皮"],
    "えび": ["えび", "エビ", "海老", "桜えび"],
    "かに": ["かに", "カニ", "蟹", "カニカマ"],
    "落花生": ["落花生", "ピーナッツ", "ピーナツ"],
    "落花生（ピーナッツ）": ["落花生", "ピーナッツ", "ピーナツ"],
    "そば": ["そば", "蕎麦"],
    "くるみ": ["くるみ", "クルミ", "胡桃"],
    "カシューナッツ": ["カシューナッツ", "カシュー", "かしゅー"],
    "乳（牛乳・乳製品）": ["牛乳", "ミルク", "生クリーム", "チーズ", "バター", "ヨーグルト", "脱脂粉乳", "練乳", "乳製品"],
    "豚肉除去": ["豚肉", "豚ロース", "豚バラ", "豚こま", "豚ひき", "豚の", "ベーコン", "ハム", "ソーセージ", "ラード", "チャーシュー", "合いびき"],
    "牛肉除去": ["牛肉", "牛ひき", "牛こま", "牛バラ", "ステーキ", "合いびき"],
    "ヴィーガン": [
        "豚肉", "牛肉", "鶏肉", "鶏もも", "鶏むね", "ひき肉", "合いびき", "ハム", "ベーコン",
        "ソーセージ", "卵", "たまご", "牛乳", "ミルク", "チーズ", "バター", "生クリーム",
        "ヨーグルト", "鮭", "魚", "いわし", "さば", "かつお", "しらす", "ツナ", "蜂蜜",
        "はちみつ", "ゼラチン", "かまぼこ",
    ],
}
PET_TOXIC_ALIASES = []
LIFE_STAGE_HINTS = {}
MEAL_STYLE_OPTIONS = [
    "減塩",
    "低糖質",
    "低脂質",
    "低カロリー",
    "高タンパク",
    "糖質制限",
    "脂質制限",
    "ダイエット（カロリー控えめ）",
    "筋トレ（高タンパク）",
    "ヴィーガン",
]
MEAL_STYLE_HINTS = {
    "減塩": "塩分を控えめにし、醤油・塩・加工食品を増やさない",
    "低糖質": "ご飯・麺・砂糖・甘い味付けを控えめにする",
    "低脂質": "油・脂身・揚げ物を控えめにする",
    "低カロリー": "高カロリーな調理を避け、野菜中心で満腹感を出す",
    "高タンパク": "肉・魚・卵・大豆製品を十分に使う。ヴィーガン指定があれば植物性たんぱく質にする",
    "糖質制限": "ご飯・麺・砂糖・甘い味付けを控えめにする",
    "脂質制限": "油・脂身・揚げ物を控えめにする",
    "ダイエット（カロリー控えめ）": "高カロリーな調理を避け、野菜中心で満腹感を出す",
    "筋トレ（高タンパク）": "たんぱく質を多めにし、PFCのたんぱく質比率を高くする",
    "ヴィーガン": "動物性食材は使わず、植物性の代替を必須で指定する",
    "子供向け（マイルド）": "辛み・刺激・青臭さを抑え、子どもが食べやすい味と食感にする",
    "糖質オフ（ロカボ）": "ご飯・麺・砂糖を控えめにし、おかず中心のロカボ献立にする",
}
GENDER_OPTIONS = ["男性", "女性", "回答しない/その他"]
AGE_GROUP_OPTIONS = ["10代", "20代", "30代", "40代", "50代", "60代以上"]
ACTIVITY_LEVEL_OPTIONS = [
    "低い（デスクワーク中心）",
    "普通（立ち仕事・通勤移動あり）",
    "高い（運動習慣・力仕事）",
]
DEFAULT_PROFILE_GENDER = "回答しない/その他"
DEFAULT_PROFILE_AGE_GROUP = "30代"
DEFAULT_PROFILE_ACTIVITY = "普通（立ち仕事・通勤移動あり）"
SERVINGS_OPTIONS = ["1人分", "2人分", "3人分", "4人分"]
MEAL_SLOT_OPTIONS = ["主食", "主菜", "副菜", "汁物", "付け合わせ", "デザート"]
STAPLE_TYPE_OPTIONS = ["指定なし", "ご飯・米", "麺類", "パン", "粉もの（お好み焼き等）", "シリアル・その他"]
DEFAULT_MEAL_SLOTS = ["主菜", "副菜"]
LEFTOVER_MENU_SLOTS = ["主菜", "副菜"]
LEFTOVER_SPLIT_RULE = (
    "【残り物の分け方（厳守）】"
    "指定食材を1つの料理・1つの鍋にごちゃ混ぜにしない。"
    "たんぱく質・メイン食材は主菜、余り野菜は副菜など役割を分ける。"
    "1品の鍋に全食材を入れる提案は禁止。"
)


COOKING_TIME_OPTIONS = ["15分以内", "20〜30分", "40分以上"]
COOKING_SKILL_OPTIONS = ["苦手", "普通", "得意"]


@dataclass
class RecipePrefs:
    """Streamlit session_state の代わりに、API からレシピ生成条件を渡す。"""

    servings: str = "2人分"
    meal_slots: list = field(default_factory=lambda: list(DEFAULT_MEAL_SLOTS))
    allergies: str = ""
    meal_styles: list = field(default_factory=list)
    owned_seasonings: list = field(default_factory=list)
    staple_type: str = "指定なし"
    cooking_time: str = "20〜30分"
    cooking_skill: str = "普通"
    daily_calorie_limit: int | None = None
    past_feedback: list = field(default_factory=list)
    diet_restrictions: list = field(default_factory=list)
    life_stage_needs: list = field(default_factory=list)
    pet_share: list = field(default_factory=list)
    household_custom: list = field(default_factory=list)


_RECIPE_PREFS: ContextVar[RecipePrefs | None] = ContextVar("recipe_prefs", default=None)


def coerce_servings(value) -> str:
    if value in SERVINGS_OPTIONS:
        return value
    match = re.search(r"\d+", str(value or ""))
    if match:
        candidate = f"{match.group(0)}人分"
        if candidate in SERVINGS_OPTIONS:
            return candidate
    return "2人分"


@contextmanager
def use_recipe_prefs(prefs: RecipePrefs):
    token = _RECIPE_PREFS.set(prefs)
    own_token = set_owned_seasonings_override(prefs.owned_seasonings or [])
    try:
        yield prefs
    finally:
        reset_owned_seasonings_override(own_token)
        _RECIPE_PREFS.reset(token)


MEAL_SLOT_EMOJI = {
    "主食": "🍚",
    "主菜": "🍖",
    "副菜": "🥗",
    "汁物": "🍲",
    "付け合わせ": "🥒",
    "デザート": "🍰",
}
MEAL_SLOT_YOMI = {
    "主食": "しゅしょく。",
    "主菜": "しゅさい。",
    "副菜": "ふくさい。",
    "汁物": "しるもの。",
    "付け合わせ": "つけあわせ。",
    "デザート": "でざーと。",
}
# Gemini / 旧JSONが使いがちなキー → 献立カテゴリ
MEAL_SLOT_ALIASES = {
    "主食": ["主食", "staple", "shushoku", "rice", "main_carb"],
    "主菜": ["主菜", "main", "main_dish"],
    "副菜": ["副菜", "side", "side_dish"],
    "汁物": ["汁物", "soup"],
    "付け合わせ": ["付け合わせ", "garnish", "accompaniment"],
    "デザート": ["デザート", "dessert"],
}

NUTRIENT_BOOST_SLOT_OPTIONS = ["副菜", "汁物", "付け合わせ", "デザート"]

WEEKDAY_JA = ["月", "火", "水", "木", "金", "土", "日"]
MEAL_CALENDAR_SLOTS = [("breakfast", "朝"), ("lunch", "昼"), ("dinner", "晩")]
CALENDAR_MEAL_FIELDS_VERSION = 4


# 厚生労働省「日本人の食事摂取基準（2025年版）」を年代・性別・活動量に対応させた目安。
# 10代は15〜17歳、20代は18〜29歳、30代・40代は30〜49歳、50代は50〜64歳、60代以上は65〜74歳を代表値とする。
_ENERGY_KCAL = {
    "男性": {
        "10代": (2500, 2850, 3150),
        "20代": (2250, 2600, 3000),
        "30代": (2350, 2750, 3150),
        "40代": (2350, 2750, 3150),
        "50代": (2250, 2650, 3000),
        "60代以上": (2100, 2350, 2650),
    },
    "女性": {
        "10代": (2050, 2300, 2550),
        "20代": (1700, 1950, 2250),
        "30代": (1750, 2050, 2350),
        "40代": (1750, 2050, 2350),
        "50代": (1700, 1950, 2250),
        "60代以上": (1650, 1850, 2050),
    },
}
_PROTEIN_G = {
    "男性": {"10代": 65, "20代": 65, "30代": 65, "40代": 65, "50代": 65, "60代以上": 60},
    "女性": {"10代": 55, "20代": 50, "30代": 50, "40代": 50, "50代": 50, "60代以上": 50},
}
_IRON_MG = {
    "男性": {"10代": 9.0, "20代": 7.0, "30代": 7.5, "40代": 7.5, "50代": 7.0, "60代以上": 7.0},
    "女性": {"10代": 11.0, "20代": 10.0, "30代": 10.5, "40代": 10.5, "50代": 10.5, "60代以上": 6.0},
}
_SALT_G = {"男性": 7.5, "女性": 6.5}
_FIBER_G = {
    "男性": {"10代": 19, "20代": 20, "30代": 22, "40代": 22, "50代": 22, "60代以上": 21},
    "女性": {"10代": 18, "20代": 18, "30代": 18, "40代": 18, "50代": 18, "60代以上": 18},
}
_ACTIVITY_INDEX = {
    "低い（デスクワーク中心）": 0,
    "普通（立ち仕事・通勤移動あり）": 1,
    "高い（運動習慣・力仕事）": 2,
}


def _avg_pair(a, b):
    if isinstance(a, tuple):
        return tuple(int(round((x + y) / 2)) for x, y in zip(a, b))
    return round((float(a) + float(b)) / 2, 1)


def get_nutrition_reference(gender="", age_group="", activity_level=""):
    """性別・年代・活動量から、診断プロンプト用の基準値を返す。"""
    age = age_group if age_group in AGE_GROUP_OPTIONS else "30代"
    act_idx = _ACTIVITY_INDEX.get(activity_level, 1)
    if gender == "男性":
        sexes = ["男性"]
        salt = _SALT_G["男性"]
        pfc_note = "男性"
    elif gender == "女性":
        sexes = ["女性"]
        salt = _SALT_G["女性"]
        pfc_note = "女性"
    else:
        sexes = ["男性", "女性"]
        salt = round((_SALT_G["男性"] + _SALT_G["女性"]) / 2, 1)
        pfc_note = "性別未回答のため男女の中間値"

    def _pick(table):
        vals = [table[s][age] for s in sexes]
        if len(vals) == 1:
            return vals[0]
        return _avg_pair(vals[0], vals[1])

    energy_tuple = _pick(_ENERGY_KCAL)
    energy = int(energy_tuple[act_idx])
    protein = _pick(_PROTEIN_G)
    iron = _pick(_IRON_MG)
    fiber = _pick(_FIBER_G)
    if age in ("50代", "60代以上"):
        protein_pct = "14〜20%（65歳以上は15〜20%）" if age == "60代以上" else "14〜20%"
    else:
        protein_pct = "13〜20%"
    return {
        "gender_label": gender or "回答しない/その他",
        "age_group": age,
        "activity_level": activity_level or "普通（立ち仕事・通勤移動あり）",
        "energy_kcal": energy,
        "protein_g": protein,
        "fat_pct": "20〜30%",
        "carb_pct": "50〜65%",
        "protein_pct": protein_pct,
        "salt_g": salt,
        "iron_mg": iron,
        "fiber_g": fiber,
        "sex_note": pfc_note,
        "source": "日本人の食事摂取基準（2025年版）に基づく目安（身長・体重の個人差は考慮しない）",
    }


def format_nutrition_reference_block(ref):
    if not ref:
        return "（プロフィール未設定のため、成人の一般的な目安で評価）"
    return (
        f"対象: {ref['sex_note']}／{ref['age_group']}／身体活動レベル {ref['activity_level']}\n"
        f"- 推定エネルギー必要量: 約 {ref['energy_kcal']} kcal/日\n"
        f"- たんぱく質推奨量: 約 {ref['protein_g']} g/日（目標量 {ref['protein_pct']}エネルギー）\n"
        f"- 脂質: {ref['fat_pct']}エネルギー／炭水化物: {ref['carb_pct']}エネルギー\n"
        f"- 食塩相当量の目標量: {ref['salt_g']} g/日未満\n"
        f"- 鉄の推奨量: 約 {ref['iron_mg']} mg/日\n"
        f"- 食物繊維の目標量: 約 {ref['fiber_g']} g/日以上\n"
        f"- 出典: {ref['source']}"
    )


def _prefs_or_session_list(attr, session_key):
    prefs = _RECIPE_PREFS.get()
    if prefs is not None:
        return [x for x in (getattr(prefs, attr, None) or []) if x]
    return [x for x in (_session_get(session_key) or []) if x]


def selected_diet_restrictions():
    return _prefs_or_session_list("diet_restrictions", "diet_restrictions")


def selected_life_stage_needs():
    return _prefs_or_session_list("life_stage_needs", "life_stage_needs")


def selected_pet_share():
    return _prefs_or_session_list("pet_share", "pet_share")


def expand_ng_food_labels(raw_text="", restrictions=None):
    """自由記述のNGと選択制限から、プロンプト／除外判定用の食材名を集める。"""
    names = []
    seen = set()

    def add(item):
        text = str(item or "").strip()
        if not text or text in seen:
            return
        seen.add(text)
        names.append(text)

    for part in re.split(r"[,、/／\s]+", str(raw_text or "")):
        add(part)
    for label in restrictions or []:
        add(label)
        for alias in DIET_NG_ALIASES.get(label) or []:
            add(alias)
    return names


def get_ng_foods_text():
    prefs = _RECIPE_PREFS.get()
    if prefs is not None:
        raw = (prefs.allergies or "").strip()
        restrictions = list(prefs.diet_restrictions or [])
    else:
        raw = str(_session_get("allergies") or "").strip()
        restrictions = selected_diet_restrictions()
    names = expand_ng_food_labels(raw, restrictions)
    return "、".join(names)


def allergy_ban_prompt_line():
    """全レシピ生成プロンプトに入れるアレルギー・NG食材の絶対遵守行。"""
    ng_foods = get_ng_foods_text() or "（指定なし）"
    return (
        "【絶対遵守】以下の食材・アレルギー物質・除去対象は絶対にレシピや献立に使用しないでください。"
        "どうしても近い料理にする場合は、代替食材を必須で明記し、元のNG食材は材料にも手順にも出さないこと: "
        f"{ng_foods}"
    )


def diet_constraint_prompt_lines():
    """ヴィーガン・肉の除去など、追加の安全制約。"""
    lines = []
    restrictions = selected_diet_restrictions()
    if "ヴィーガン" in restrictions:
        lines.append(
            "【ヴィーガン】肉・魚・卵・乳製品・はちみつ・かつおぶし等の動物性は絶対に使わない。"
            "大豆・豆腐・野菜などの植物性代替を必須で指定すること。"
        )
    if "豚肉除去" in restrictions:
        lines.append(
            "【豚肉除去】豚肉・ハム・ベーコン・ソーセージ・ラード・合いびき肉は使わない。"
            "鶏肉や大豆など別のたんぱく源へ必ず置き換えること。"
        )
    if "牛肉除去" in restrictions:
        lines.append(
            "【牛肉除去】牛肉・ステーキ・合いびき肉は使わない。別のたんぱく源へ必ず置き換えること。"
        )
    return lines


def build_personalize_prompt_lines(servings, slots, extra_lines=None):
    """レシピ生成で共通利用するパーソナライズ行。"""
    lines = [
        composition_instruction(servings, slots),
        servings_calc_instruction(),
        allergy_ban_prompt_line(),
    ]
    style_line = meal_style_prompt_line()
    if style_line:
        lines.append(style_line)
    for line in diet_constraint_prompt_lines():
        lines.append(line)
    season_line = owned_seasonings_prompt_line()
    if season_line:
        lines.append(season_line)
    staple_line = staple_type_prompt_line(slots)
    if staple_line:
        lines.append(staple_line)
    lines.append(meal_harmony_prompt_block())
    hh_line = household_custom_prompt_block()
    if hh_line:
        lines.append(hh_line)
    for line in calorie_skill_feedback_prompt_lines():
        lines.append(line)
    for line in extra_lines or []:
        if line:
            lines.append(line)
    return lines


def selected_cooking_skill():
    prefs = _RECIPE_PREFS.get()
    skill = (prefs.cooking_skill if prefs is not None else "") or "普通"
    return skill if skill in COOKING_SKILL_OPTIONS else "普通"


def selected_cooking_time(fallback="20〜30分"):
    prefs = _RECIPE_PREFS.get()
    value = (prefs.cooking_time if prefs is not None else "") or fallback
    aliases = {
        "15分以内": "15分以内",
        "10分以内": "15分以内",
        "10分以内（時短）": "15分以内",
        "20〜30分": "20〜30分",
        "20分以内": "20〜30分",
        "40分以上": "40分以上",
        "じっくり本格的": "40分以上",
        "指定なし": "20〜30分",
    }
    mapped = aliases.get(str(value).strip())
    if mapped in COOKING_TIME_OPTIONS:
        return mapped
    if fallback in COOKING_TIME_OPTIONS:
        return fallback
    return "20〜30分"


def _feedback_as_dict(item):
    if isinstance(item, dict):
        return item
    if hasattr(item, "model_dump"):
        return item.model_dump()
    return None


def feedback_prompt_line(items):
    if not items:
        return None
    parts = []
    for raw in items:
        item = _feedback_as_dict(raw)
        if not item:
            continue
        name = str(item.get("recipe_name") or "過去レシピ").strip()
        portion = str(item.get("portion") or "ちょうどよい")
        taste = str(item.get("taste_intensity") or "普通")
        rating = item.get("rating") or 3
        parts.append(f"{name}（量:{portion}／味:{taste}／星{rating}）")
    if not parts:
        return None
    return (
        "【過去の評価】"
        + "、".join(parts)
        + "。量が「多め」なら分量をやや多めに、「少なめ」なら控えめに。"
        "味付けが「濃いめ」ならしっかりめに、「薄め」なら薄味に。"
        "星が低い傾向は繰り返さないこと。"
    )


def calorie_skill_feedback_prompt_lines():
    prefs = _RECIPE_PREFS.get()
    if prefs is None:
        return []
    lines = []
    skill = selected_cooking_skill()
    if skill == "苦手":
        lines.append(
            "【調理スキル】苦手。火加減（弱火・中火・強火）と切り方（みじん切り・乱切り等）を具体的に書き、"
            "steps の term_explanations にポップアップ用の短い解説を必ず付けること。"
        )
    elif skill == "得意":
        lines.append("【調理スキル】得意。手順は簡潔でよい。term_explanations は空配列でよい。")
    else:
        lines.append("【調理スキル】普通。専門用語は必要最小限。term_explanations は空配列でよい。")
    if prefs.daily_calorie_limit:
        lines.append(
            f"【カロリー制限】献立全体の推定カロリー total_calories は "
            f"{int(prefs.daily_calorie_limit)} kcal を超えないこと。"
            "超えそうな場合は油・砂糖を減らし、野菜を増やして調整する。"
            "別メニューへの全面変更はしない。"
        )
    fb_line = feedback_prompt_line(prefs.past_feedback)
    if fb_line:
        lines.append(fb_line)
    return lines


def selected_meal_styles():
    prefs = _RECIPE_PREFS.get()
    raw = prefs.meal_styles if prefs is not None else _session_get("meal_styles") or []
    return [s for s in (raw or []) if s in MEAL_STYLE_OPTIONS]

def meal_style_prompt_line():
    styles = selected_meal_styles()
    if not styles:
        return None
    joined = "、".join(styles)
    rules = "／".join(MEAL_STYLE_HINTS.get(s, s) for s in styles)
    return f"【食事スタイル】{joined}。制約: {rules}。この条件に合う献立にすること。"

def owned_seasonings_prompt_line():
    prefs = _RECIPE_PREFS.get()
    raw = prefs.owned_seasonings if prefs is not None else _session_get("owned_seasonings") or []
    owned = [x for x in (raw or []) if x]
    if not owned:
        return None
    joined = "、".join(owned)
    return (
        "常備調味料（塩・しょうゆ・みりん・豆板醤・甜面醤・コチュジャンなど）はすべて同じカテゴリです。"
        "特別扱いせず、家にあるものだけを次のリストとして扱ってください。"
        f"リストにあるものは不足材料（missing_ingredients）や買い足し食材（extra_ingredients）に"
        f"絶対に含めないでください: {joined}"
    )

def selected_staple_type():
    prefs = _RECIPE_PREFS.get()
    val = prefs.staple_type if prefs is not None else (_session_get("recipe_staple_type") or "指定なし")
    if val not in STAPLE_TYPE_OPTIONS:
        return "指定なし"
    return val

def staple_type_prompt_line(slots=None):
    slots = slots if slots is not None else selected_meal_slots("recipe")
    if "主食" not in (slots or []):
        return None
    staple = selected_staple_type()
    if staple == "指定なし":
        return "献立に主食を含めること。種類は在庫に合わせて選んでよい。"
    return f"献立の主食は「{staple}」を必ず提案してください（それ以外の主食タイプは出さない）。"

def predict_inventory_price(name, quantity=1, unit="個", category="", api_key=""):
    """在庫登録用の概算価格。単価マスタを基本にし、APIキーがあればGeminiで補正する。"""
    fallback = estimate_ingredient_price(name, quantity, unit, category)
    if not api_key or not str(name or "").strip():
        return fallback
    try:
        client = genai.Client(api_key=api_key)
        prompt = f"""日本の一般的なスーパーの店頭価格として、次の食材の合計金額を円の整数だけで答えてください。
食材名: {name}
数量: {quantity}
単位: {unit}
カテゴリ: {category or "不明"}
説明・単位・記号は不要。数字のみ。不明なら {fallback} と答えてください。
"""
        response = _gemini_generate(client, prompt)
        text = (response.text or "").strip().replace(",", "").replace("円", "")
        m = re.search(r"\d+", text)
        if m:
            return max(0, int(m.group(0)))
    except Exception:
        pass
    return fallback

def analyze_nutrition_balance(history, api_key, profile=None, meal_styles=None):
    """調理履歴をGeminiに渡し、年齢・性別・活動量・食事スタイルを踏まえた栄養診断JSONを返す。"""
    profile = profile or {}
    styles = [s for s in (meal_styles or []) if s]
    ref = get_nutrition_reference(
        profile.get("gender") or "",
        profile.get("age_group") or "",
        profile.get("activity_level") or "",
    )
    style_text = "、".join(styles) if styles else "指定なし"
    style_rules = "／".join(MEAL_STYLE_HINTS.get(s, s) for s in styles) if styles else "特になし"
    client = genai.Client(api_key=api_key)
    prompt = f"""あなたは管理栄養士です。以下の【調理履歴】から、過去の食事の栄養バランスを診断してください。
日本の一般的な食生活（主食・主菜・副菜・野菜・たんぱく質・脂質）に加え、
厚生労働省「日本人の食事摂取基準（2025年版）」に基づく【個人の基準値】と比較して評価してください。
食事記録は調理履歴ベースのため正確なグラム計算はできない前提で、食材構成から推定し、根拠を明示してください。

【ユーザープロフィール】
- 性別: {ref["gender_label"]}
- 年代: {ref["age_group"]}
- 身体活動レベル: {ref["activity_level"]}
- 食事スタイル: {style_text}
- 食事スタイルの制約: {style_rules}

【この人の1日あたりの栄養基準（目安）】
{format_nutrition_reference_block(ref)}

【評価の観点】
- 推定エネルギーが活動量に見合っているか
- PFCバランス（たんぱく質 {ref["protein_pct"]}、脂質 {ref["fat_pct"]}、炭水化物 {ref["carb_pct"]}）
- たんぱく質が推奨量（約 {ref["protein_g"]} g/日）に近いか
- 鉄分（約 {ref["iron_mg"]} mg/日）・食塩相当量（{ref["salt_g"]} g/日未満）・食物繊維
- 食事スタイル（減塩・高タンパク等）との整合
- {ref["age_group"]} に特有の注意（成長、貧血、生活習慣病、フレイル等）
- 履歴に implied_staple がある料理は主食以外のため、記載の白米（めし）のカロリー・糖質を加算して評価する。主食（ご飯もの・麺類など）には付けない。糖質オフ世帯は小盛り（半分）になっている

【調理履歴】
{json.dumps(history, ensure_ascii=False, indent=2)}

JSON形式のみで返してください（Markdownの記法は不要）。
{{
  "score": 75,
  "summary": "過去の食事傾向に対する簡潔な総評（プロフィールを踏まえる）",
  "good_points": ["良く摂れている栄養素や評価ポイント"],
  "lacking_nutrients": ["不足している栄養素や食材グループ"],
  "recommended_ingredients": [],
  "age_group_advice": "この年代・性別・活動量向けの具体的なアドバイス",
  "advice": "たんぱく質は十分です。ビタミンCと食物繊維を含む定番レシピを足すとさらにバランスが良くなります！",
  "nutrition_analysis": {{
    "protein": 4,
    "fat": 3,
    "carbohydrate": 3,
    "vitamins": 4,
    "fiber": 3,
    "advice": "たんぱく質と野菜がバランスよく取れています。この調子で続けましょう。"
  }}
}}

ルール:
- score は 0〜100 の整数。上記の個人基準との適合度で採点する
- good_points, lacking_nutrients は日本語の配列
- lacking_nutrients は「ビタミンC」「食物繊維」「鉄分」など、定番レシピ照合に使える短い栄養素名にする
- recommended_ingredients は互換用で空配列でもよい。画面では定番レシピを提案するため、単体食材の買い物提案は不要
- advice は説教にせず、まず良い点を1文で褒めたうえで「〇〇（栄養素）を含む定番レシピを足すとさらにバランスが良くなります！」の形にする
- age_group_advice は世代別の注意点を1〜3文で、責めずに実践しやすいトーンで書く
- nutrition_analysis の protein / fat / carbohydrate / vitamins / fiber はそれぞれ 1〜5 の整数（レーダーチャート用）。この診断APIでのみ出力する
- nutrition_analysis.advice は不足を責めるのではなく、肯定的で前向きな一文にする
- 履歴が少ない場合も、分かる範囲で診断すること
- 医療診断ではなく食事の目安であることに触れてよい
"""
    response = _gemini_generate(client, prompt)
    data = parse_gemini_json(response.text)
    if not isinstance(data, dict):
        raise ValueError("診断結果の形式が不正です")
    try:
        score = int(round(float(data.get("score", 0))))
    except Exception:
        score = 0
    data["score"] = max(0, min(100, score))
    data["summary"] = str(data.get("summary") or "").strip()
    data["advice"] = str(data.get("advice") or "").strip()
    data["age_group_advice"] = str(data.get("age_group_advice") or "").strip()
    data["reference"] = ref
    data["nutrition_analysis"] = _normalize_nutrition_analysis(
        data.get("nutrition_analysis")
    )
    for key in ("good_points", "lacking_nutrients", "recommended_ingredients"):
        val = data.get(key) or []
        if isinstance(val, str):
            val = [val]
        data[key] = [str(x).strip() for x in val if str(x).strip()]
    return data


def _normalize_recommended_sides(raw):
    """副菜・スープ提案を {name, reason, ingredients} に揃える。"""
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, list):
        return []
    sides = []
    for item in raw:
        if isinstance(item, str):
            name = item.strip()
            if name:
                sides.append({"name": name, "reason": "", "ingredients": []})
            continue
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or item.get("title") or "").strip()
        if not name:
            continue
        ings = item.get("ingredients") or item.get("items") or []
        if isinstance(ings, str):
            ings = [ings]
        sides.append(
            {
                "name": name,
                "reason": str(item.get("reason") or item.get("why") or "").strip(),
                "ingredients": [str(x).strip() for x in ings if str(x).strip()],
            }
        )
    return sides[:4]


def analyze_recipe_meal_nutrition(recipe, api_key, profile=None, meal_styles=None):
    """既存レシピの栄養価・カロリー目安と、バランスを整える副菜提案を返す。

    ゼロからのレシピ生成はしない。
    """
    recipe = recipe or {}
    profile = profile or {}
    styles = [s for s in (meal_styles or []) if s]
    ref = get_nutrition_reference(
        profile.get("gender") or "",
        profile.get("age_group") or "",
        profile.get("activity_level") or "",
    )
    style_text = "、".join(styles) if styles else "指定なし"
    style_rules = "／".join(MEAL_STYLE_HINTS.get(s, s) for s in styles) if styles else "特になし"
    payload = {
        "name": recipe.get("name") or recipe.get("recipe_name") or "",
        "calories": recipe.get("calories") or recipe.get("total_calories") or 0,
        "servings": recipe.get("servings") or "",
        "category": recipe.get("category") or "",
        "time": recipe.get("time") or "",
        "ingredients": recipe.get("ingredients") or recipe.get("used_ingredients") or [],
        "steps": recipe.get("steps") or [],
    }
    client = genai.Client(api_key=api_key)
    prompt = f"""あなたは管理栄養士です。次の【既存レシピ】はすでに決まっています。
新しい主菜レシピは作らないでください。この1品の栄養価とカロリー目安を推定し、
食事全体のバランスを整えるおすすめの副菜・スープだけを提案してください。

【ユーザープロフィール】
- 性別: {ref["gender_label"]}
- 年代: {ref["age_group"]}
- 身体活動レベル: {ref["activity_level"]}
- 食事スタイル: {style_text}
- 食事スタイルの制約: {style_rules}

【この人の1日あたりの栄養基準（目安）】
{format_nutrition_reference_block(ref)}

【既存レシピ】
{json.dumps(payload, ensure_ascii=False, indent=2)}

JSON形式のみで返してください（Markdownの記法は不要）。
{{
  "calories": 520,
  "score": 72,
  "summary": "この1品の栄養の総評（1〜2文）",
  "good_points": ["良く摂れている点"],
  "lacking_nutrients": ["不足しやすい栄養素"],
  "nutrition_facts": {{
    "protein_g": 28,
    "fat_g": 18,
    "carbohydrate_g": 15,
    "fiber_g": 3,
    "salt_g": 2.4
  }},
  "nutrition_analysis": {{
    "protein": 4,
    "fat": 3,
    "carbohydrate": 2,
    "vitamins": 2,
    "fiber": 2,
    "advice": "たんぱく質は十分です。野菜の副菜を足すとさらにバランスが良くなります！"
  }},
  "recommended_sides": [
    {{
      "name": "主菜と同じジャンルの定番付け合わせ",
      "reason": "定番の組み合わせで不足栄養を補います",
      "ingredients": ["食材名"]
    }}
  ],
  "recommended_ingredients": ["定番付け合わせの食材"],
  "advice": "たんぱく質は十分です。定番の付け合わせを添えるとさらにバランスが良くなります！"
}}

ルール:
- 主菜の作り方・材料リストを新しく作り直さない
- calories はこのレシピ1食あたり（表示の人数分）の目安kcal（整数）
- nutrition_facts の各値は1食あたりの目安グラム（数値）
- nutrition_analysis の protein / fat / carbohydrate / vitamins / fiber は 1〜5 の整数（レーダーチャート用）
- recommended_sides は副菜・汁物・付け合わせのみ。2〜3件。主菜の再提案は禁止
- recommended_ingredients は副菜に使う具体的な食材名
- advice は良い点を1文で褒めたうえで、副菜や食材の追加を前向きに勧める
- 医療診断ではなく食事の目安であることに触れてよい
{meal_harmony_prompt_block()}
- recommended_sides も既存レシピのジャンル（{payload.get("category") or "主菜のジャンル"}）に揃え、その主菜の定番付け合わせを最優先すること
"""
    response = _gemini_generate(
        client, prompt, spinner_message="栄養診断と副菜を提案しています..."
    )
    data = parse_gemini_json(response.text)
    if not isinstance(data, dict):
        raise ValueError("診断結果の形式が不正です")
    try:
        calories = int(round(float(data.get("calories") or 0)))
    except (TypeError, ValueError):
        calories = 0
    if calories <= 0:
        try:
            calories = int(round(float(payload.get("calories") or 0)))
        except (TypeError, ValueError):
            calories = 0
    data["calories"] = max(0, calories)
    try:
        score = int(round(float(data.get("score") or 0)))
    except (TypeError, ValueError):
        score = 0
    data["score"] = max(0, min(100, score))
    data["summary"] = str(data.get("summary") or "").strip()
    data["advice"] = str(data.get("advice") or "").strip()
    data["reference"] = ref
    data["nutrition_analysis"] = _normalize_nutrition_analysis(
        data.get("nutrition_analysis")
    )
    facts = data.get("nutrition_facts") if isinstance(data.get("nutrition_facts"), dict) else {}
    normalized_facts = {}
    for key in ("protein_g", "fat_g", "carbohydrate_g", "fiber_g", "salt_g"):
        raw = facts.get(key)
        try:
            normalized_facts[key] = round(float(raw), 1)
        except (TypeError, ValueError):
            continue
    data["nutrition_facts"] = normalized_facts
    data["recommended_sides"] = _normalize_recommended_sides(
        data.get("recommended_sides")
    )
    for key in ("good_points", "lacking_nutrients", "recommended_ingredients"):
        val = data.get(key) or []
        if isinstance(val, str):
            val = [val]
        data[key] = [str(x).strip() for x in val if str(x).strip()]
    return data


def categorize_item_with_ai(item_name, api_key):
    if not api_key or not item_name:
        return "加工食品・その他"
    try:
        client = genai.Client(api_key=api_key)
        prompt = f"""
以下の食材を次のカテゴリから1つだけ選んで回答してください。
カテゴリ候補: {", ".join(CATEGORY_LIST)}
対象食材: {item_name}
回答はカテゴリ名のみを出力してください。
"""
        response = _gemini_generate(client, prompt)
        res = response.text.strip()
        for cat in CATEGORY_LIST:
            if cat in res:
                return cat
        return "加工食品・その他"
    except ApiQuotaExceeded:
        raise
    except Exception:
        return "加工食品・その他"

def _normalize_parsed_origin_items(data):
    if not isinstance(data, list):
        return data
    return [apply_origin_to_parsed_item(item) for item in data]


def parse_bulk_input_with_ai(user_text, api_key):
    """まとめて自動入力の解析"""
    client = genai.Client(api_key=api_key)
    prompt = f"""
テキストから食材、数量（数値または分数）、単位、カテゴリ、今日からの賞味期限目安日数(days_to_expiry)、購入金額(price: 円の整数)、産地(origin)を抽出してください。
金額が書かれていない場合は price を 0 にしてください。
origin は次のいずれかだけ: ""（不明）, "国産", "外国産"
- 国産・国内産・日本産・都道府県名＋産 → 国産
- 外国産・輸入・海外産・外国名＋産 → 外国産
- name からは産地の文言を除く（例: にんじん（青森県産）→ name:にんじん origin:国産）
- 和牛は name に「和牛」を残し origin は 国産
カテゴリ候補: {", ".join(CATEGORY_LIST)}

【テキスト】
{user_text}

【出力形式】
JSON配列のみで出力してください（Markdownの記法は含めないでください）。
[
  {{"name": "にんじん", "quantity": 2.0, "unit": "本", "category": "農産物（野菜・果物）", "days_to_expiry": 7, "price": 128, "origin": "国産"}}
]
"""
    response = _gemini_generate(client, prompt)
    text = response.text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-z]*\n", "", text)
        text = re.sub(r"\n```$", "", text)
    return _normalize_parsed_origin_items(json.loads(text))


def ask_cooking_question_with_ai(question, recipe, api_key):
    """調理中の材料・代用品などの質問に短い日本語で答える。"""
    client = genai.Client(api_key=api_key)
    prompt = f"""
あなたは調理アシスタントです。料理中のユーザーの質問に答えてください。
200文字以内の自然な日本語で、ですます調にしてください。
Markdownや箇条書き記号は使わないでください。

【料理名】{recipe.get("recipe_name", "")}
【人数】{recipe.get("servings", "")}
【献立構成】{json.dumps(recipe.get("composition") or [], ensure_ascii=False)}
【各品目】{json.dumps(recipe.get("dishes") or [], ensure_ascii=False)}
【材料】{json.dumps(recipe.get("used_ingredients", []), ensure_ascii=False)}
【足りないと良いもの】{json.dumps(recipe.get("missing_ingredients", []), ensure_ascii=False)}
【手順】{json.dumps(recipe.get("steps", []), ensure_ascii=False)}
【ワンポイント】{recipe.get("point", "")}

【質問】
{question}
"""
    response = _gemini_generate(client, prompt)
    return (response.text or "").strip()


def _normalize_term_explanations(raw):
    items = []
    if not isinstance(raw, list):
        return items
    seen = set()
    for entry in raw:
        if isinstance(entry, dict):
            term = str(entry.get("term") or entry.get("word") or "").strip()
            expl = str(entry.get("explanation") or entry.get("description") or "").strip()
        else:
            continue
        if term and term not in seen:
            seen.add(term)
            items.append({"term": term, "explanation": expl})
    return items


def normalize_recipe_step_fields(recipe):
    """steps を {{text, term_explanations}} に揃え、音声用フィールドは捨てる。"""
    if not isinstance(recipe, dict):
        return recipe
    steps = []
    for item in recipe.get("steps") or []:
        if isinstance(item, dict):
            text = (
                item.get("text")
                or item.get("instruction")
                or item.get("instructions")
                or item.get("step")
                or ""
            )
            terms = _normalize_term_explanations(
                item.get("term_explanations") or item.get("glossary") or []
            )
            steps.append({"text": str(text), "term_explanations": terms})
        else:
            steps.append({"text": str(item), "term_explanations": []})
    recipe["steps"] = steps
    recipe.pop("speech_steps", None)
    recipe.pop("speech_text", None)
    return recipe

def _strip_json_fence(text):
    text = str(text or "").strip().lstrip("\ufeff")
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```\s*$", "", text)
    return text.strip()


def _strip_trailing_commas(text):
    return re.sub(r",(\s*[}\]])", r"\1", text)


def _repair_truncated_json(fragment):
    """文字列を考慮して閉じ括弧を補い、末尾欠け JSON を救済する。"""
    s = str(fragment or "").strip()
    if not s:
        return None
    in_str = False
    escape = False
    stack = []
    for ch in s:
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            stack.append("}")
        elif ch == "[":
            stack.append("]")
        elif ch in "}]" and stack and stack[-1] == ch:
            stack.pop()
    if in_str:
        s += '"'
    s = re.sub(r",\s*$", "", s)
    s += "".join(reversed(stack))
    s = _strip_trailing_commas(s)
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        return None


def parse_gemini_json(text):
    """Gemini の JSON 応答を読む。フェンス・前後文・末尾欠けをできるだけ救済する。"""
    raw = _strip_json_fence(text)
    if not raw:
        raise ValueError("AIの応答が空です。")
    candidates = [raw, _strip_trailing_commas(raw)]
    decoder = json.JSONDecoder()
    for opener in ("{", "["):
        start = raw.find(opener)
        if start > 0:
            candidates.append(raw[start:])
            break
    last_error = None
    for candidate in candidates:
        try:
            return json.loads(candidate)
        except json.JSONDecodeError as exc:
            last_error = exc
        try:
            obj, _end = decoder.raw_decode(candidate)
            return obj
        except json.JSONDecodeError as exc:
            last_error = exc
        repaired = _repair_truncated_json(candidate)
        if repaired is not None:
            return repaired
    raise last_error or ValueError("AIの応答をJSONとして読めませんでした。")


def gemini_response_json(response):
    """SDK の parsed があれば使い、なければ text をパースする。"""
    parsed = getattr(response, "parsed", None)
    if isinstance(parsed, (dict, list)):
        return parsed
    dump = getattr(parsed, "model_dump", None)
    if callable(dump):
        data = dump()
        if isinstance(data, (dict, list)):
            return data
    return parse_gemini_json(getattr(response, "text", None) or "")

def normalize_slot_list(slots):
    out = []
    for s in slots or []:
        if s in MEAL_SLOT_OPTIONS and s not in out:
            out.append(s)
    return out

def selected_meal_slots(source="recipe"):
    prefs = _RECIPE_PREFS.get()
    if prefs is not None:
        return normalize_slot_list(prefs.meal_slots) or list(DEFAULT_MEAL_SLOTS)
    key = "rescue_meal_slots" if source == "rescue" else "recipe_meal_slots"
    return normalize_slot_list(_session_get(key) or [])

def composition_instruction(servings, slots):
    slot_list = json.dumps(normalize_slot_list(slots), ensure_ascii=False)
    return (
        f"指定された人数（{servings}）に合わせて、以下の【構成】に含まれる料理の"
        f"レシピセットを作成してください。【構成】: {slot_list}"
    )


def meal_harmony_prompt_block():
    """献立のジャンル統一と定番付け合わせ。Gemini への厳格指示。"""
    return """【献立ジャンルの統一（厳守）】
- 献立全体の料理ジャンル（和食・洋食・中華・エスニックなど）は必ず1つに統一する。
- 基準は主菜（メイン料理）のジャンル。主菜が和食なら副菜・汁物・付け合わせ・デザートも和食。主菜が洋食なら副菜も洋食。中華なら中華。
- 禁止例: 豚の生姜焼き（和食）にグラタン・コーンスープ・マカロニサラダを添える。ハンバーグ（洋食）にほうれん草のおひたしや味噌汁を添える。チャーハン（中華）に味噌汁を添える。
- 各料理の category には、献立で統一したジャンル名（和食 / 洋食 / 中華 / エスニック など）を入れる。品目ごとにジャンルを変えない。

【定番付け合わせを最優先（厳守）】
- 栄養を補う副菜・汁物・付け合わせは、一般的な日本の家庭の食卓でその主菜とセットになる定番・相性の良い組み合わせを最優先する。創作的な取り合わせより、スーパーのお惣菜や定食の付け合わせを選ぶ。
- 豚の生姜焼き → キャベツの千切りを必ず添える（定番）。必要なら味噌汁・白ごはん。洋風サラダやグラッセは禁止。
- ハンバーグ → 人参のグラッセ、ブロッコリーの塩ゆで（または温野菜）。マッシュポテトやコーンも可。おひたし・和え物・味噌汁は禁止。
- 焼き魚・煮物などの和食主菜 → ほうれん草のおひたし、きんぴら、味噌汁、大根おろしなど和の副菜。
- カレーライス → 福神漬け・らっきょう。サラダを足すならシンプルなグリーンサラダ程度。
- パスタ・オムライスなどの洋食 → グリーンサラダ、コンソメスープ、温野菜。
- チャーハン・麻婆豆腐などの中華 → 中華スープ、青菜炒め。味噌汁や和え物は禁止。
- ユーザーがジャンルを指定している場合は、そのジャンルに揃えた定番組み合わせにする。"""


def recipe_primary_genre(recipe):
    """献立JSONから主菜ジャンルを取る。"""
    recipe = recipe or {}
    for dish in recipe.get("dishes") or []:
        if not isinstance(dish, dict):
            continue
        if canonical_slot_name(dish.get("slot")) == "主菜":
            cat = str(dish.get("category") or "").strip()
            if cat:
                return cat
    for dish in recipe.get("dishes") or []:
        if isinstance(dish, dict) and str(dish.get("category") or "").strip():
            return str(dish.get("category")).strip()
    return str(recipe.get("category") or "").strip()

def canonical_slot_name(value):
    text = str(value or "").strip()
    if text in MEAL_SLOT_OPTIONS:
        return text
    low = text.lower()
    for slot, aliases in MEAL_SLOT_ALIASES.items():
        for alias in aliases:
            if text == alias or low == str(alias).lower():
                return slot
    return ""

def recipe_json_format_instructions(servings, slots, cooking_skill=None):
    """選択された献立カテゴリだけの dishes 配列を返すJSON指定"""
    slots = normalize_slot_list(slots) or list(DEFAULT_MEAL_SLOTS)
    skill = cooking_skill or selected_cooking_skill()
    if skill == "苦手":
        term_example = """,
        "term_explanations": [
          {"term": "中火", "explanation": "フライパンの中央で食材がじわっと音を立てるくらいの火加減です。"}
        ]"""
    else:
        term_example = """,
        "term_explanations": []"""
    dish_examples = []
    for slot in slots:
        dish_examples.append(
            f"""    {{
      "slot": "{slot}",
      "recipe_name": "{slot}の料理名",
      "category": "ジャンル",
      "time": "調理時間",
      "total_calories": 280,
      "used_ingredients": [
        {{"id": 在庫ID(数値), "name": "食材名", "quantity": 1.0, "unit": "個", "display_amount": "1個"}},
        {{"name": "プレーンヨーグルト", "quantity": 0.5, "unit": "個", "display_amount": "1/2個(約100g)"}},
        {{"name": "牛乳", "quantity": 50, "unit": "ml", "display_amount": "50ml"}},
        {{"name": "塩こしょう", "quantity": "少々", "unit": "", "display_amount": "少々"}}
      ],
      "missing_ingredients": [
        {{"name": "トマト", "quantity": 2, "unit": "個", "category": "農産物（野菜・果物）"}}
      ],
      "steps": [
        {{"text": "中火で香ばしく炒めます。"{term_example}}}
      ],
      "point": "{slot}のワンポイントアドバイス"
    }}"""
        )
    dishes_block = ",\n".join(dish_examples)
    composition_json = json.dumps(slots, ensure_ascii=False)
    return f"""
JSON形式のみで返してください（Markdownの記法は不要）。
音声読み上げ用の speech_text / speech_steps は出力しないでください。
{{
  "recipe_name": "献立セット名",
  "servings": "{servings}",
  "composition": {composition_json},
  "total_calories": 620,
  "image_prompt": "warm hand-drawn watercolor illustration of the plated dish, soft paper texture, cream background, no text, no watermark",
  "nutrition_supplement_suggestion": "ビタミンCを足したいときは、仕上げにレモン汁かブロッコリーを少量追加してください。献立そのものは変えなくて大丈夫です。",
  "included_nutrients": ["たんぱく質", "食物繊維"],
  "missing_nutrients": ["カルシウム", "ビタミンC"],
  "dishes": [
{dishes_block}
  ]
}}

【人数・分量】
- {composition_instruction(servings, slots)}
- 必ず {servings} の分量で材料を計算して出力してください。
- servings フィールドは必ず "{servings}" にしてください。

【献立】
- dishes は【構成】と同じ品目だけを、同じ順番・同じ slot 名で出力してください。
- 構成に含まれないカテゴリの料理は出力しないでください。
{meal_harmony_prompt_block()}
- 在庫を分け合って使い、同じ食材を過剰に使わないこと。
- 在庫の quantity / unit が無い食材は、has_stock が true なら「あるもの」として使い、分量は適量で提案してよい。
- missing_ingredients は買い物リスト用です。各要素は必ず {{"name": "食材名", "quantity": 数値または「少々」, "unit": "個/g/ml/枚/匹/缶/瓶/箱 等", "category": "カテゴリ候補のいずれか"}} のオブジェクトにしてください。
- 単位に大匙・小匙・大さじ・小さじは使わないでください。枚・匹・缶・瓶・箱・個・g・ml などを使ってください。

【分量と単位（必須）】
- quantity には数値のみ（例: 0.5, 50）、または分数テキスト（例: "1/2"）だけを入れる。単位を quantity に埋め込まない。
- unit には単位のみ（例: "個", "ml", "g", "本"）。quantity と重複させない。
- display_amount は quantity と unit を1回だけ結合した表示（例: "1/2個", "50ml", "少々"）。
- 「1/2個(約100g)個」「50ml本」のように単位を二重に付けない。括弧の目安（約100g）は display_amount の注記にしてよい。
- 在庫の単位が「本」でも、レシピ分量が体積なら quantity は数値、unit は "ml"（例: quantity=50, unit="ml", display_amount="50ml"）。

【調味料の分量】
- 塩・こしょう・塩こしょうなど、材料リストに明確な数値分量がない調味料は、quantity を必ず文字列の "少々" にして unit は空にしてください。
- 豆板醤・甜面醤・コチュジャンも塩・しょうゆと同じ常備調味料です。家にあるものは missing_ingredients に入れないでください。

【手順】
- steps は画面表示用の text を持つオブジェクトにしてください。speech_text は不要です。
- 調理スキルが「苦手」のときだけ、火加減（弱火・中火・強火）や切り方（みじん切り、乱切り、斜め切り 等）が出るステップに term_explanations を付けてください。
- term_explanations はポップアップ用で、term と explanation（1〜2文のやさしい説明）を入れてください。
- 調理スキルが「普通」または「得意」なら term_explanations は空配列にしてください。

【栄養・画像】
- total_calories に献立全体の推定カロリー（整数 kcal）を入れてください。dishes 側にもあれば合計と一致させる。
- image_prompt は英語で、現実味のある水彩料理イラスト（realistic watercolor food illustration）用にしてください。漫画・アニメ・太い線画は指定しない。文字入れはしない。
- nutrition_analysis（レーダーチャート用の 1〜5 評価）は出力しないでください。栄養バランス診断専用です。
- nutrition_supplement_suggestion は、献立を別メニューに作り直すのではなく「この食材を追加すれば不足が和らぐ」という調整提案にしてください。不足が少なければその旨を書いてください。
- included_nutrients に主な栄養素を3〜6個、missing_nutrients に不足しやすい栄養素を0〜5個。
"""

def flatten_meal_fields(recipe):
    """各品目の手順と材料を献立全体にまとめる。"""
    dishes = recipe.get("dishes") or []
    steps, roles = [], []
    ings, missing = [], []
    names = []
    times = []
    composition = []
    calorie_sum = 0
    calorie_found = False

    for dish in dishes:
        if not isinstance(dish, dict):
            continue
        normalize_recipe_step_fields(dish)
        dish.pop("speech_steps", None)
        dish.pop("speech_text", None)
        slot = canonical_slot_name(dish.get("slot")) or dish.get("slot") or "料理"
        dish["slot"] = slot
        if slot not in composition:
            composition.append(slot)
        dish_name = dish.get("recipe_name") or slot
        names.append(dish_name)
        if dish.get("time"):
            times.append(f"{slot} {dish.get('time')}")
        dish_cal = _safe_calorie(dish.get("total_calories") or dish.get("calories"))
        if dish_cal:
            calorie_sum += dish_cal
            calorie_found = True
        for s in dish.get("steps") or []:
            if isinstance(s, dict):
                text = str(s.get("text") or "")
                terms = _normalize_term_explanations(s.get("term_explanations") or [])
            else:
                text = str(s)
                terms = []
            steps.append(
                {
                    "text": f"【{slot}・{dish_name}】{text}",
                    "term_explanations": terms,
                }
            )
            roles.append(slot)
        for ing in dish.get("used_ingredients") or []:
            row = dict(ing) if isinstance(ing, dict) else {"name": str(ing)}
            row["dish"] = slot
            if row.get("quantity") in (None, "") and (
                row.get("used_quantity") in (None, "")
            ):
                name = str(row.get("name") or "")
                if any(key in name for key in ("塩", "こしょう", "胡椒", "ペッパー")):
                    row["quantity"] = "少々"
                    row["display_amount"] = row.get("display_amount") or "少々"
            ings.append(row)
        missing.extend(dish.get("missing_ingredients") or [])

    recipe["dishes"] = dishes
    recipe["composition"] = recipe.get("composition") or composition
    recipe["steps"] = steps
    recipe["step_roles"] = roles
    recipe["used_ingredients"] = ings
    recipe["missing_ingredients"] = missing
    recipe.pop("speech_steps", None)
    recipe.pop("speech_text", None)
    if not recipe.get("recipe_name") and names:
        recipe["recipe_name"] = " ＋ ".join(names)
    if not recipe.get("category"):
        recipe["category"] = " / ".join(composition) if composition else "献立"
    if times:
        recipe["time"] = " / ".join(times)
    top_cal = _safe_calorie(recipe.get("total_calories") or recipe.get("calories"))
    if top_cal:
        recipe["total_calories"] = top_cal
    elif calorie_found:
        recipe["total_calories"] = calorie_sum
    else:
        recipe["total_calories"] = int(recipe.get("total_calories") or 0)

    by_slot = {d.get("slot"): d for d in dishes if isinstance(d, dict)}
    recipe["main"] = by_slot.get("主菜")
    recipe["side"] = by_slot.get("副菜")
    return recipe

def _dish_from_mapping(raw, slot):
    dish = dict(raw)
    dish["slot"] = slot
    return normalize_recipe_step_fields(dish)

def collect_dishes_from_recipe(recipe):
    """dishes 配列、日本語キー、main/side のどれからでも品目リストを作る"""
    wanted = normalize_slot_list(recipe.get("composition"))
    dishes = []
    seen_slots = set()

    raw_list = recipe.get("dishes")
    if isinstance(raw_list, list):
        for item in raw_list:
            if not isinstance(item, dict):
                continue
            slot = canonical_slot_name(item.get("slot") or item.get("type") or item.get("kind"))
            if not slot:
                if len(dishes) < len(wanted):
                    slot = wanted[len(dishes)]
                elif len(dishes) < len(MEAL_SLOT_OPTIONS):
                    slot = MEAL_SLOT_OPTIONS[len(dishes)]
                else:
                    slot = "主菜"
            dishes.append(_dish_from_mapping(item, slot))
            seen_slots.add(slot)

    for slot, aliases in MEAL_SLOT_ALIASES.items():
        if slot in seen_slots:
            continue
        found = None
        for key in aliases:
            val = recipe.get(key)
            if isinstance(val, dict) and (
                val.get("recipe_name") or val.get("steps") or val.get("used_ingredients")
            ):
                found = val
                break
        if found:
            dishes.append(_dish_from_mapping(found, slot))
            seen_slots.add(slot)

    if not dishes:
        dishes.append(
            _dish_from_mapping(
                {
                    "recipe_name": recipe.get("recipe_name"),
                    "category": recipe.get("category"),
                    "time": recipe.get("time"),
                    "used_ingredients": list(recipe.get("used_ingredients") or []),
                    "missing_ingredients": list(recipe.get("missing_ingredients") or []),
                    "steps": list(recipe.get("steps") or []),
                    "point": recipe.get("point"),
                },
                "主菜",
            )
        )
    return dishes

def normalize_meal_recipe(recipe):
    """単品・主菜+副菜・可変構成JSONを dishes 配列に正規化する"""
    if not isinstance(recipe, dict):
        return recipe
    recipe["dishes"] = collect_dishes_from_recipe(recipe)
    wanted = normalize_slot_list(recipe.get("composition"))
    if wanted:
        by_slot = {d.get("slot"): d for d in recipe["dishes"]}
        recipe["dishes"] = [by_slot[s] for s in wanted if s in by_slot]
        recipe["composition"] = wanted
    else:
        recipe["composition"] = [d.get("slot") for d in recipe["dishes"] if d.get("slot")]
    recipe = flatten_meal_fields(recipe)
    recipe["included_nutrients"] = _normalize_nutrient_list(
        recipe.get("included_nutrients")
        or recipe.get("含まれる栄養素")
        or recipe.get("includedNutrients")
    )
    recipe["missing_nutrients"] = _normalize_nutrient_list(
        recipe.get("missing_nutrients")
        or recipe.get("不足栄養素")
        or recipe.get("missingNutrients")
    )
    for dish in recipe.get("dishes") or []:
        if isinstance(dish, dict):
            dish["missing_ingredients"] = strip_owned_seasoning_entries(
                dish.get("missing_ingredients")
            )
    recipe["missing_ingredients"] = strip_owned_seasoning_entries(
        recipe.get("missing_ingredients")
    )
    recipe.pop("nutrition_analysis", None)
    recipe.pop("radar", None)
    recipe = sanitize_recipe_amounts(recipe)
    recipe["total_calories"] = _safe_calorie(
        recipe.get("total_calories") or recipe.get("calories")
    )
    image_prompt = str(recipe.get("image_prompt") or "").strip()
    if not image_prompt:
        title = recipe.get("recipe_name") or "Japanese homemade meal"
        image_prompt = (
            f"warm hand-drawn watercolor illustration of {title}, {REALISTIC_WATERCOLOR_STYLE}"
        )
    recipe["image_prompt"] = image_prompt
    suggestion = str(
        recipe.get("nutrition_supplement_suggestion")
        or recipe.get("supplement_suggestion")
        or ""
    ).strip()
    if not suggestion:
        missing = recipe.get("missing_nutrients") or []
        if missing:
            joined = "、".join(missing)
            suggestion = (
                f"{joined} を足したいときは、献立を変えずに "
                "該当する食材を少量追加してください。"
            )
        else:
            suggestion = "特に追加は不要です。この献立でバランスよく摂れています。"
    recipe["nutrition_supplement_suggestion"] = suggestion
    recipe.pop("speech_steps", None)
    recipe.pop("speech_text", None)
    return recipe

def _safe_calorie(raw):
    try:
        if raw in (None, ""):
            return 0
        return max(0, int(round(float(raw))))
    except (TypeError, ValueError):
        return 0


def _score_1_to_5(raw, default=3):
    try:
        return max(1, min(5, int(round(float(raw)))))
    except (TypeError, ValueError):
        return default


def _normalize_nutrition_analysis(raw):
    data = raw if isinstance(raw, dict) else {}
    radar = data.get("radar") if isinstance(data.get("radar"), dict) else data

    def pick(*keys):
        for key in keys:
            if radar.get(key) is not None:
                return radar.get(key)
        return None

    return {
        "protein": _score_1_to_5(pick("protein", "たんぱく質", "protein_score")),
        "fat": _score_1_to_5(pick("fat", "脂質", "fat_score")),
        "carbohydrate": _score_1_to_5(
            pick("carbohydrate", "carbs", "炭水化物", "carbohydrate_score")
        ),
        "vitamins": _score_1_to_5(pick("vitamins", "ビタミン", "vitamin_score")),
        "fiber": _score_1_to_5(
            pick("fiber", "食物繊維", "minerals", "mineral_score")
        ),
        "advice": str(
            data.get("advice") or data.get("comment") or radar.get("advice") or ""
        ).strip(),
    }

def strip_owned_seasoning_entries(items):
    """常備調味料を不足・買い足しリストから除く"""
    kept = []
    for raw in items or []:
        if isinstance(raw, dict):
            name = raw.get("name") or raw.get("item") or ""
        else:
            name = raw
        if is_owned_seasoning(name):
            continue
        kept.append(raw)
    return kept

def _normalize_nutrient_list(raw):
    items = []
    if isinstance(raw, str):
        raw = [p.strip() for p in re.split(r"[,、/／]", raw) if p.strip()]
    if not isinstance(raw, list):
        return []
    seen = set()
    for x in raw:
        if isinstance(x, dict):
            name = str(x.get("name") or x.get("nutrient") or x.get("label") or "").strip()
        else:
            name = str(x or "").strip()
        if name and name not in seen:
            seen.add(name)
            items.append(name)
    return items

def selected_servings():
    prefs = _RECIPE_PREFS.get()
    if prefs is not None:
        return coerce_servings(prefs.servings)
    val = _session_get("recipe_servings") or _session_get("servings") or "2人分"
    return coerce_servings(val)

def servings_calc_instruction():
    """Gemini向け: 『2人分の分量で計算して出力してください』（二重の『人分』を避ける）"""
    m = re.search(r"\d+", selected_servings())
    num = m.group(0) if m else "2"
    return f"{num}人分の分量で計算して出力してください"

def leftover_basic_seasoning_names(owned=None):
    names = list(LEFTOVER_BASIC_SEASONINGS)
    for item in owned or []:
        text = str(item or "").strip()
        if text and text not in names:
            names.append(text)
    return names


def household_custom_prompt_block():
    """世帯カスタムがあるとき、材料に即した代替を促す。"""
    prefs = _RECIPE_PREFS.get()
    custom = list(
        prefs.household_custom
        if prefs is not None
        else (_session_get("household_custom") or [])
    )
    custom = [str(x) for x in custom if str(x).strip()]
    if not custom:
        return None
    return (
        "【世帯カスタム】"
        + "、".join(custom)
        + "。一般論（「醤油を半分に」だけ）は禁止。"
        "この献立の材料名・工程に直接寄せた代替を point に書く。"
        "例: 麻婆豆腐×子供向け→豆板醤は半分（小さじ1）にして甜面醤でまろやかに。"
        "親子丼×高タンパク→卵を1個増やす。鶏もも×高タンパク→同じ分量の鶏むねに替える。"
    )


def leftover_arrange_system_instruction(owned_seasonings=None):
    """残り物アレンジAIのシステム指示。JSON以外を出させない。"""
    basics = "、".join(leftover_basic_seasoning_names(owned_seasonings))
    return f"""あなたは一般家庭の冷蔵庫の残り物を使い切る家庭料理の専門家です。
出力は指定のJSONオブジェクトのみ。説明文・前置き・Markdown・コードフェンスは禁止です。
タイマー機能の説明は不要。手順テキストだけを書く。

【入力食材の厳格な尊重】
- ユーザーが指定した「残り物食材」をメインに使う。存在しない特殊な食材や調味料を勝手に追加しない。
- 在庫にも基本調味料にもない材料（トリュフ、ナンプラー、八角、豆板醤、甜面醤、スパイスミックス、チーズの高級品種など）は使わない。missing_ingredients にも入れない。
- 一般家庭に常備されている基本調味料は補填してよい: {basics}。
- 基本調味料は家にある前提なので missing_ingredients に入れない。

{LEFTOVER_SPLIT_RULE}
- 品目が複数あるときは、たんぱく質は主菜、余り野菜は副菜として dishes を分ける。

【極端に食材が少ないとき】
- 「豆腐と納豆だけ」のように1〜2品でも、奇抜な創作料理にしない。
- 実際に作れて美味しい家庭料理にする。例: 豆腐と納豆の香ばしいレンジ包み焼き、納豆おろし豆腐、豆腐ステーキの納豆のせ。
- 電子レンジ・フライパン・鍋など、家にある道具だけで完結させる。

【現実的な調理ステップ】
- 各料理の steps は3〜5個。忙しい日常でサッと作れる手順だけにする。
- 下ごしらえ・加熱・盛り付けを簡潔に。長時間の仕込みや専門技法は書かない。

【トンマナ】
- recipe_name は食欲をそそる魅力的な料理名にする。
- catchcopy は短いフック（「レンジだけで完結」「冷めても美味しい」など）。
- point はワンポイントアドバイスを1文で書く。

{meal_harmony_prompt_block()}
"""


def leftover_recipe_json_schema(slots):
    """Gemini response_json_schema 用。ブレ防止の明示スキーマ。"""
    slots = normalize_slot_list(slots) or list(DEFAULT_MEAL_SLOTS)
    ingredient = {
        "type": "object",
        "properties": {
            "id": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
            "name": {"type": "string"},
            "quantity": {"anyOf": [{"type": "number"}, {"type": "string"}]},
            "unit": {"type": "string"},
            "display_amount": {"type": "string"},
            "category": {"type": "string"},
        },
        "required": ["name"],
    }
    step = {
        "type": "object",
        "properties": {
            "text": {"type": "string"},
            "term_explanations": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "term": {"type": "string"},
                        "explanation": {"type": "string"},
                    },
                    "required": ["term", "explanation"],
                },
            },
        },
        "required": ["text"],
    }
    dish = {
        "type": "object",
        "properties": {
            "slot": {"type": "string", "enum": slots},
            "recipe_name": {"type": "string"},
            "category": {"type": "string"},
            "time": {"type": "string"},
            "total_calories": {"type": "integer"},
            "point": {"type": "string"},
            "used_ingredients": {"type": "array", "items": ingredient},
            "missing_ingredients": {"type": "array", "items": ingredient},
            "steps": {
                "type": "array",
                "minItems": 3,
                "maxItems": 5,
                "items": step,
            },
        },
        "required": [
            "slot",
            "recipe_name",
            "used_ingredients",
            "missing_ingredients",
            "steps",
            "point",
        ],
    }
    return {
        "type": "object",
        "properties": {
            "recipe_name": {"type": "string"},
            "catchcopy": {"type": "string"},
            "point": {"type": "string"},
            "servings": {"type": "string"},
            "time": {"type": "string"},
            "total_calories": {"type": "integer"},
            "composition": {
                "type": "array",
                "items": {"type": "string", "enum": slots},
            },
            "used_leftovers": {"type": "array", "items": {"type": "string"}},
            "dishes": {
                "type": "array",
                "minItems": len(slots),
                "maxItems": len(slots),
                "items": dish,
            },
            "image_prompt": {"type": "string"},
            "included_nutrients": {"type": "array", "items": {"type": "string"}},
            "missing_nutrients": {"type": "array", "items": {"type": "string"}},
            "nutrition_supplement_suggestion": {"type": "string"},
        },
        "required": [
            "recipe_name",
            "catchcopy",
            "point",
            "servings",
            "composition",
            "used_leftovers",
            "dishes",
        ],
    }


def leftover_recipe_json_hint(servings, slots):
    slots = normalize_slot_list(slots) or list(DEFAULT_MEAL_SLOTS)
    composition = json.dumps(slots, ensure_ascii=False)
    return f"""必ず次のJSONオブジェクトだけを返す（Markdown禁止）:
{{
  "recipe_name": "食欲をそそる献立名",
  "catchcopy": "レンジだけで完結",
  "point": "冷めても美味しいのでお弁当にも向きます。",
  "servings": "{servings}",
  "time": "15分",
  "total_calories": 420,
  "composition": {composition},
  "used_leftovers": ["残り物の食材名"],
  "dishes": [
    {{
      "slot": "{slots[0]}",
      "recipe_name": "品目の料理名",
      "category": "和食",
      "time": "10分",
      "total_calories": 280,
      "point": "ワンポイントアドバイス",
      "used_ingredients": [
        {{"id": 1, "name": "食材名", "quantity": 1, "unit": "個", "display_amount": "1個"}}
      ],
      "missing_ingredients": [],
      "steps": [
        {{"text": "手順1", "term_explanations": []}},
        {{"text": "手順2", "term_explanations": []}},
        {{"text": "手順3", "term_explanations": []}}
      ]
    }}
  ],
  "image_prompt": "warm hand-drawn watercolor food illustration, cream background, no text",
  "included_nutrients": ["たんぱく質"],
  "missing_nutrients": [],
  "nutrition_supplement_suggestion": "特に追加は不要です。"
}}
dishes は composition {composition} と同じ件数・同じ slot 順。各 steps は3〜5件。
各 dish の category は献立で統一したジャンル（和食/洋食/中華など）を全品目で同じにする。
{LEFTOVER_SPLIT_RULE}
{meal_harmony_prompt_block()}"""


def _as_step_objects(raw_steps):
    steps = []
    if isinstance(raw_steps, str):
        raw_steps = [
            part.strip()
            for part in re.split(r"[\n。]", raw_steps)
            if part and part.strip()
        ]
    for item in raw_steps or []:
        if isinstance(item, dict):
            text = str(
                item.get("text")
                or item.get("instruction")
                or item.get("step")
                or ""
            ).strip()
            terms = _normalize_term_explanations(
                item.get("term_explanations") or item.get("glossary") or []
            )
        else:
            text = str(item or "").strip()
            text = re.sub(r"^\s*\d+[\.．、)]\s*", "", text)
            terms = []
        if text:
            steps.append({"text": text, "term_explanations": terms})
    return steps[:5]


def _as_ingredient_objects(raw_items):
    items = []
    for raw in raw_items or []:
        if isinstance(raw, dict):
            name = str(raw.get("name") or raw.get("item") or "").strip()
            if not name:
                continue
            row = dict(raw)
            row["name"] = name
            items.append(row)
        else:
            name = str(raw or "").strip()
            if name:
                items.append({"name": name, "quantity": "適量", "unit": "", "display_amount": "適量"})
    return items


def normalize_leftover_recipe_payload(payload, slots, servings):
    """別名キーや単品JSONを、既存の献立JSONへ正規化する。"""
    data = dict(payload or {}) if isinstance(payload, dict) else {}
    slots = normalize_slot_list(slots) or list(DEFAULT_MEAL_SLOTS)
    if not data.get("recipe_name"):
        data["recipe_name"] = str(
            data.get("recipe_title") or data.get("title") or data.get("name") or ""
        ).strip()
    catchcopy = str(data.get("catchcopy") or data.get("hook") or "").strip()
    advice = str(
        data.get("point") or data.get("advice") or data.get("tip") or ""
    ).strip()
    data["catchcopy"] = catchcopy
    combined = "／".join(part for part in (catchcopy, advice) if part)
    data["point"] = combined or advice
    data["servings"] = data.get("servings") or servings
    if not data.get("dishes"):
        steps = _as_step_objects(
            data.get("steps")
            or data.get("instructions")
            or data.get("cooking_steps")
        )
        used = _as_ingredient_objects(
            data.get("used_ingredients")
            or data.get("ingredients")
            or data.get("materials")
        )
        missing = _as_ingredient_objects(data.get("missing_ingredients") or [])
        data["dishes"] = [
            {
                "slot": slots[0] if slots else "主菜",
                "recipe_name": data.get("recipe_name") or "",
                "category": data.get("category") or "和食",
                "time": data.get("time") or data.get("cooking_time") or "",
                "total_calories": data.get("total_calories") or 0,
                "point": data.get("point") or "",
                "used_ingredients": used,
                "missing_ingredients": missing,
                "steps": steps,
            }
        ]
    dishes = []
    for index, dish in enumerate(data.get("dishes") or []):
        if not isinstance(dish, dict):
            continue
        row = dict(dish)
        row["slot"] = canonical_slot_name(row.get("slot")) or (
            slots[index] if index < len(slots) else "主菜"
        )
        if not row.get("recipe_name"):
            row["recipe_name"] = data.get("recipe_name") or row["slot"]
        row["steps"] = _as_step_objects(row.get("steps") or row.get("instructions"))
        row["used_ingredients"] = _as_ingredient_objects(
            row.get("used_ingredients") or row.get("ingredients")
        )
        row["missing_ingredients"] = _as_ingredient_objects(
            row.get("missing_ingredients")
        )
        if not str(row.get("point") or "").strip():
            row["point"] = data.get("point") or ""
        dishes.append(row)
    data["dishes"] = dishes
    data["composition"] = slots
    leftovers = data.get("used_leftovers") or data.get("leftovers") or []
    if isinstance(leftovers, str):
        leftovers = [p.strip() for p in re.split(r"[,、]", leftovers) if p.strip()]
    data["used_leftovers"] = [str(x).strip() for x in leftovers if str(x).strip()]
    if "主菜" in slots and "副菜" in slots:
        data["dishes"] = _ensure_leftover_main_and_side(
            data.get("dishes") or [], data.get("used_leftovers") or []
        )
        data["composition"] = list(slots)
    return data


def _ensure_leftover_main_and_side(dishes, leftover_names):
    """残り物レスキューは主菜+副菜を必須にする。"""
    rows = [dict(d) for d in dishes if isinstance(d, dict)]
    have = {str(d.get("slot") or "") for d in rows}
    if "主菜" not in have and rows:
        rows[0]["slot"] = "主菜"
        have.add("主菜")
    if "副菜" in have:
        return rows
    main_used = []
    if rows:
        for ing in rows[0].get("used_ingredients") or []:
            if isinstance(ing, dict):
                main_used.append(str(ing.get("name") or "").strip())
            else:
                main_used.append(str(ing or "").strip())
    unused = [n for n in leftover_names if n and n not in main_used]
    veg = unused[:3] or leftover_names[-1:]
    side_name = f"{veg[0]}の副菜" if veg else "余り野菜の副菜"
    rows.append(
        {
            "slot": "副菜",
            "recipe_name": side_name,
            "category": (rows[0].get("category") if rows else "和食") or "和食",
            "time": "10分",
            "point": "余り野菜は主菜と分けて、さっと火を通す副菜にする。",
            "used_ingredients": [{"name": n, "quantity": "適量", "unit": ""} for n in veg],
            "missing_ingredients": [],
            "steps": [
                {"text": "余り野菜は食べやすい大きさに切る。", "term_explanations": []},
                {"text": "塩少々と油（またはだし）でさっと加熱する。", "term_explanations": []},
                {"text": "器に盛って主菜と別皿で出す。", "term_explanations": []},
            ],
        }
    )
    return rows


def generate_leftover_rescue_recipe(priority_items, inventory_df, api_key, meal_slots=None, prefs=None):
    """期限間近の食材を優先消費するレシピを Gemini で生成する"""
    if prefs is not None:
        with use_recipe_prefs(prefs):
            return generate_leftover_rescue_recipe(
                priority_items, inventory_df, api_key, meal_slots=meal_slots, prefs=None
            )
    servings = selected_servings()
    slots = list(LEFTOVER_MENU_SLOTS)
    extra = []
    extra.append(servings_calc_instruction())
    extra.append(allergy_ban_prompt_line())
    extra.append(LEFTOVER_SPLIT_RULE)
    extra.append(
        "残り物レスキューは必ず主菜と副菜の2品。期限間近のたんぱく質は主菜、余り野菜は副菜。"
    )
    hh_line = household_custom_prompt_block()
    if hh_line:
        extra.append(hh_line)
    style_line = meal_style_prompt_line()
    if style_line:
        extra.append(style_line)
    extra.extend(diet_constraint_prompt_lines())
    season_line = owned_seasonings_prompt_line()
    if season_line:
        extra.append(season_line)
    staple_line = staple_type_prompt_line(slots)
    if staple_line:
        extra.append(staple_line)
    extra.extend(calorie_skill_feedback_prompt_lines())
    prefs_now = _RECIPE_PREFS.get()
    owned = list(
        (
            prefs_now.owned_seasonings
            if prefs_now is not None
            else _session_get("owned_seasonings")
        )
        or []
    )

    priority_ids = {
        int(p["id"]) for p in (priority_items or []) if p.get("id") is not None
    }
    all_items = [
        {
            "id": int(row["id"]) if pd.notna(row.get("id")) else None,
            "name": row["name"],
            "quantity": row["quantity"],
            "unit": row.get("unit") or "",
            "expiry_date": str(row.get("expiry_date")),
            "priority": (
                int(row["id"]) in priority_ids
                if pd.notna(row.get("id"))
                else False
            ),
        }
        for _, row in inventory_df.iterrows()
    ]
    leftover_names = [
        str(item.get("name") or "").strip()
        for item in (priority_items or [])
        if str(item.get("name") or "").strip()
    ]

    prompt = f"""冷蔵庫の残り物から、今すぐ作れる家庭料理を提案してください。

【残り物食材（必ずメインに使う）】
{json.dumps(priority_items, ensure_ascii=False, default=str)}

【その他の在庫（補助に留める。全部使わなくてよい）】
{json.dumps(all_items, ensure_ascii=False, default=str)}

【条件】
- {composition_instruction(servings, slots)}
- {servings_calc_instruction()}
- 残り物（{ '、'.join(leftover_names) or '優先食材' }）を必ず使い、使い切りに近い形にする。
- {LEFTOVER_SPLIT_RULE}
- 食材が1〜2品でも、奇抜にせず実際に美味しく作れる料理にする。
- 各品目の手順は3〜5ステップ。忙しい日常でサッと作れること。
- 在庫にない特殊食材は足さない。基本調味料のみ補填可。
- 人数: {servings}

【パーソナライズ設定】
{chr(10).join(f"- {line}" for line in extra)}

【回答形式】
{leftover_recipe_json_hint(servings, slots)}
"""
    client = genai.Client(api_key=api_key)
    response = _gemini_generate(
        client,
        prompt,
        spinner_message="残り物からサッと作れる献立を考えています...",
        json_mode=True,
        json_schema=leftover_recipe_json_schema(slots),
        system_instruction=leftover_arrange_system_instruction(owned),
        temperature=0.4,
    )
    recipe = normalize_meal_recipe(
        normalize_leftover_recipe_payload(gemini_response_json(response), slots, servings)
    )
    recipe["servings"] = servings
    recipe["composition"] = slots
    recipe["is_leftover_arrange"] = True
    return apply_inventory_missing(recipe, inventory_df)

def generate_nutrient_boost_recipe(main_recipe, api_key, meal_slots=None, prefs=None):
    """不足栄養素を補う、在庫優先の手軽な追加レシピを生成する"""
    if prefs is not None:
        with use_recipe_prefs(prefs):
            return generate_nutrient_boost_recipe(
                main_recipe, api_key, meal_slots=meal_slots, prefs=None
            )
    servings = (main_recipe or {}).get("servings") or selected_servings()
    if servings not in SERVINGS_OPTIONS:
        servings = selected_servings()
    missing = _normalize_nutrient_list((main_recipe or {}).get("missing_nutrients"))
    slots = [
        s
        for s in normalize_slot_list(meal_slots)
        if s in NUTRIENT_BOOST_SLOT_OPTIONS
    ]
    if not slots:
        slots = ["副菜"]
    main_names = _ingredient_names_from_recipe(main_recipe)
    df_inv = get_inventory()
    inventory_items = [
        {
            "id": int(row["id"]) if pd.notna(row.get("id")) else None,
            "name": row["name"],
            "quantity": row["quantity"],
            "unit": row.get("unit") or "",
            "expiry_date": str(row.get("expiry_date")),
            "category": row.get("category") or "",
        }
        for _, row in df_inv.iterrows()
    ]
    extra = [servings_calc_instruction(), allergy_ban_prompt_line()]
    style_line = meal_style_prompt_line()
    if style_line:
        extra.append(style_line)
    extra.extend(diet_constraint_prompt_lines())
    season_line = owned_seasonings_prompt_line()
    if season_line:
        extra.append(season_line)
    extra.extend(calorie_skill_feedback_prompt_lines())
    extra.append(meal_harmony_prompt_block())
    main_genre = recipe_primary_genre(main_recipe)
    if main_genre:
        extra.append(
            f"直前の主菜ジャンルは「{main_genre}」です。"
            "追加する副菜・汁物・付け合わせも必ず同じジャンルに揃え、"
            "その主菜の定番付け合わせを最優先すること。"
        )

    prompt = f"""プロの栄養士兼料理人として、直前の献立で不足している栄養素を補う【追加の料理】を提案してください。

【不足している栄養素】
{json.dumps(missing, ensure_ascii=False)}

【直前の献立】
名前: {(main_recipe or {}).get("recipe_name") or "無題"}
構成: {json.dumps((main_recipe or {}).get("composition") or [], ensure_ascii=False)}
すでに使う予定の材料: {json.dumps(main_names, ensure_ascii=False)}

【現在の在庫】
{json.dumps(inventory_items, ensure_ascii=False)}

【条件】
- {composition_instruction(servings, slots)}
- dishes は【構成】と同じ品目だけを、同じ順番・同じ slot 名で出力してください。
- 主食・主菜は出さないでください。ユーザーが選んだ副菜・汁物・付け合わせ・デザートだけを作ること。
- 不足栄養素（{ '、'.join(missing) or '全体のバランス' }）を重点的に補うこと。
- 現在の在庫を優先的に使うこと。在庫で足りない材料は missing_ingredients に入れてください（買い物リスト用）。
- 直前の献立ですでに使う予定の材料は、残量が少ない場合は過剰に使わないこと。
- 調理時間は10〜15分以内の手軽なものを優先すること。
- {servings_calc_instruction()}
- servings は "{servings}" にしてください。

【パーソナライズ設定】
{chr(10).join(f"- {line}" for line in extra)}

【回答形式】
{recipe_json_format_instructions(servings, slots)}
"""
    client = genai.Client(api_key=api_key)
    response = _gemini_generate(client, prompt)
    recipe = normalize_meal_recipe(gemini_response_json(response))
    recipe["servings"] = servings
    recipe["composition"] = slots
    recipe = apply_inventory_missing(recipe, df_inv)
    recipe["is_nutrient_boost"] = True
    recipe["boosts_nutrients"] = missing
    if not recipe.get("recipe_name"):
        recipe["recipe_name"] = "栄養補完の一品"
    return recipe

def generate_meal_calendar_with_ai(
    schedule, extra_budget, inventory_df, api_key, free_request=""
):
    """在庫優先・予算内の買い足しで、指定された食事枠だけ献立を生成する"""
    servings = selected_servings()
    items = []
    if inventory_df is not None and not inventory_df.empty:
        for _, row in inventory_df.iterrows():
            items.append(
                {
                    "name": row.get("name"),
                    "quantity": row.get("quantity"),
                    "unit": row.get("unit") or "",
                    "category": row.get("category") or "",
                    "expiry_date": str(row.get("expiry_date") or ""),
                }
            )
    extra = [allergy_ban_prompt_line()]
    extra.extend(diet_constraint_prompt_lines())
    season_line = owned_seasonings_prompt_line()
    if season_line:
        extra.append(season_line)
    extra.append(servings_calc_instruction())
    style_line = meal_style_prompt_line()
    if style_line:
        extra.append(style_line)
    request_text = str(free_request or "").strip()
    if request_text:
        extra.append(f"ユーザーの自由リクエストを最優先で守ること: {request_text}")
    recent_history = []
    try:
        recent_history = [
            {
                "recipe_name": item.get("recipe_name"),
                "ingredients": item.get("ingredients") or [],
                "cooked_at": item.get("cooked_at"),
            }
            for item in (get_recent_cooking_history(days=3, limit=6) or [])
        ]
    except Exception:
        recent_history = []

    required_lines = []
    for day in schedule:
        labels = [lab for key, lab in MEAL_CALENDAR_SLOTS if key in (day.get("meals") or [])]
        day_req = str(day.get("request") or "").strip()
        nth = int(day.get("day_index") or 0) + 1
        head = f"{nth}日目 {day['date']}（{day['weekday']}）"
        if labels:
            line = head + ": " + "・".join(labels)
            if day_req:
                line += f" ／ この日の自由リクエスト: {day_req}"
            required_lines.append(line)
        else:
            required_lines.append(f"{head}: 食事なし（献立不要）")

    prompt = f"""あなたは家庭の献立プランナーです。現在の冷蔵庫在庫を最優先で使い切り、
買い足しは「使える追加予算」以内の最小限にしてください。

【必要な食事枠】チェックが入っている時間帯だけ献立を作ること。外れている枠は作らない。
{chr(10).join(required_lines)}

【人数】{servings}
【使える追加予算】{int(extra_budget)}円（買い足し食材の概算合計がこの金額を超えないこと）

【現在の在庫】
{json.dumps(items, ensure_ascii=False)}

【直近の調理履歴】
{json.dumps(recent_history, ensure_ascii=False)}

【自由リクエスト】
{request_text or "（指定なし）"}

【条件】
{chr(10).join(f"- {line}" for line in extra) if extra else "- 特になし"}
- 【必要な食事枠】に書かれた食事だけを提案すること。記載のない朝/昼/晩は JSON に null を入れるか省略する。
- 在庫にある食材をできるだけ使い、賞味期限が近いものから優先すること。
- 文脈への配慮: 直前の食事と主食材・主食をずらす。前日が牛肉なら豚肉や鶏肉、前日が麺類ならご飯ものにする。
- 朝（breakfast）または「朝」と書かれた枠は、主菜のボリュームを落とし、消化の良いものを優先する。
- 自由リクエスト（和食メイン、金曜夜はパスタ等）は必ず反映すること。
{meal_harmony_prompt_block()}
- 同じ食事枠（朝/昼/晩）の中ではジャンルを混ぜない。副菜や付け合わせの note にも定番の組み合わせを書くこと。
- 買い足しが必要な食材だけを extra_ingredients に入れること。
- extra_ingredients の estimated_price は日本のスーパーの概算（円の整数）。
- extra_total は extra_ingredients の estimated_price 合計で、{int(extra_budget)} 以下。
- 常備調味料（サラダ油・オリーブオイルを含む、家にあると指定されたもの）は買い足し不要とし、extra_ingredients に入れないこと。
- 「2日目」は上の【必要な食事枠】の2日目を指す。日付と食事枠を取り違えないこと。
- JSONのみで返すこと。Markdownは不要。

【出力形式】
{{
  "summary": "在庫の使い方と予算・リクエストへの一言",
  "extra_total": 0,
  "extra_ingredients": [
    {{"name": "トマト", "quantity": 2, "unit": "個", "category": "農産物（野菜・果物）", "estimated_price": 160}}
  ],
  "days": [
    {{
      "date": "{schedule[0]['date']}",
      "weekday": "{schedule[0]['weekday']}",
      "breakfast": {{"name": "メニュー名", "uses_inventory": ["在庫食材"], "note": "一言"}},
      "lunch": {{"name": "メニュー名", "uses_inventory": ["在庫食材"], "note": "一言"}},
      "dinner": {{"name": "メニュー名", "uses_inventory": ["在庫食材"], "note": "一言"}}
    }}
  ]
}}
"""
    client = genai.Client(api_key=api_key)
    response = _gemini_generate(client, prompt)
    data = parse_gemini_json(response.text)
    if not isinstance(data, dict):
        raise ValueError("献立カレンダーの形式が不正です")
    return normalize_meal_calendar(data, schedule, extra_budget)

def compact_recipe_for_prompt(recipe):
    """修正プロンプト用に、画像・音声など不要なキーを除いた献立JSONを返す。"""
    if not isinstance(recipe, dict):
        return {}
    keep_keys = (
        "recipe_name",
        "catchcopy",
        "point",
        "servings",
        "time",
        "total_calories",
        "composition",
        "used_leftovers",
        "included_nutrients",
        "missing_nutrients",
        "nutrition_supplement_suggestion",
    )
    out = {key: recipe.get(key) for key in keep_keys if key in recipe}
    dishes = []
    for dish in recipe.get("dishes") or []:
        if not isinstance(dish, dict):
            continue
        dishes.append(
            {
                "slot": dish.get("slot"),
                "recipe_name": dish.get("recipe_name"),
                "category": dish.get("category"),
                "time": dish.get("time"),
                "total_calories": dish.get("total_calories"),
                "point": dish.get("point"),
                "used_ingredients": dish.get("used_ingredients") or [],
                "missing_ingredients": dish.get("missing_ingredients") or [],
                "steps": dish.get("steps") or [],
            }
        )
    out["dishes"] = dishes
    return out


def revise_meal_recipe_with_ai(recipe, revision_request, api_key, prefs=None):
    """既存レシピを修正リクエストに沿って再生成する"""
    if prefs is not None:
        with use_recipe_prefs(prefs):
            return revise_meal_recipe_with_ai(
                recipe, revision_request, api_key, prefs=None
            )
    servings = (recipe or {}).get("servings") or selected_servings()
    if servings not in SERVINGS_OPTIONS:
        servings = selected_servings()
    slots = normalize_slot_list((recipe or {}).get("composition")) or selected_meal_slots("recipe")
    extra = [servings_calc_instruction(), allergy_ban_prompt_line()]
    style_line = meal_style_prompt_line()
    if style_line:
        extra.append(style_line)
    extra.extend(diet_constraint_prompt_lines())
    season_line = owned_seasonings_prompt_line()
    if season_line:
        extra.append(season_line)
    extra.extend(calorie_skill_feedback_prompt_lines())
    extra.append(meal_harmony_prompt_block())
    compact = compact_recipe_for_prompt(recipe)
    prompt = f"""あなたは家庭料理のアシスタントです。既存の献立JSONを、ユーザーの修正リクエストに従って更新してください。
変更不要な部分は残し、指定された箇所は必ず反映した内容に直してください。
リクエストを無視して元の献立をそのまま返すことは禁止です。

【現在の献立】
{json.dumps(compact, ensure_ascii=False, default=str)}

【修正リクエスト】（最優先）
{revision_request}

【条件】
{chr(10).join(f"- {line}" for line in extra)}
- 常備調味料は missing_ingredients に入れないこと。
- 具材変更の場合は used_ingredients / missing_ingredients / steps / point を新しい内容に合わせること。
- 出力は指定のJSONオブジェクトのみ。Markdown・前置き・解説は禁止。

【回答形式】
{leftover_recipe_json_hint(servings, slots)}
"""
    client = genai.Client(api_key=api_key)
    response = _gemini_generate(
        client,
        prompt,
        spinner_message="リクエストに合わせて献立を直しています...",
        json_mode=True,
        json_schema=leftover_recipe_json_schema(slots),
        system_instruction=(
            "出力は指定のJSONオブジェクトのみ。"
            "説明文・前置き・Markdown・コードフェンスは禁止。"
            "ユーザーの修正リクエストは必ず反映する。"
        ),
        temperature=0.4,
    )
    updated = normalize_meal_recipe(
        normalize_leftover_recipe_payload(gemini_response_json(response), slots, servings)
    )
    updated["servings"] = servings
    updated["composition"] = slots
    try:
        updated = apply_inventory_missing(updated, get_inventory())
    except Exception:
        pass
    return updated

_UNSET_CALENDAR_MEAL_NAMES = {
    "",
    "未設定",
    "なし",
    "無し",
    "（予定なし）",
    "予定なし",
    "null",
    "none",
    "None",
}


def compact_calendar_for_prompt(plan):
    """修正プロンプト用に、現在の献立名と具材だけを残したカレンダーJSONを返す。"""
    days = []
    for day in plan.get("days") or []:
        if not isinstance(day, dict):
            continue
        row = {
            "date": day.get("date"),
            "weekday": day.get("weekday"),
            "day_index": day.get("day_index"),
            "day_label": day.get("day_label") or "",
        }
        for key, _label in MEAL_CALENDAR_SLOTS:
            meal = day.get(key)
            if not isinstance(meal, dict):
                continue
            if meal.get("skipped"):
                row[key] = {"name": "（予定なし）", "skipped": True}
                continue
            row[key] = {
                "name": meal.get("name") or "",
                "uses_inventory": list(meal.get("uses_inventory") or []),
                "missing": list(meal.get("missing") or []),
                "note": meal.get("note") or "",
            }
        days.append(row)
    extras = []
    for raw in plan.get("extra_ingredients") or []:
        if isinstance(raw, dict):
            extras.append(
                {
                    "name": raw.get("name"),
                    "quantity": raw.get("quantity"),
                    "unit": raw.get("unit"),
                }
            )
        elif str(raw or "").strip():
            extras.append(str(raw).strip())
    return {
        "summary": plan.get("summary") or "",
        "days": days,
        "extra_ingredients": extras,
    }


def meal_calendar_json_schema():
    """献立カレンダー修正の response_json_schema。"""
    meal_obj = {
        "type": "object",
        "properties": {
            "name": {"type": "string"},
            "uses_inventory": {"type": "array", "items": {"type": "string"}},
            "missing": {"type": "array", "items": {"type": "string"}},
            "note": {"type": "string"},
            "skipped": {"type": "boolean"},
        },
        "required": ["name"],
    }
    extra_item = {
        "type": "object",
        "properties": {
            "name": {"type": "string"},
            "quantity": {"anyOf": [{"type": "number"}, {"type": "string"}]},
            "unit": {"type": "string"},
            "category": {"type": "string"},
            "estimated_price": {"type": "integer"},
        },
        "required": ["name"],
    }
    day_obj = {
        "type": "object",
        "properties": {
            "date": {"type": "string"},
            "weekday": {"type": "string"},
            "day_index": {"type": "integer"},
            "day_label": {"type": "string"},
            "breakfast": meal_obj,
            "lunch": meal_obj,
            "dinner": meal_obj,
        },
        "required": ["date"],
    }
    return {
        "type": "object",
        "properties": {
            "summary": {"type": "string"},
            "extra_total": {"type": "integer"},
            "extra_ingredients": {"type": "array", "items": extra_item},
            "days": {"type": "array", "items": day_obj},
        },
        "required": ["summary", "days", "extra_ingredients"],
    }


def calendar_revise_system_instruction():
    return (
        "あなたは家庭の献立プランナーです。"
        "出力は指定のJSONオブジェクトのみ。説明文・前置き・Markdown・コードフェンスは禁止です。"
        "ユーザーの修正リクエストは必ず反映する。"
        "変更対象以外の日付・時間帯は現在の献立をそのまま残す。"
        "各食事は name, uses_inventory, missing, note を持つ。"
        "date は YYYY-MM-DD で、現在の献立と同じ日付を使う。"
    )


def _calendar_missing_name(raw):
    if isinstance(raw, dict):
        return str(raw.get("name") or "").strip()
    return str(raw or "").strip()


def _lookup_revised_calendar_day(orig, revised_days, position, allow_positional=False):
    date_key = str(orig.get("date") or "")[:10]
    if date_key:
        for day in revised_days:
            if str(day.get("date") or "")[:10] == date_key:
                return day
    orig_idx = orig.get("day_index")
    try:
        orig_idx = int(orig_idx)
    except (TypeError, ValueError):
        orig_idx = None
    orig_label_n = None
    label_match = re.search(r"(\d+)", str(orig.get("day_label") or ""))
    if label_match:
        orig_label_n = int(label_match.group(1))
    if orig_idx is not None or orig_label_n is not None:
        wanted = {n for n in (orig_idx, orig_label_n, position + 1) if n is not None}
        for day in revised_days:
            try:
                rev_idx = int(day.get("day_index"))
            except (TypeError, ValueError):
                rev_idx = None
            rev_label = str(day.get("day_label") or "")
            rev_label_n = None
            match = re.search(r"(\d+)", rev_label)
            if match:
                rev_label_n = int(match.group(1))
            if rev_idx in wanted or rev_label_n in wanted:
                if rev_idx == orig_idx or rev_label_n == orig_label_n or rev_idx == orig_label_n:
                    return day
        for day in revised_days:
            try:
                rev_idx = int(day.get("day_index"))
            except (TypeError, ValueError):
                continue
            if orig_idx is not None and rev_idx == orig_idx:
                return day
            if orig_label_n is not None and rev_idx == orig_label_n:
                return day
        for day in revised_days:
            match = re.search(r"(\d+)", str(day.get("day_label") or ""))
            if not match:
                continue
            n = int(match.group(1))
            if n == orig_idx or n == orig_label_n:
                return day
    if allow_positional and 0 <= position < len(revised_days):
        return revised_days[position]
    return {}


def _merge_calendar_meal(old, new):
    old = old if isinstance(old, dict) else {}
    new = new if isinstance(new, dict) else {}
    if new.get("skipped") and (old.get("skipped") or not str(new.get("name") or "").strip()):
        return dict(old) if old else dict(new)
    name = str(new.get("name") or new.get("menu") or "").strip()
    if name in _UNSET_CALENDAR_MEAL_NAMES:
        return dict(old) if old else {
            "name": "未設定",
            "uses_inventory": [],
            "note": "",
        }
    merged = dict(old)
    merged["name"] = name
    merged["skipped"] = False
    uses = new.get("uses_inventory") or new.get("ingredients")
    if uses not in (None, "", []):
        if isinstance(uses, str):
            uses = [uses]
        merged["uses_inventory"] = [str(x).strip() for x in uses if str(x).strip()]
    if new.get("missing") not in (None, "", []):
        missing = []
        for raw in new.get("missing") or []:
            item = _calendar_missing_name(raw)
            if item:
                missing.append(item)
        if missing:
            merged["missing"] = missing
    note = str(new.get("note") or new.get("point") or "").strip()
    if note:
        merged["note"] = note
    old_name = str(old.get("name") or "").strip()
    if name != old_name:
        if merged.get("master_id") == old.get("master_id"):
            merged.pop("master_id", None)
        merged["source"] = "ai"
        merged.pop("set_parts", None)
        merged.pop("calendar_only", None)
        merged.pop("coverage", None)
        merged.pop("estimated_cost", None)
        merged.pop("eaten", None)
        merged.pop("eaten_at", None)
    return merged


def overlay_calendar_revision(original, revised):
    """AIが省略した枠は既存献立で埋め、日付ずれでも対応づける。"""
    orig_days = [d for d in (original.get("days") or []) if isinstance(d, dict)]
    rev_days = [d for d in (revised.get("days") or []) if isinstance(d, dict)]
    out_days = []
    allow_positional = len(rev_days) == len(orig_days) and len(orig_days) > 0
    for i, orig in enumerate(orig_days):
        src = _lookup_revised_calendar_day(
            orig, rev_days, i, allow_positional=allow_positional
        )
        src = src if isinstance(src, dict) else {}
        day_out = {
            "date": orig.get("date"),
            "weekday": orig.get("weekday"),
            "day_index": orig.get("day_index"),
            "day_label": orig.get("day_label"),
            "request": orig.get("request") or "",
            "meals": orig.get("meals") or [],
        }
        for key, _label in MEAL_CALENDAR_SLOTS:
            old_meal = orig.get(key) if isinstance(orig.get(key), dict) else {}
            new_meal = src.get(key) if isinstance(src.get(key), dict) else {}
            day_out[key] = _merge_calendar_meal(old_meal, new_meal)
        out_days.append(day_out)
    extras = list(revised.get("extra_ingredients") or [])
    if not extras:
        extras = list(original.get("extra_ingredients") or [])
    seen = set()
    for raw in extras:
        name = raw.get("name") if isinstance(raw, dict) else str(raw or "")
        key = _normalize_shopping_name(name)
        if key:
            seen.add(key)
    for day in out_days:
        for key, _label in MEAL_CALENDAR_SLOTS:
            meal = day.get(key) or {}
            for raw in meal.get("missing") or []:
                parsed = parse_shopping_ingredient_entry(raw)
                name = parsed.get("name") or _calendar_missing_name(raw)
                norm = _normalize_shopping_name(name)
                if not name or not norm or norm in seen or is_owned_seasoning(name):
                    continue
                seen.add(norm)
                extras.append(
                    {
                        "name": name,
                        "quantity": parsed.get("quantity") or 1,
                        "unit": parsed.get("unit") or "個",
                        "category": parsed.get("category") or "加工食品・その他",
                    }
                )
    return {
        "summary": str(
            revised.get("summary") or original.get("summary") or "献立を更新しました。"
        ).strip(),
        "days": out_days or rev_days,
        "extra_ingredients": extras,
        "free_request": str(
            revised.get("free_request") or original.get("free_request") or ""
        ),
    }


def _inventory_items_for_calendar_prompt(inventory_df):
    items = []
    src = inventory_df
    if src is None:
        try:
            src = get_inventory()
        except Exception:
            src = None
    if src is None or getattr(src, "empty", True):
        return items
    for _, row in src.iterrows():
        name = str(row.get("name") or "").strip()
        if not name:
            continue
        items.append(
            {
                "name": name,
                "quantity": row.get("quantity"),
                "unit": row.get("unit") or "",
            }
        )
    return items


def _schedule_from_calendar_plan(plan, schedule=None):
    if schedule:
        return schedule
    days = plan.get("days") or []
    out = []
    for i, day in enumerate(days):
        meals = day.get("meals")
        if not meals:
            meals = [
                k
                for k, _ in MEAL_CALENDAR_SLOTS
                if not (day.get(k) or {}).get("skipped")
            ]
        out.append(
            {
                "date": day.get("date"),
                "weekday": day.get("weekday"),
                "day_index": i,
                "meals": meals,
                "request": day.get("request") or "",
            }
        )
    return out


def revise_meal_calendar_with_ai(
    plan,
    revision_request,
    api_key,
    extra_budget=None,
    inventory_df=None,
    schedule=None,
):
    """既存の献立カレンダーを修正リクエストに沿って更新する"""
    plan = plan or {}
    days = plan.get("days") or []
    if not days:
        raise ValueError("更新する献立がありません。")
    schedule = _schedule_from_calendar_plan(plan, schedule)
    if extra_budget is None:
        extra_budget = plan.get("budget") or 0
    extra = [allergy_ban_prompt_line()]
    extra.extend(diet_constraint_prompt_lines())
    season_line = owned_seasonings_prompt_line()
    if season_line:
        extra.append(season_line)
    extra.append(servings_calc_instruction())
    style_line = meal_style_prompt_line()
    if style_line:
        extra.append(style_line)
    index_lines = []
    for i, day in enumerate(days, 1):
        index_lines.append(
            f"{i}日目 = {day.get('date')}（{day.get('weekday')}）"
        )
    first_date = str((days[0] or {}).get("date") or "")
    first_weekday = str((days[0] or {}).get("weekday") or "")
    compact = compact_calendar_for_prompt(plan)
    inv_items = _inventory_items_for_calendar_prompt(inventory_df)
    prompt = f"""あなたは家庭の献立プランナーです。既存の献立カレンダーを、ユーザーの修正リクエストに従って更新してください。
指定された日・食事だけを変え、他は現在の献立をそのまま残してください。
リクエストを無視して同じメニュー名を返すことは禁止です。対象が曖昧なら最終日の夕食を別メニューに変えてください。

【日付の対応】「2日目」はこの対応表の2日目です。days[].date は必ずこの日付を使うこと。
{chr(10).join(index_lines) if index_lines else "（日付なし）"}

【現在の献立カレンダー】
{json.dumps(compact, ensure_ascii=False, default=str)}

【現在の在庫】
{json.dumps(inv_items, ensure_ascii=False, default=str) if inv_items else "（在庫なし）"}

【修正リクエスト】（最優先）
{revision_request}

【条件】
{chr(10).join(f"- {line}" for line in extra) if extra else "- 特になし"}
{meal_harmony_prompt_block()}
- メニュー変更なら、対象枠の name を別の料理名にする。
- 具材・レシピ内容の変更なら、name は残してよいが note と uses_inventory / missing を新しい内容に合わせる。
- 同じ食事枠の中ではジャンルを混ぜない。副菜や付け合わせは定番の組み合わせにする。
- 常備調味料は買い足し不要なので extra_ingredients に入れないこと。
- 買い足し概算の合計は {int(extra_budget)} 円以下。
- 出力はJSONオブジェクトのみ。Markdown・前置きは禁止。

【出力形式】
{{
  "summary": "何をどう変えたかの一言",
  "extra_total": 0,
  "extra_ingredients": [
    {{"name": "トマト", "quantity": 2, "unit": "個", "category": "農産物（野菜・果物）", "estimated_price": 160}}
  ],
  "days": [
    {{
      "date": "{first_date}",
      "weekday": "{first_weekday}",
      "day_index": 1,
      "breakfast": {{"name": "メニュー名", "uses_inventory": ["在庫食材"], "missing": [], "note": "一言"}},
      "lunch": {{"name": "メニュー名", "uses_inventory": ["在庫食材"], "missing": [], "note": "一言"}},
      "dinner": {{"name": "メニュー名", "uses_inventory": ["在庫食材"], "missing": [], "note": "一言"}}
    }}
  ]
}}
days は現在の献立と同じ件数・同じ date にする。
"""
    client = genai.Client(api_key=api_key)
    response = _gemini_generate(
        client,
        prompt,
        spinner_message="リクエストに合わせて献立を直しています...",
        json_mode=True,
        json_schema=meal_calendar_json_schema(),
        system_instruction=calendar_revise_system_instruction(),
        temperature=0.4,
    )
    data = gemini_response_json(response)
    if not isinstance(data, dict):
        raise ValueError("献立カレンダーの形式が不正です")
    merged = overlay_calendar_revision(plan, data)
    updated = normalize_meal_calendar(merged, schedule, extra_budget)
    updated["free_request"] = plan.get("free_request") or revision_request or ""
    if not str(updated.get("summary") or "").strip():
        updated["summary"] = "献立を更新しました。"
    return updated

def normalize_meal_calendar(data, dates, extra_budget):
    extras = []
    seen = set()
    extra_total = 0
    for raw in data.get("extra_ingredients") or []:
        parsed = parse_shopping_ingredient_entry(raw)
        name = parsed.get("name") or ""
        key = _normalize_shopping_name(name)
        if not name or key in seen or is_owned_seasoning(name):
            continue
        seen.add(key)
        if isinstance(raw, dict) and raw.get("estimated_price") not in (None, ""):
            price = parse_price(raw.get("estimated_price"))
        else:
            price = 0
        if price <= 0:
            price = estimate_ingredient_price(
                name, parsed["quantity"], parsed["unit"], parsed.get("category") or ""
            )
        extras.append(
            {
                "name": name,
                "quantity": parsed["quantity"],
                "unit": parsed["unit"],
                "category": parsed.get("category") or "加工食品・その他",
                "estimated_price": price,
            }
        )
        extra_total += price
    days_out = []
    raw_days = [d for d in (data.get("days") or []) if isinstance(d, dict)]
    by_date = {}
    by_index = {}
    for i, d in enumerate(raw_days):
        date_key = str(d.get("date") or "")[:10]
        if len(date_key) == 10 and date_key[4:5] == "-":
            by_date[date_key] = d
        idx = d.get("day_index")
        try:
            idx_int = int(idx)
        except (TypeError, ValueError):
            idx_int = None
        if idx_int is not None:
            by_index[idx_int] = d
        label = str(d.get("day_label") or "")
        match = re.search(r"(\d+)", label)
        if match:
            by_index[int(match.group(1))] = by_index.get(int(match.group(1))) or d
        by_index[i + 1] = by_index.get(i + 1) or d
    for pos, meta in enumerate(dates):
        src = by_date.get(meta["date"])
        if not src:
            nth = int(meta.get("day_index") or 0) + 1
            src = by_index.get(nth)
        if not src and pos < len(raw_days):
            src = raw_days[pos]
        src = src or {}
        wanted = set(meta.get("meals") or ["breakfast", "lunch", "dinner"])
        nth = int(meta.get("day_index") or 0) + 1
        entry = {
            "date": meta["date"],
            "weekday": meta["weekday"],
            "day_index": nth,
            "day_label": f"{nth}日目",
            "request": str(meta.get("request") or "").strip(),
            "meals": list(meta.get("meals") or []),
        }
        for key, _label in MEAL_CALENDAR_SLOTS:
            if key not in wanted:
                entry[key] = {
                    "name": "（予定なし）",
                    "uses_inventory": [],
                    "note": "外食・スキップ",
                    "skipped": True,
                }
                continue
            meal = src.get(key) if isinstance(src.get(key), dict) else {}
            uses = meal.get("uses_inventory") or meal.get("ingredients") or []
            if isinstance(uses, str):
                uses = [uses]
            use_names = []
            for raw in uses:
                item = _calendar_missing_name(raw)
                if item:
                    use_names.append(item)
            slot_meal = {
                "name": str(meal.get("name") or meal.get("menu") or "未設定").strip() or "未設定",
                "uses_inventory": use_names,
                "note": str(meal.get("note") or meal.get("point") or "").strip(),
                "skipped": False,
            }
            if meal.get("master_id"):
                slot_meal["master_id"] = meal.get("master_id")
            if meal.get("source"):
                slot_meal["source"] = meal.get("source")
            if meal.get("calendar_only"):
                slot_meal["calendar_only"] = True
            if meal.get("missing"):
                slot_meal["missing"] = [
                    name
                    for name in (
                        _calendar_missing_name(x) for x in (meal.get("missing") or [])
                    )
                    if name
                ]
            if meal.get("coverage") not in (None, ""):
                try:
                    slot_meal["coverage"] = float(meal.get("coverage"))
                except (TypeError, ValueError):
                    pass
            if meal.get("set_parts"):
                slot_meal["set_parts"] = list(meal.get("set_parts") or [])
            if meal.get("estimated_cost") not in (None, ""):
                try:
                    slot_meal["estimated_cost"] = max(0, int(meal.get("estimated_cost")))
                except (TypeError, ValueError):
                    pass
            if meal.get("eaten"):
                slot_meal["eaten"] = True
            if meal.get("eaten_at"):
                slot_meal["eaten_at"] = meal.get("eaten_at")
            entry[key] = slot_meal
        if src.get("estimated_cost") not in (None, ""):
            try:
                entry["estimated_cost"] = max(0, int(src.get("estimated_cost")))
            except (TypeError, ValueError):
                pass
        days_out.append(entry)
    return {
        "summary": str(data.get("summary") or "").strip(),
        "extra_ingredients": extras,
        "extra_total": int(extra_total),
        "budget": int(extra_budget),
        "free_request": str(data.get("free_request") or "").strip(),
        "days": days_out,
    }


def parse_receipt_with_ai(image, api_key):
    """レシート画像から食材JSON配列を抽出する。"""
    image = prepare_image_for_ai(image)
    client = genai.Client(api_key=api_key)
    prompt = f"""
レシート画像から食品・食材のみを抽出し、JSON形式で出力してください。
カテゴリ候補: {", ".join(CATEGORY_LIST)}

レシートに金額が書いてあれば price（円の整数）も抽出してください。不明な場合は 0 にしてください。
origin は次のいずれかだけ: ""（不明）, "国産", "外国産"
- 国産・国内産・日本産・都道府県名＋産（青森県産など）→ 国産
- 外国産・輸入・海外産・外国名＋産（アメリカ産、チリ産など）→ 外国産
- name からは産地の文言を除く（例: りんご（青森県産）→ name:りんご origin:国産）
- 和牛は name に「和牛」を残し origin は 国産
産地が読めないときだけ origin を空文字にしてください。

出力形式:
[
  {{"name": "食材名", "quantity": 1.0, "unit": "個", "category": "農産物（野菜・果物）", "days_to_expiry": 7, "price": 198, "origin": "国産"}}
]
"""
    response = _gemini_generate(client, [image, prompt], is_image=True)
    text = (response.text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-z]*\n", "", text)
        text = re.sub(r"\n```$", "", text)
    data = json.loads(text)
    if not isinstance(data, list):
        raise ValueError("レシート解析結果の形式が不正です")
    return _normalize_parsed_origin_items(data)


def _inventory_item_for_prompt(row, priority=False):
    """数量・単位が空でも has_stock だけで在庫として渡す。"""
    getter = row.get if hasattr(row, "get") else lambda key, default=None: (
        row[key] if key in row else default
    )

    def _present(value):
        if value is None:
            return False
        try:
            if pd.isna(value):
                return False
        except (TypeError, ValueError):
            pass
        if isinstance(value, str) and not value.strip():
            return False
        return True

    item = {
        "name": getter("name", ""),
        "has_stock": True,
        "priority": bool(priority),
    }
    raw_id = getter("id")
    if _present(raw_id):
        try:
            item["id"] = int(raw_id)
        except (TypeError, ValueError):
            item["id"] = raw_id
    if "has_stock" in getattr(row, "index", []) or (
        isinstance(row, dict) and "has_stock" in row
    ):
        flag = getter("has_stock")
        if _present(flag):
            item["has_stock"] = bool(flag)
    if _present(getter("quantity")):
        item["quantity"] = getter("quantity")
    if _present(getter("unit")):
        item["unit"] = getter("unit")
    if _present(getter("expiry_date")):
        item["expiry_date"] = getter("expiry_date")
    return item


def generate_recipe_from_inventory(
    inventory_df,
    api_key,
    genre="指定なし",
    cooking_time="指定なし",
    free_request="",
    selected_ids=None,
    prioritize_expiry=True,
    nutrition_priority_ingredients=None,
    meal_slots=None,
    prefs=None,
):
    """在庫から献立セットを1つ生成する。prefs を渡すと session_state の代わりに使う。"""
    if prefs is not None:
        with use_recipe_prefs(prefs):
            return generate_recipe_from_inventory(
                inventory_df,
                api_key,
                genre=genre,
                cooking_time=cooking_time,
                free_request=free_request,
                selected_ids=selected_ids,
                prioritize_expiry=prioritize_expiry,
                nutrition_priority_ingredients=nutrition_priority_ingredients,
                meal_slots=meal_slots,
                prefs=None,
            )
    selected_ids = set(selected_ids or [])
    servings = selected_servings()
    slots = normalize_slot_list(meal_slots) or selected_meal_slots("recipe")
    time_label = selected_cooking_time(cooking_time)
    target_items = [
        _inventory_item_for_prompt(row, priority=row.get("id") in selected_ids)
        for _, row in inventory_df.iterrows()
    ]
    extra = []
    nut_ings = nutrition_priority_ingredients or []
    if nut_ings:
        extra.append(
            "栄養診断で推奨された次の食材を、在庫にあれば優先的に使ってください: "
            + "、".join(nut_ings)
        )
    personalize_lines = build_personalize_prompt_lines(servings, slots, extra)
    prefs_now = _RECIPE_PREFS.get()
    owned = list(
        (
            prefs_now.owned_seasonings
            if prefs_now is not None
            else _session_get("owned_seasonings")
        )
        or []
    )
    prompt = f"""冷蔵庫の残り物（在庫）から、今すぐ作れる家庭料理の献立を1つ提案してください。

【残り物・在庫リスト】
{json.dumps(target_items, ensure_ascii=False, default=str)}

【条件】
- {composition_instruction(servings, slots)}
- ジャンル: {genre}
- 調理時間: {time_label}（この時間帯に収まる献立にすること）
- 主食タイプ: {selected_staple_type() if "主食" in slots else "（主食なし）"}
- リクエスト: {free_request or "なし"}
- 賞味期限優先: {"賞味期限が近いものを優先" if prioritize_expiry else "特になし"}
- priority: true の食材は必ずメインに使う。
- has_stock が false の食材は使わない。
- 在庫にない特殊食材は足さない。基本調味料のみ補填可。
- 食材が1〜2品でも、奇抜にせず実際に美味しく作れる料理にする。
- 各品目の手順は3〜5ステップ。忙しい日常でサッと作れること。
- quantity / unit が無い食材は「あるもの」として適量で使ってよい。
- {servings_calc_instruction()}
- servings は "{servings}" にしてください。

【パーソナライズ設定】
{chr(10).join(f"- {line}" for line in personalize_lines)}

【回答形式】
{leftover_recipe_json_hint(servings, slots)}
"""
    client = genai.Client(api_key=api_key)
    response = _gemini_generate(
        client,
        prompt,
        spinner_message="残り物からサッと作れる献立を考えています...",
        json_mode=True,
        json_schema=leftover_recipe_json_schema(slots),
        system_instruction=leftover_arrange_system_instruction(owned),
        temperature=0.4,
    )
    recipe = normalize_meal_recipe(
        normalize_leftover_recipe_payload(gemini_response_json(response), slots, servings)
    )
    recipe["servings"] = servings
    recipe["composition"] = slots
    recipe["is_leftover_arrange"] = True
    return apply_inventory_missing(recipe, inventory_df)
