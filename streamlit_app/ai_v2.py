# -*- coding: utf-8 -*-
"""v2 API 用の Gemini 連携。database.py / app_streamlit.py は import しない。"""
from __future__ import annotations

import json
import os
import re

GEMINI_API_KEY_NAME = "GEMINI_API_KEY"
GEMINI_MODEL_NAME = "gemini-3.6-flash"
AI_STUB_ENV = "SMART_KITCHEN_V2_AI_STUB"
AI_GENERIC_ERROR = (
    "AIの応答処理で一時的なエラーが発生しました。時間をおいて再度お試しください。"
)
GEMINI_KEY_MISSING_MSG = "Gemini API Key が未設定です。環境変数 GEMINI_API_KEY を設定してください。"
MEAL_SLOT_OPTIONS = ["主食", "主菜", "副菜", "汁物", "付け合わせ", "デザート"]
DEFAULT_MEAL_SLOTS = ["主菜", "副菜"]
MAX_CALENDAR_DAYS = 5
CALENDAR_SLOT_KEYS = ("breakfast", "lunch", "dinner")
CALENDAR_SLOT_LABELS = {"breakfast": "朝", "lunch": "昼", "dinner": "晩"}
CALENDAR_GENRES = ("和食", "洋食", "中華", "エスニック")
CALENDAR_MOODS = ("ガッツリ", "さっぱり", "時短", "ヘルシー", "こってり")
LEFTOVER_MENU_SLOTS = ("主菜", "副菜")
NIKUJAGA_STUB_INGS = (
    {"name": "じゃがいも", "quantity": 2, "unit": "個"},
    {"name": "玉ねぎ", "quantity": 1, "unit": "個"},
    {"name": "豚肉", "quantity": 150, "unit": "g"},
)
_COOKING_TIME_ALIASES = {
    "15分以内": "15分以内",
    "10分以内": "15分以内",
    "時短": "15分以内",
    "20〜30分": "20〜30分",
    "20-30分": "20〜30分",
    "40分以上": "40分以上",
    "じっくり本格的": "40分以上",
    "指定なし": "20〜30分",
}
_DOTENV_LOADED = False


class GeminiCallError(RuntimeError):
    """Gemini 呼び出し失敗。ユーザーには生の例外文を出さない。"""


def ai_stub_enabled() -> bool:
    return str(os.environ.get(AI_STUB_ENV) or "").strip().lower() in ("1", "true", "yes")


def _load_local_dotenv():
    global _DOTENV_LOADED
    if _DOTENV_LOADED:
        return
    _DOTENV_LOADED = True
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = (
        os.path.join(here, ".env"),
        os.path.join(os.path.dirname(here), ".env"),
    )
    for path in candidates:
        if not os.path.isfile(path):
            continue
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
            continue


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


def get_configured_gemini_key():
    """環境変数と secrets.toml だけを見る。Streamlit / database.py には触らない。"""
    _load_local_dotenv()
    file_key = _gemini_key_from_toml_file()
    if file_key:
        return file_key, "secrets"
    env_key = (os.environ.get(GEMINI_API_KEY_NAME) or "").strip()
    if env_key:
        return env_key, "env"
    return "", "none"


def coerce_cooking_time(value) -> str:
    text = str(value or "").strip()
    if text in _COOKING_TIME_ALIASES:
        return _COOKING_TIME_ALIASES[text]
    if "15" in text or "10" in text:
        return "15分以内"
    if "40" in text or "じっくり" in text:
        return "40分以上"
    return "20〜30分"


def coerce_cooking_skill(value) -> str:
    text = str(value or "").strip()
    if text in ("苦手", "普通", "得意"):
        return text
    return "普通"


def coerce_servings(value) -> str:
    match = re.search(r"\d+", str(value or ""))
    if match:
        return f"{match.group(0)}人分"
    return "2人分"


def normalize_slot_list(slots):
    out = []
    for item in slots or []:
        text = str(item or "").strip()
        if text in MEAL_SLOT_OPTIONS and text not in out:
            out.append(text)
    return out or list(DEFAULT_MEAL_SLOTS)


_TIMER_JSON_KEYS = {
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


def strip_timer_fields(payload):
    if isinstance(payload, list):
        return [strip_timer_fields(item) for item in payload]
    if not isinstance(payload, dict):
        return payload
    return {
        key: strip_timer_fields(value)
        for key, value in payload.items()
        if str(key).strip().lower() not in _TIMER_JSON_KEYS
    }


def parse_gemini_json(text):
    raw = str(text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?", "", raw).strip()
        raw = re.sub(r"```$", "", raw).strip()
    if not raw:
        raise ValueError("AIの応答が空です。")
    start = raw.find("{")
    if start < 0:
        raise ValueError("AIの応答をJSONとして読めませんでした。")
    decoder = json.JSONDecoder()
    obj, _end = decoder.raw_decode(raw[start:])
    return obj


def _stock_items(ingredients):
    items = []
    for raw in ingredients or []:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("name") or "").strip()
        if not name:
            continue
        has_stock = raw.get("has_stock", True)
        if has_stock is False:
            continue
        items.append(
            {
                "id": raw.get("id"),
                "name": name,
                "quantity": raw.get("quantity"),
                "unit": raw.get("unit") or "",
                "has_stock": True,
                "expiry_date": raw.get("expiry_date") or "",
                "category": raw.get("category") or "",
                "priority": bool(raw.get("priority")),
            }
        )
    return items


def apply_inventory_missing(recipe, ingredients):
    """database.py を使わず、リクエスト在庫と名前照合する。"""
    data = dict(recipe or {})
    owned = {item["name"] for item in _stock_items(ingredients)}
    used = data.get("used_ingredients") or []
    missing = []
    for item in used:
        name = item.get("name") if isinstance(item, dict) else str(item)
        name = str(name or "").strip()
        if name and name not in owned:
            row = {"name": name}
            if isinstance(item, dict):
                if item.get("quantity") is not None:
                    row["quantity"] = item.get("quantity")
                if item.get("unit"):
                    row["unit"] = item.get("unit")
            missing.append(row)
    if missing:
        data["missing_ingredients"] = missing
    data.pop("nutrition_analysis", None)
    data.pop("radar", None)
    return data


def _household_flags(payload=None):
    data = payload or {}
    household = data.get("household") or {}
    styles = [str(x) for x in (data.get("meal_styles") or [])]
    blob = " ".join(styles)
    return {
        "kids_mild": bool(household.get("kids_mild")) or any("子供" in x or "マイルド" in x for x in styles),
        "high_protein": bool(household.get("high_protein")) or "タンパク" in blob,
        "low_carb": bool(household.get("low_carb")) or any("糖質" in x or "ロカボ" in x for x in styles),
        "reduce_salt": bool(household.get("reduce_salt")) or "減塩" in blob,
    }


def household_prompt_block(payload=None):
    flags = _household_flags(payload)
    enabled = [key for key, on in flags.items() if on]
    if not enabled:
        return "世帯カスタム: なし。household_advice は空配列。"
    return f"""世帯カスタム: {json.dumps(flags, ensure_ascii=False)}
一般論（「醤油を半分に」だけ）は禁止。この献立の材料名・工程に直接寄せた代替を household_advice に書く。
例:
- 麻婆豆腐×子供向け → 「このレシピの豆板醤は半分（小さじ1）にし、甜面醤でまろやかにする」
- 親子丼×高タンパク → 「このレシピの卵を1個増やす」
- 鶏もも×高タンパク → 「鶏ももを同じ分量の鶏むねに替える」
- 肉じゃが×糖質オフ → 「じゃがいもは1個減らし、こんにゃくを足す」
"""


def stub_household_advice(payload=None, recipe_name="", ingredients=None):
    flags = _household_flags(payload)
    names = []
    for item in ingredients or []:
        if isinstance(item, dict):
            names.append(str(item.get("name") or ""))
        else:
            names.append(str(item or ""))
    blob = recipe_name + " " + " ".join(names)
    advice = []
    if flags.get("kids_mild"):
        if "豆板醤" in blob:
            advice.append("子供向け：このレシピの豆板醤は半分（または小さじ1）にし、甜面醤や味噌でまろやかにしてください。")
        else:
            advice.append("子供向け：この料理の辛み調味料は工程の最後に分け、子供用はだしと塩胡椒だけで整えてください。")
    if flags.get("high_protein"):
        if "卵" in blob:
            advice.append("高タンパク：このレシピの卵を1個増やし、とじ工程でたんぱく質を足してください。")
        elif "鶏もも" in blob:
            advice.append("高タンパク：鶏もも肉を同じ分量の鶏むね肉に替えてください。")
        else:
            advice.append("高タンパク：仕上げに卵を1個落とすか、鶏むねの細切れを50g足してください。")
    if flags.get("low_carb"):
        advice.append("糖質オフ：主食は半分にし、この献立の野菜量を1.5倍にしてください。")
    if flags.get("reduce_salt"):
        advice.append("減塩：このレシピの醤油は分量の半分にし、酢か柑橘で味を立ててください。")
    return advice


def stub_leftover_menu(payload=None):
    payload = payload or {}
    stock = _stock_items(payload.get("ingredients") or [])
    names = [item["name"] for item in stock] or ["玉ねぎ", "豚こま", "にんじん", "豆腐"]
    main_ings = names[: max(1, (len(names) + 1) // 2)]
    side_ings = names[len(main_ings) :] or names[-1:]
    servings = coerce_servings(payload.get("servings"))
    dishes = [
        {
            "slot": "主菜",
            "recipe_name": f"{main_ings[0]}のメイン炒め",
            "category": payload.get("genre") or "和食",
            "time": coerce_cooking_time(payload.get("cooking_time")),
            "total_calories": 380,
            "used_ingredients": [{"name": name, "quantity": 1, "unit": "個"} for name in main_ings],
            "missing_ingredients": [],
            "steps": [
                {"text": f"{main_ings[0]}を食べやすい大きさに切る"},
                {"text": "フライパンで炒めて味を整える"},
            ],
            "point": "期限間近の食材を主菜の主役にする。他の余りは副菜へ回す。",
        },
        {
            "slot": "副菜",
            "recipe_name": f"{side_ings[0]}の副菜",
            "category": payload.get("genre") or "和食",
            "time": "15分以内",
            "total_calories": 120,
            "used_ingredients": [{"name": name, "quantity": 1, "unit": "個"} for name in side_ings],
            "missing_ingredients": [],
            "steps": [
                {"text": f"{side_ings[0]}を下処理する"},
                {"text": "別の器で和える／蒸す。主菜と同じ鍋にごちゃ混ぜにしない。"},
            ],
            "point": "余り野菜は副菜として独立させる。",
        },
    ]
    used = [{"name": name} for name in names]
    recipe = {
        "recipe_name": f"{main_ings[0]}の主菜と{side_ings[0]}の副菜",
        "servings": servings,
        "composition": list(LEFTOVER_MENU_SLOTS),
        "total_calories": 500,
        "leftover_rescue": True,
        "dishes": dishes,
        "used_ingredients": used,
        "missing_ingredients": [],
        "steps": [step for dish in dishes for step in dish["steps"]],
        "time": coerce_cooking_time(payload.get("cooking_time")),
        "category": payload.get("genre") or "和食",
        "point": "期限間近の食材を1品に混ぜず、主菜と副菜に分けています。",
        "household_advice": stub_household_advice(payload, dishes[0]["recipe_name"], used),
        "is_stub": True,
    }
    return strip_timer_fields(apply_inventory_missing(recipe, payload.get("ingredients") or []))


def stub_generate_recipe(payload=None):
    payload = payload or {}
    if payload.get("leftover_rescue"):
        return stub_leftover_menu(payload)
    stock = _stock_items(payload.get("ingredients") or [])
    names = [item["name"] for item in stock] or ["玉ねぎ", "豚こま"]
    servings = coerce_servings(payload.get("servings"))
    slots = normalize_slot_list(payload.get("meal_slots"))
    if payload.get("leftover_rescue") or len(slots) < 2:
        slots = list(LEFTOVER_MENU_SLOTS) if payload.get("leftover_rescue") else slots
    main_name = names[0]
    used = [{"name": name, "quantity": "適量", "unit": ""} for name in names[:4]]
    recipe = {
        "recipe_name": f"{main_name}の炒め物",
        "servings": servings,
        "composition": slots,
        "total_calories": 520,
        "image_prompt": "",
        "nutrition_supplement_suggestion": "",
        "included_nutrients": ["たんぱく質"],
        "missing_nutrients": [],
        "dishes": [
            {
                "slot": slots[0] if slots else "主菜",
                "recipe_name": f"{main_name}の炒め物",
                "category": payload.get("genre") or "和食",
                "time": coerce_cooking_time(payload.get("cooking_time")),
                "total_calories": 420,
                "used_ingredients": used,
                "missing_ingredients": [],
                "steps": [
                    {"text": f"{main_name}を食べやすい大きさに切る"},
                    {"text": "フライパンで炒め、調味料で味を整える"},
                    {"text": "器に盛る"},
                ],
                "point": "在庫の食材を優先して使っています。",
            }
        ],
        "used_ingredients": [{"name": name} for name in names[:4]],
        "missing_ingredients": [],
        "steps": [
            {"text": f"{main_name}を切る"},
            {"text": "炒めて味を整える"},
        ],
        "time": coerce_cooking_time(payload.get("cooking_time")),
        "category": payload.get("genre") or "和食",
        "point": "テスト用のスタブ献立です。",
        "household_advice": stub_household_advice(payload, f"{main_name}の炒め物", used),
        "is_stub": True,
    }
    return strip_timer_fields(apply_inventory_missing(recipe, payload.get("ingredients") or []))


def stub_analyze_nutrition(payload=None):
    del payload
    return {
        "score": 82,
        "summary": "たんぱく質と主食のバランスが取れています。",
        "good_points": ["たんぱく質が十分", "野菜も含まれている"],
        "lacking_nutrients": ["食物繊維"],
        "recommended_ingredients": [],
        "age_group_advice": "食物繊維を足すとさらにバランスが良くなります。",
        "advice": "たんぱく質は十分です。食物繊維を含む定番レシピを足すとさらにバランスが良くなります！",
        "nutrition_analysis": {
            "protein": 4,
            "fat": 3,
            "carbohydrate": 3,
            "vitamins": 4,
            "fiber": 3,
            "advice": "野菜の副菜を足すと、さらにバランスが良くなります。",
        },
        "is_stub": True,
    }


def _gemini_generate(api_key, prompt, temperature=0.4):
    try:
        from google import genai
        from google.genai import types
    except ImportError as exc:
        raise GeminiCallError(AI_GENERIC_ERROR) from exc
    client = genai.Client(api_key=api_key)
    config = types.GenerateContentConfig(
        response_mime_type="application/json",
        temperature=temperature,
    )
    try:
        return client.models.generate_content(
            model=GEMINI_MODEL_NAME,
            contents=prompt,
            config=config,
        )
    except Exception as exc:
        raise GeminiCallError(AI_GENERIC_ERROR) from exc


def validate_calendar_days(payload=None):
    """AI献立の日数を最大5日に制限する。"""
    data = payload or {}
    raw = data.get("days", data.get("calendar_days", data.get("day_count")))
    start = data.get("start_date") or ""
    end = data.get("end_date") or ""
    try:
        from database_v2 import clamp_calendar_days

        return clamp_calendar_days(raw, start, end)
    except ImportError:
        n = int(raw or MAX_CALENDAR_DAYS)
        if n < 1:
            raise ValueError("献立日数は1日以上です")
        if n > MAX_CALENDAR_DAYS:
            raise ValueError(f"自動献立カレンダーは最大{MAX_CALENDAR_DAYS}日です")
        return n


def generate_recipe_from_inventory(payload):
    """v1 の献立生成を、v2 から database.py なしで呼び出す。"""
    data = payload or {}
    leftover = bool(data.get("leftover_rescue"))
    if data.get("days") not in (None, "") or data.get("calendar_days") not in (None, "") or data.get("end_date"):
        validate_calendar_days(data)
    stock = _stock_items(data.get("ingredients") or [])
    if not stock:
        raise ValueError("在庫あり（has_stock=true）の食材がありません。")
    if ai_stub_enabled():
        return stub_generate_recipe(payload)
    api_key, _source = get_configured_gemini_key()
    if not api_key:
        raise PermissionError(GEMINI_KEY_MISSING_MSG)
    servings = coerce_servings((payload or {}).get("servings"))
    slots = normalize_slot_list((payload or {}).get("meal_slots"))
    if leftover:
        slots = list(LEFTOVER_MENU_SLOTS)
    cooking_time = coerce_cooking_time((payload or {}).get("cooking_time"))
    cooking_skill = coerce_cooking_skill((payload or {}).get("cooking_skill"))
    owned = list((payload or {}).get("owned_seasonings") or [])
    flags = (payload or {}).get("seasoning_flags") or {}
    if isinstance(flags, dict):
        for key, owned_flag in flags.items():
            if owned_flag and str(key) not in owned:
                owned.append(str(key))
    leftover_rule = ""
    if leftover:
        leftover_rule = """
【残り物レスキュー（必須）】
- 期限間近・priority の食材を1つの料理にごちゃ混ぜにしない。
- 必ず「主菜」と「副菜」の2品以上に分け、dishes 配列で返す。
- 期限間近のたんぱく質は主菜、余り野菜は副菜、というように役割を分ける。
- 1品の鍋に全食材を入れる提案は禁止。
"""
    prompt = f"""冷蔵庫の残り物（在庫）から、今すぐ作れる家庭料理の献立を提案してください。
タイマー機能の説明は不要。手順テキストだけを書く。

【残り物・在庫リスト】
{json.dumps(stock, ensure_ascii=False, default=str)}

【条件】
- 人数: {servings}
- 構成: {json.dumps(slots, ensure_ascii=False)}
- ジャンル: {(payload or {}).get("genre") or "指定なし"}
- 調理時間: {cooking_time}
- 調理スキル: {cooking_skill}
- 主食タイプ: {(payload or {}).get("staple_type") or "指定なし"}
- リクエスト: {(payload or {}).get("free_request") or "なし"}
- アレルギー・NG: {(payload or {}).get("allergies") or "なし"}
- 食事スタイル: {json.dumps((payload or {}).get("meal_styles") or [], ensure_ascii=False)}
- 常備調味料: {json.dumps(owned, ensure_ascii=False)}
- 賞味期限優先: {(payload or {}).get("prioritize_expiry", True)}
- priority: true の食材は必ずメインに使う。
- has_stock が false の食材は使わない。
- 在庫にない特殊食材は足さない。基本調味料のみ補填可。
- 各品目の手順は3〜5ステップ。
{leftover_rule}
{household_prompt_block(payload)}

JSON のみ返す。timer / timer_sec / cook_timer などの調理タイマー項目は出力禁止。
定番レシピと同じ構造にする:
{{
  "recipe_name": "献立名（主菜と副菜が分かる名前）",
  "servings": {servings},
  "leftover_rescue": {str(leftover).lower()},
  "included_nutrients": [],
  "missing_nutrients": [],
  "household_advice": ["この献立の材料・工程に即した具体的な代替"],
  "dishes": [
    {{
      "name": "",
      "role": "main",
      "genre": "",
      "difficulty": "普通",
      "wash_level": 2,
      "cooking_minutes": 20,
      "servings": {servings},
      "nutrition": {{
        "calories": 0,
        "protein_g": 0,
        "fat_g": 0,
        "carbohydrate_g": 0,
        "fiber_g": 0,
        "salt_g": 0
      }},
      "ingredients": [{{"name": "", "quantity": 1, "unit": "個", "is_seasoning": false, "is_required": true}}],
      "seasonings": [{{"name": "しょうゆ", "quantity": null, "unit": "", "is_seasoning": true, "is_required": true}}],
      "steps": [{{"step_no": 1, "instruction": ""}}],
      "point": ""
    }},
    {{
      "name": "",
      "role": "side",
      "genre": "",
      "difficulty": "簡単",
      "wash_level": 1,
      "cooking_minutes": 10,
      "servings": {servings},
      "nutrition": {{
        "calories": 0,
        "protein_g": 0,
        "fat_g": 0,
        "carbohydrate_g": 0,
        "fiber_g": 0,
        "salt_g": 0
      }},
      "ingredients": [{{"name": "", "quantity": 1, "unit": "個", "is_seasoning": false, "is_required": true}}],
      "seasonings": [],
      "steps": [{{"step_no": 1, "instruction": ""}}],
      "point": ""
    }}
  ]
}}
"""
    response = _gemini_generate(api_key, prompt, temperature=0.4)
    recipe = strip_timer_fields(parse_gemini_json(getattr(response, "text", None) or ""))
    if not isinstance(recipe, dict):
        raise GeminiCallError(AI_GENERIC_ERROR)
    recipe["servings"] = servings
    recipe["composition"] = slots
    recipe = ensure_multi_dish_menu(recipe, slots, leftover=leftover)
    if not recipe.get("household_advice"):
        recipe["household_advice"] = stub_household_advice(
            payload,
            str(recipe.get("recipe_name") or ""),
            recipe.get("used_ingredients") or stock,
        )
    return strip_timer_fields(apply_inventory_missing(recipe, (payload or {}).get("ingredients") or []))


def ensure_multi_dish_menu(recipe, slots, leftover=False):
    data = dict(recipe or {})
    dishes = [row for row in (data.get("dishes") or []) if isinstance(row, dict)]
    need_split = leftover or (slots and len(slots) >= 2)
    if need_split and len(dishes) < 2:
        used = list(data.get("used_ingredients") or [])
        mid = max(1, len(used) // 2) if used else 1
        main_name = str(data.get("recipe_name") or "主菜")
        dishes = [
            {
                "slot": "主菜",
                "recipe_name": main_name,
                "used_ingredients": used[:mid] or used,
                "steps": data.get("steps") or [{"text": "主菜を作る"}],
                "point": "期限間近の食材を主菜の主役にする。",
            },
            {
                "slot": "副菜",
                "recipe_name": "余り野菜の副菜",
                "used_ingredients": used[mid:] or used[:1],
                "steps": [{"text": "余り野菜は別の器で和える。主菜と混ぜない。"}],
                "point": "全食材をごちゃ混ぜにしない。",
            },
        ]
    data["dishes"] = dishes
    if leftover:
        data["leftover_rescue"] = True
        data["composition"] = list(LEFTOVER_MENU_SLOTS)
    return data


def analyze_nutrition_balance(payload):
    """v1 の栄養診断を、v2 から database.py なしで呼び出す。"""
    history = list((payload or {}).get("history") or [])
    if not history:
        raise ValueError("診断する調理履歴がありません。")
    if ai_stub_enabled():
        return stub_analyze_nutrition(payload)
    api_key, _source = get_configured_gemini_key()
    if not api_key:
        raise PermissionError(GEMINI_KEY_MISSING_MSG)
    profile = (payload or {}).get("profile") or {}
    styles = list((payload or {}).get("meal_styles") or [])
    prompt = f"""あなたは管理栄養士です。以下の調理履歴から栄養バランスを診断してください。
医療診断ではなく食事の目安です。JSON のみ返してください。

【プロフィール】
- 性別: {profile.get("gender") or "未設定"}
- 年代: {profile.get("age_group") or "未設定"}
- 活動量: {profile.get("activity_level") or "未設定"}
- 食事スタイル: {json.dumps(styles, ensure_ascii=False)}

【調理履歴】
{json.dumps(history, ensure_ascii=False, default=str)}

{{
  "score": 75,
  "summary": "総評",
  "good_points": ["良い点"],
  "lacking_nutrients": ["食物繊維"],
  "recommended_ingredients": [],
  "age_group_advice": "この年代向けの助言",
  "advice": "良い点を褒めたうえで、不足栄養を含む定番レシピを足す提案",
  "nutrition_analysis": {{
    "protein": 4,
    "fat": 3,
    "carbohydrate": 3,
    "vitamins": 4,
    "fiber": 3,
    "advice": "肯定的な一文"
  }}
}}
"""
    response = _gemini_generate(api_key, prompt, temperature=0.2)
    data = parse_gemini_json(getattr(response, "text", None) or "")
    if not isinstance(data, dict):
        raise GeminiCallError(AI_GENERIC_ERROR)
    try:
        score = int(round(float(data.get("score", 0))))
    except (TypeError, ValueError):
        score = 0
    data["score"] = max(0, min(100, score))
    data["summary"] = str(data.get("summary") or "").strip()
    data["advice"] = str(data.get("advice") or "").strip()
    data["age_group_advice"] = str(data.get("age_group_advice") or "").strip()
    analysis = data.get("nutrition_analysis") or {}
    if not isinstance(analysis, dict):
        analysis = {}

    def _axis(key):
        try:
            value = int(round(float(analysis.get(key, 3))))
        except (TypeError, ValueError):
            value = 3
        return max(1, min(5, value))

    data["nutrition_analysis"] = {
        "protein": _axis("protein"),
        "fat": _axis("fat"),
        "carbohydrate": _axis("carbohydrate"),
        "vitamins": _axis("vitamins"),
        "fiber": _axis("fiber"),
        "advice": str(analysis.get("advice") or "").strip(),
    }
    for key in ("good_points", "lacking_nutrients", "recommended_ingredients"):
        val = data.get(key) or []
        if isinstance(val, str):
            val = [val]
        data[key] = [str(x).strip() for x in val if str(x).strip()]
    return data


def stub_generate_meal_calendar(payload=None):
    days = validate_calendar_days(payload)
    start = str((payload or {}).get("start_date") or "").strip() or "2026-11-12"
    styles = list((payload or {}).get("meal_styles") or [])
    plan = []
    for index in range(days):
        date_label = start
        try:
            from datetime import date, timedelta

            date_label = (date.fromisoformat(start) + timedelta(days=index)).isoformat()
        except ValueError:
            date_label = f"day-{index + 1}"
        plan.append(
            {
                "date": date_label,
                "day_index": index,
                "breakfast": {
                    "recipe_name": "トーストと卵",
                    "slot": "breakfast",
                    "ingredients": [
                        {"name": "食パン", "quantity": 1, "unit": "枚"},
                        {"name": "卵", "quantity": 1, "unit": "個"},
                    ],
                },
                "lunch": {
                    "recipe_name": "肉じゃが",
                    "slot": "lunch",
                    "master_recipe_id": "nikujaga",
                    "ingredients": [dict(row) for row in NIKUJAGA_STUB_INGS],
                },
                "dinner": {
                    "recipe_name": "肉じゃが",
                    "slot": "dinner",
                    "master_recipe_id": "nikujaga",
                    "ingredients": [dict(row) for row in NIKUJAGA_STUB_INGS],
                },
            }
        )
    return {
        "days": days,
        "max_days": MAX_CALENDAR_DAYS,
        "start_date": start,
        "meal_styles": styles,
        "genres": list((payload or {}).get("genres") or []),
        "moods": list((payload or {}).get("moods") or []),
        "days_plan": plan,
        "is_stub": True,
    }


def generate_meal_calendar(payload):
    """複数日の自動献立。最大5日。"""
    days = validate_calendar_days(payload)
    data = dict(payload or {})
    data["days"] = days
    if ai_stub_enabled():
        return stub_generate_meal_calendar(data)
    api_key, _source = get_configured_gemini_key()
    if not api_key:
        raise PermissionError(GEMINI_KEY_MISSING_MSG)
    styles = list(data.get("meal_styles") or [])
    genres = [str(x) for x in (data.get("genres") or data.get("genre_tags") or []) if str(x).strip()]
    moods = [str(x) for x in (data.get("moods") or data.get("mood_tags") or []) if str(x).strip()]
    tags = [str(x) for x in (data.get("tags") or []) if str(x).strip()]
    stock = _stock_items(data.get("ingredients") or [])
    prompt = f"""あなたは家庭の献立プランナーです。最大{MAX_CALENDAR_DAYS}日分まで献立を作ってください。
{days}日分だけ返してください。6日目以降は作らないこと。
同じ料理を昼と夜に出す場合でも、買い足し材料は1セットとして考えてよい（作り置き前提）。

【日数】{days}（上限 {MAX_CALENDAR_DAYS}）
【開始日】{data.get("start_date") or "未指定"}
【ジャンル（選択式）】{json.dumps(genres, ensure_ascii=False) or "指定なし"}
【気分（選択式）】{json.dumps(moods, ensure_ascii=False) or "指定なし"}
【タグ】{json.dumps(tags, ensure_ascii=False) or "なし"}
【食事スタイル】{json.dumps(styles, ensure_ascii=False)}
【自由リクエスト（任意）】{data.get("free_request") or "なし"}
{household_prompt_block(data)}
【在庫】
{json.dumps(stock, ensure_ascii=False, default=str)}

JSON のみ:
{{
  "days": {days},
  "days_plan": [
    {{
      "date": "YYYY-MM-DD",
      "day_index": 0,
      "breakfast": {{"recipe_name": "", "slot": "breakfast"}},
      "lunch": {{"recipe_name": "", "slot": "lunch"}},
      "dinner": {{"recipe_name": "", "slot": "dinner"}}
    }}
  ]
}}
"""
    response = _gemini_generate(api_key, prompt, temperature=0.4)
    result = parse_gemini_json(getattr(response, "text", None) or "")
    if not isinstance(result, dict):
        raise GeminiCallError(AI_GENERIC_ERROR)
    plan = list(result.get("days_plan") or [])[:days]
    result["days"] = days
    result["max_days"] = MAX_CALENDAR_DAYS
    result["days_plan"] = plan
    result["genres"] = genres
    result["moods"] = moods
    return result


_SLOT_TO_ROLE = {
    "主菜": "main",
    "副菜": "side",
    "主食": "staple",
    "汁物": "soup",
    "デザート": "dessert",
    "付け合わせ": "side",
}


def _catalog_rows(payload):
    rows = []
    for item in (payload or {}).get("catalog") or []:
        if isinstance(item, dict) and (item.get("id") or item.get("recipe_id")):
            rows.append(item)
    return rows


def stub_select_registered_menu(payload=None):
    """登録済みレシピから枠に合うIDだけ返す。新しい手順文は書かない。"""
    data = payload or {}
    catalog = _catalog_rows(data)
    leftover = bool(data.get("leftover_rescue"))
    slots = list(LEFTOVER_MENU_SLOTS) if leftover else normalize_slot_list(data.get("meal_slots"))
    used = set()
    dishes = []
    for slot in slots:
        role = _SLOT_TO_ROLE.get(slot, "main")
        pick = next(
            (
                row
                for row in catalog
                if str(row.get("role") or "") == role and str(row.get("id") or "") not in used
            ),
            None,
        )
        if pick is None:
            pick = next((row for row in catalog if str(row.get("id") or "") not in used), None)
        if pick is None:
            continue
        rid = str(pick.get("id") or pick.get("recipe_id") or "")
        used.add(rid)
        dishes.append({"recipe_id": rid, "role": pick.get("role") or role})
    reason = "在庫と定番レシピの相性から、主菜と副菜を組み合わせました" if leftover else "登録済みの定番レシピから選びました"
    return {
        "dishes": dishes,
        "reason": reason,
        "leftover_rescue": leftover,
        "household_advice": stub_household_advice(data, reason, data.get("ingredients") or []),
        "is_stub": True,
    }


def select_registered_menu(payload=None):
    """AI はレシピ文を書かず、登録済み recipe_id の組み合わせだけ返す。"""
    data = payload or {}
    catalog = _catalog_rows(data)
    if not catalog:
        raise ValueError("定番レシピがありません")
    leftover = bool(data.get("leftover_rescue"))
    if leftover and not _stock_items(data.get("ingredients") or []):
        raise ValueError("在庫あり（has_stock=true）の食材がありません。")
    if ai_stub_enabled():
        return stub_select_registered_menu(data)
    api_key, _source = get_configured_gemini_key()
    if not api_key:
        return stub_select_registered_menu(data)
    slots = list(LEFTOVER_MENU_SLOTS) if leftover else normalize_slot_list(data.get("meal_slots"))
    leftover_rule = ""
    if leftover:
        leftover_rule = """
【残り物レスキュー（必須）】
- ごちゃ混ぜ1品は禁止。必ず主菜1品と副菜1品の recipe_id を返す。
- 新しい料理名や手順は書かない。
"""
    prompt = f"""あなたは家庭の献立プランナーです。
DBに登録済みの定番レシピだけから組み合わせを選んでください。
新しいレシピ名・材料・手順は絶対に書かないこと。

【登録済みレシピ（このID以外は選んではいけない）】
{json.dumps(catalog, ensure_ascii=False, default=str)}

【在庫】
{json.dumps(_stock_items(data.get("ingredients") or []), ensure_ascii=False, default=str)}

【条件】
- 人数: {coerce_servings(data.get("servings"))}
- 欲しい枠: {json.dumps(slots, ensure_ascii=False)}
- ジャンル: {data.get("genre") or "指定なし"}
- リクエスト: {data.get("free_request") or "なし"}
- アレルギー: {data.get("allergies") or "なし"}
{leftover_rule}
{household_prompt_block(data)}

JSON のみ:
{{
  "reason": "組み合わせた理由を一言",
  "leftover_rescue": {str(leftover).lower()},
  "household_advice": ["材料に即した具体的な代替があれば"],
  "dishes": [
    {{"recipe_id": "カタログのid", "role": "main"}}
  ]
}}
"""
    response = _gemini_generate(api_key, prompt, temperature=0.2)
    result = parse_gemini_json(getattr(response, "text", None) or "")
    if not isinstance(result, dict) or not result.get("dishes"):
        return stub_select_registered_menu(data)
    allowed = {str(row.get("id") or "") for row in catalog}
    dishes = []
    for row in result.get("dishes") or []:
        if not isinstance(row, dict):
            continue
        rid = str(row.get("recipe_id") or row.get("id") or "").strip()
        if rid in allowed:
            dishes.append({"recipe_id": rid, "role": row.get("role") or ""})
    if not dishes:
        return stub_select_registered_menu(data)
    result["dishes"] = dishes
    result["reason"] = str(result.get("reason") or "登録済みの定番レシピから選びました")
    return result


def stub_select_calendar_recipes(payload=None):
    data = payload or {}
    catalog = _catalog_rows(data)
    days = int(data.get("days") or 1)
    start = str(data.get("start_date") or "")
    plan = []
    idx = 0
    for day_i in range(max(1, days)):
        date_s = start
        if start:
            try:
                from datetime import date, timedelta

                date_s = (date.fromisoformat(start) + timedelta(days=day_i)).isoformat()
            except ValueError:
                date_s = start
        row = {"date": date_s, "day_index": day_i}
        for key in CALENDAR_SLOT_KEYS:
            pick = catalog[idx % len(catalog)] if catalog else None
            idx += 1
            row[key] = {"recipe_id": str(pick.get("id") or "") if pick else "", "slot": key}
        plan.append(row)
    return {
        "days": days,
        "reason": "登録済みの定番レシピを朝昼晩に割り当てました",
        "days_plan": plan,
        "is_stub": True,
    }


def select_calendar_recipes(payload=None):
    """複数日の献立も登録済み recipe_id の選定のみ。"""
    data = payload or {}
    catalog = _catalog_rows(data)
    if not catalog:
        raise ValueError("定番レシピがありません")
    if ai_stub_enabled():
        return stub_select_calendar_recipes(data)
    api_key, _source = get_configured_gemini_key()
    if not api_key:
        return stub_select_calendar_recipes(data)
    days = int(data.get("days") or 1)
    prompt = f"""あなたは家庭の献立プランナーです。
登録済みレシピのIDだけを選んで {days} 日分の朝昼晩を組んでください。
新しい料理名や手順は書かない。catalog に無い id は使わない。

【登録済みレシピ】
{json.dumps(catalog, ensure_ascii=False, default=str)}

【在庫】
{json.dumps(_stock_items(data.get("ingredients") or []), ensure_ascii=False, default=str)}

【枠ごとの希望】
{json.dumps(data.get("slots") or [], ensure_ascii=False, default=str)}

【開始日】{data.get("start_date") or "未指定"}
{household_prompt_block(data)}

JSON のみ:
{{
  "reason": "組み合わせた理由を一言",
  "days": {days},
  "days_plan": [
    {{
      "date": "YYYY-MM-DD",
      "breakfast": {{"recipe_id": ""}},
      "lunch": {{"recipe_id": ""}},
      "dinner": {{"recipe_id": ""}}
    }}
  ]
}}
"""
    response = _gemini_generate(api_key, prompt, temperature=0.2)
    result = parse_gemini_json(getattr(response, "text", None) or "")
    if not isinstance(result, dict) or not result.get("days_plan"):
        return stub_select_calendar_recipes(data)
    allowed = {str(row.get("id") or "") for row in catalog}
    cleaned = []
    for day_row in list(result.get("days_plan") or [])[:days]:
        if not isinstance(day_row, dict):
            continue
        out = {"date": day_row.get("date") or "", "day_index": day_row.get("day_index")}
        for key in CALENDAR_SLOT_KEYS:
            raw = day_row.get(key) or {}
            rid = ""
            if isinstance(raw, dict):
                rid = str(raw.get("recipe_id") or raw.get("id") or "").strip()
            elif isinstance(raw, str):
                rid = raw.strip()
            out[key] = {"recipe_id": rid if rid in allowed else ""}
        cleaned.append(out)
    result["days_plan"] = cleaned
    result["reason"] = str(result.get("reason") or "登録済みの定番レシピから選びました")
    result["days"] = days
    return result

