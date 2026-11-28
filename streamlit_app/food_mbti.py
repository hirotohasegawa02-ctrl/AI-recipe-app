# -*- coding: utf-8 -*-
"""食のMBTI — 調理履歴と評価から 4軸16タイプを判定する。"""
import html
import os
import re
from collections import Counter
from io import BytesIO
from urllib.parse import quote

from PIL import Image, ImageDraw, ImageFont

PRIVACY_PRIVATE = "非公開"
PRIVACY_TYPE_ONLY = "タイプのみ公開"
PRIVACY_OPTIONS = (PRIVACY_PRIVATE, PRIVACY_TYPE_ONLY)

AXIS_ORDER = (
    ("taste", "S", "A", "味付け", "コク旨・甘め", "さっぱり・酸味"),
    ("style", "F", "C", "調理スタイル", "爆速・手軽", "こだわり・じっくり"),
    ("life", "H", "J", "食生活", "ヘルスケア重視", "美味しさ・満足度重視"),
    ("explore", "R", "E", "挑戦度", "定番・安心派", "アレンジ・冒険派"),
)

LETTER_LABELS = {
    "S": ("Sweet", "コク旨・甘め"),
    "A": ("Acid", "さっぱり・酸味"),
    "F": ("Fast", "爆速・手軽"),
    "C": ("Craft", "こだわり・じっくり"),
    "H": ("Healthy", "ヘルスケア重視"),
    "J": ("Joy", "美味しさ・満足度重視"),
    "R": ("Routine", "定番・安心派"),
    "E": ("Explore", "アレンジ・冒険派"),
}

GROUPS = {
    "passion": {
        "id": "passion",
        "name": "パッション系",
        "tag": "🔴 パッション属性",
        "emoji": "🔥",
        "char_name": "スタミナファイター",
        "color": "#c44536",
        "accent": "#ff7a66",
        "ink": "#fff8f6",
        "panel": "#fff1ee",
    },
    "natural": {
        "id": "natural",
        "name": "ナチュラル系",
        "tag": "🥦 ナチュラル属性",
        "emoji": "🥦",
        "char_name": "みどりの調律師",
        "color": "#2f7a3e",
        "accent": "#8ed16a",
        "ink": "#f4fff4",
        "panel": "#eef8ea",
    },
    "logical": {
        "id": "logical",
        "name": "ロジカル系",
        "tag": "📘 ロジカル属性",
        "emoji": "📘",
        "char_name": "時短ストラテジスト",
        "color": "#1f4f9a",
        "accent": "#7eb6ff",
        "ink": "#f3f8ff",
        "panel": "#eef4ff",
    },
    "healing": {
        "id": "healing",
        "name": "ヒーリング系",
        "tag": "💛 ヒーリング属性",
        "emoji": "💛",
        "char_name": "おうちの太陽",
        "color": "#b8860b",
        "accent": "#ffe07a",
        "ink": "#4a3208",
        "panel": "#fff8e1",
    },
}

FOOD_MBTI_VERSION = 2

# 定番レシピの軸ヒント。辛味は S に統合する。
MASTER_AXIS_HINTS = {
    "ginger-pork": {"S": 2, "F": 1, "J": 1, "R": 1},
    "nikujaga": {"S": 2, "C": 2, "J": 1, "R": 2},
    "tomato-pasta": {"A": 2, "F": 1, "J": 1, "R": 1},
    "curry-rice": {"S": 2, "C": 2, "J": 2, "R": 1},
    "fried-rice": {"S": 1, "F": 2, "J": 1, "R": 1},
    "oyakodon": {"S": 2, "F": 1, "J": 1, "R": 2},
    "hamburger": {"S": 1, "C": 2, "J": 2, "R": 1},
    "mapo-tofu": {"S": 2, "F": 1, "J": 1, "E": 1},
    "vegetable-stirfry": {"A": 1, "F": 2, "H": 2, "R": 1},
    "salmon-salt": {"A": 2, "F": 1, "H": 2, "R": 1},
    "miso-soup": {"S": 1, "F": 2, "H": 1, "R": 2},
    "spinach-ohitashi": {"A": 1, "F": 2, "H": 2, "R": 1},
    "tomato-salad": {"A": 2, "F": 2, "H": 2, "R": 1},
    "kinpira-gobo": {"S": 1, "F": 1, "H": 1, "R": 1},
    "broccoli-salt": {"A": 1, "F": 2, "H": 2, "R": 1},
    "cabbage-shred": {"A": 1, "F": 2, "H": 2, "R": 1},
    "carrot-glace": {"S": 1, "F": 2, "H": 1, "R": 1},
    "quick-natto-rice": {"S": 1, "F": 2, "H": 1, "R": 2},
    "quick-natto-egg": {"S": 1, "F": 2, "H": 1, "R": 1},
    "quick-toast-yogurt": {"A": 1, "F": 2, "H": 1, "R": 1},
    "quick-tamago-kake": {"S": 1, "F": 2, "R": 2},
    "quick-egg-toast": {"S": 1, "F": 2, "R": 1},
    "quick-fried-egg-rice": {"S": 1, "F": 2, "J": 1, "R": 2},
    "quick-yogurt": {"A": 1, "F": 2, "H": 2, "R": 1},
    "quick-toast": {"S": 1, "F": 2, "R": 1},
    "quick-scrambled-egg": {"S": 1, "F": 2, "R": 1},
    "quick-milk-toast": {"S": 1, "F": 2, "R": 1},
    "quick-rice": {"S": 1, "F": 2, "R": 2},
    "quick-fried-egg": {"S": 1, "F": 2, "R": 1},
    "quick-natto": {"S": 1, "F": 2, "H": 1, "R": 1},
    "quick-sausage": {"S": 1, "F": 2, "J": 1, "R": 1},
    "quick-salad": {"A": 2, "F": 2, "H": 2, "R": 1},
    "quick-milk": {"S": 1, "F": 2, "H": 1, "R": 1},
}

_SWEET_KEYS = (
    "甘", "砂糖", "みりん", "味噌", "みそ", "こってり", "コク", "旨", "まろやか",
    "肉じゃが", "親子丼", "生姜焼", "ハンバーグ", "カレー", "照り", "蜂蜜", "みりん",
)
_SPICY_KEYS = ("辛", "激辛", "スパイス", "豆板醤", "麻婆", "カレー", "コチュジャン", "一味", "七味", "花椒")
_ACID_KEYS = (
    "酢", "酸", "さっぱり", "レモン", "柚子", "ゆず", "すだち", "ポン酢", "トマト",
    "サラダ", "塩焼", "おひたし", "塩ゆで", "柑橘",
)
_FAST_KEYS = ("時短", "爆速", "簡単", "手軽", "レンチン", "ワンパン", "炒め")
_CRAFT_KEYS = ("じっくり", "仕込み", "手作り", "煮込み", "発酵", "丁寧", "こだわり")
_HEALTH_KEYS = (
    "サラダ", "野菜", "減塩", "ヘルシー", "ブロッコリー", "おひたし", "豆腐", "鶏むね",
    "ヨーグルト", "きのこ",
)
_JOY_KEYS = ("ガッツリ", "揚げ", "丼", "ラーメン", "ハンバーグ", "カレー", "スタミナ", "ご飯少なめ")
_ROUTINE_KEYS = ("定番", "いつもの", "肉じゃが", "味噌汁", "みそ汁", "白ご飯")
_EXPLORE_KEYS = ("アレンジ", "冒険", "エスニック", "レスキュー", "残り物", "新しい", "スパイス")
_VEG_KEYS = ("野菜", "キャベツ", "ほうれん草", "ブロッコリー", "トマト", "きゅうり", "もやし", "きのこ")
_MEAT_KEYS = ("豚", "牛", "鶏", "ひき肉", "ハンバーグ", "ベーコン")

TYPE_CATALOG = {
    "SFHR": {
        "nickname": "まろやか爆速ヘルシー派",
        "catchcopy": "最短ルートで、やさしい味を毎日の食卓へ。",
        "strengths": ["段取りの神", "続けられる味づくり"],
        "genres": ["和食の定番", "丼もの", "スープ"],
        "advice": "週に1品だけ新しい野菜を足すと、安心感を保ったまま世界が広がります。",
        "char_title": "まろやか短距離走者",
    },
    "SFHE": {
        "nickname": "まろやか爆速ヘルシー派",
        "catchcopy": "時短でも栄養を落とさない、スマートな冒険家。",
        "strengths": ["段取りの神", "PFCの感覚派"],
        "genres": ["炒め物", "サラダボウル", "アレンジ丼"],
        "advice": "いつものソースを1品だけ手作りすると、満足度がぐっと上がります。",
        "char_title": "スマート短距離走者",
    },
    "SCHR": {
        "nickname": "まろやかこだわりヘルシー派",
        "catchcopy": "丁寧に仕込んだ甘みが、家族のペースを整える。",
        "strengths": ["仕込み上手", "ほっこり設計者"],
        "genres": ["煮物", "和定食", "スープ"],
        "advice": "仕込みの一部を冷凍ストックにすると、丁寧さを崩さず平日も楽になります。",
        "char_title": "おうちの太陽",
    },
    "SCHE": {
        "nickname": "まろやか職人ヘルシー派",
        "catchcopy": "からだにやさしい味を、少しずつ新作にしていく職人。",
        "strengths": ["味の調律師", "アイデア仕込み"],
        "genres": ["創作和食", "スパイス煮", "発酵ごはん"],
        "advice": "新しい調味料は1本ずつ試すと、冒険が負担になりません。",
        "char_title": "甘みの職人",
    },
    "SFJR": {
        "nickname": "コク旨爆速満足派",
        "catchcopy": "早い・うまい・満腹。胃袋を掴む天才の王道ルート。",
        "strengths": ["胃袋を掴む天才", "火力の判断力"],
        "genres": ["丼もの", "炒め物", "スタミナ系"],
        "advice": "野菜の一皿を添えるだけで、ガッツリ感を残したまま翌日が楽になります。",
        "char_title": "満腹プロデューサー",
    },
    "SFJE": {
        "nickname": "ガッツリ時短冒険派",
        "catchcopy": "刺激とボリュームを、最短手順で食卓に着地させる。",
        "strengths": ["胃袋を掴む天才", "トレンド嗅覚"],
        "genres": ["中華", "エスニック", "スパイス炒め"],
        "advice": "辛さは仕上げに足すと、家族の好みにも分けやすくなります。",
        "char_title": "炎の短期決戦型",
    },
    "SCJR": {
        "nickname": "ほっこり職人満足派",
        "catchcopy": "時間をかけたコクが、いちばんのおもてなし。",
        "strengths": ["だしの感覚", "家族の胃袋番長"],
        "genres": ["煮込み", "カレー", "ハンバーグ"],
        "advice": "同じ献立でも仕上げの薬味を変えると、定番がマンネリになりません。",
        "char_title": "こっくり職人",
    },
    "SCJE": {
        "nickname": "コク旨こだわり冒険派",
        "catchcopy": "本気のうまみで、誰かの記憶に残る一皿をつくる。",
        "strengths": ["味の設計者", "食卓の演出家"],
        "genres": ["ご褒美ごはん", "創作中華", "スパイスカレー"],
        "advice": "週の大半は定番、週末だけ本気、の配分が長く続きます。",
        "char_title": "美食ファイター",
    },
    "AFHR": {
        "nickname": "さっぱり爆速ヘルシー派",
        "catchcopy": "塩と酸味と野菜で、効率よく整えるクリーンイーター。",
        "strengths": ["引き算の味つけ", "栄養の段取り"],
        "genres": ["サラダ", "焼き魚", "スープ"],
        "advice": "たんぱく質を一品足すと、さっぱり系でも腹持ちが安定します。",
        "char_title": "クリーンランナー",
    },
    "AFHE": {
        "nickname": "スマート野菜冒険派",
        "catchcopy": "軽い口あたりのまま、新しい組み合わせを試す。",
        "strengths": ["旬の案内人", "PFCナビゲーター"],
        "genres": ["マリネ", "ボウルごはん", "ハーブ焼き"],
        "advice": "酸味のソースを2種ストックすると、冒険がとても楽になります。",
        "char_title": "ハーブの冒険者",
    },
    "ACHR": {
        "nickname": "淡麗こだわりヘルシー派",
        "catchcopy": "素材の味を丁寧に引き出す、減塩の職人。",
        "strengths": ["出汁の職人", "素材を見る目"],
        "genres": ["和食", "蒸し料理", "おひたし"],
        "advice": "香草や柑橘を仕上げに使うと、減塩でも満足感が落ちません。",
        "char_title": "淡麗ソムリエ",
    },
    "ACHE": {
        "nickname": "シェフ志向ヘルシー派",
        "catchcopy": "体にやさしいことを、お皿の楽しさまで設計する。",
        "strengths": ["盛りつけ感覚", "バランスの設計者"],
        "genres": ["前菜プレート", "魚料理", "創作サラダ"],
        "advice": "新しい技法は「副菜1品」から入れると、失敗が小さく済みます。",
        "char_title": "緑のシェフ",
    },
    "AFJR": {
        "nickname": "さっぱり爆速グルメ派",
        "catchcopy": "キレのある味を、忙しくても妥協せずに出す。",
        "strengths": ["味のキレ担当", "スピード盛り"],
        "genres": ["パスタ", "焼き魚", "アジアンサラダ"],
        "advice": "主食の量だけ少し増やすと、さっぱり派でも満足度が安定します。",
        "char_title": "キレ味ランナー",
    },
    "AFJE": {
        "nickname": "キレ味時短冒険派",
        "catchcopy": "新しい酸味とスパイスを、平日の15分に圧縮する。",
        "strengths": ["トレンド翻訳者", "スピード実験室"],
        "genres": ["エスニック", "トマト料理", "セビーチェ風"],
        "advice": "いつものたんぱく質に新しいソースを1つ足すだけで十分冒険です。",
        "char_title": "シトラス冒険者",
    },
    "ACJR": {
        "nickname": "淡麗こだわりグルメ派",
        "catchcopy": "うまみは足さず、磨き上げて満腹感をつくる。",
        "strengths": ["引き算の天才", "コース感覚"],
        "genres": ["和食コース", "魚介", "燻製・蒸し"],
        "advice": "ご褒美の一皿を週1で決めておくと、こだわりが疲れに変わりません。",
        "char_title": "磨きたて職人",
    },
    "ACJE": {
        "nickname": "美食クラフト冒険派",
        "catchcopy": "酸と火入れで、記憶に残る一皿を狙いにいく。",
        "strengths": ["食卓の演出家", "火入れの冒険家"],
        "genres": ["創作料理", "ワインに合う一皿", "魚のグリル"],
        "advice": "日常食は引き算、挑戦は週末、と役割を分けると長続きします。",
        "char_title": "美食アルケミスト",
    },
}


def _text_of(*parts):
    chunks = []
    for part in parts:
        if isinstance(part, (list, tuple)):
            chunks.extend(str(x or "") for x in part)
        else:
            chunks.append(str(part or ""))
    return " ".join(chunks)


def _count_keys(text, keys):
    if not text:
        return 0
    return sum(1 for key in keys if key and key in text)


def infer_recipe_deltas(
    name="",
    ingredients=None,
    minutes=None,
    calories=None,
    steps_n=None,
    master_id="",
    genre="",
    source="",
):
    """1件のレシピから 4軸への加算値を返す。"""
    deltas = {letter: 0.0 for letter in "SAFCHJRE"}
    mid = str(master_id or "").strip()
    if mid in MASTER_AXIS_HINTS:
        for letter, value in MASTER_AXIS_HINTS[mid].items():
            deltas[letter] += float(value)
        return deltas
    if mid.startswith("quick-") or mid.startswith("set-") or str(source or "") in {
        "quick_meal",
        "breakfast_set",
    }:
        deltas["F"] += 1.5
        deltas["R"] += 0.8

    text = _text_of(name, ingredients, genre, source)
    sweet = _count_keys(text, _SWEET_KEYS)
    spicy = _count_keys(text, _SPICY_KEYS)
    acid = _count_keys(text, _ACID_KEYS)
    if sweet or spicy:
        deltas["S"] += 1 + 0.4 * (sweet + spicy)
    if acid:
        deltas["A"] += 1 + 0.4 * acid
    if spicy and not acid:
        deltas["S"] += 0.8

    if minutes is not None:
        try:
            mins = int(minutes)
        except (TypeError, ValueError):
            mins = None
        else:
            if mins <= 20:
                deltas["F"] += 1.2
            elif mins >= 30:
                deltas["C"] += 1.2
    if steps_n:
        try:
            n_steps = int(steps_n)
        except (TypeError, ValueError):
            n_steps = 0
        if n_steps <= 3:
            deltas["F"] += 0.6
        elif n_steps >= 6:
            deltas["C"] += 0.6
    deltas["F"] += 0.35 * _count_keys(text, _FAST_KEYS)
    deltas["C"] += 0.35 * _count_keys(text, _CRAFT_KEYS)

    try:
        kcal = float(calories) if calories not in (None, "") else None
    except (TypeError, ValueError):
        kcal = None
    if kcal is not None:
        if kcal <= 400:
            deltas["H"] += 1.1
        elif kcal >= 550:
            deltas["J"] += 1.1
    veg = _count_keys(text, _VEG_KEYS)
    meat = _count_keys(text, _MEAT_KEYS)
    if veg >= 2 and meat == 0:
        deltas["H"] += 1
    if meat >= 1 and veg <= 1:
        deltas["J"] += 0.8
    deltas["H"] += 0.3 * _count_keys(text, _HEALTH_KEYS)
    deltas["J"] += 0.3 * _count_keys(text, _JOY_KEYS)

    deltas["R"] += 0.4 * _count_keys(text, _ROUTINE_KEYS)
    deltas["E"] += 0.5 * _count_keys(text, _EXPLORE_KEYS)
    if "レスキュー" in text or "残り物" in text or str(source or "") in {"leftover", "rescue", "ai"}:
        deltas["E"] += 1.2
    if str(genre or "") in {"エスニック", "その他"}:
        deltas["E"] += 0.6
    if str(genre or "") == "和食":
        deltas["R"] += 0.4
    return deltas


def _pick_letter(score_left, score_right, left, right, default_left=True):
    if score_left > score_right:
        return left
    if score_right > score_left:
        return right
    return left if default_left else right


def assign_group_id(code):
    """16タイプを 4色属性へ分類する。定義のペアを優先し、残りは近い属性へ。"""
    code = str(code or "SFHR")
    taste, style, life, explore = (code + "SFHR")[:4]
    if life == "J" and taste == "S":
        return "passion"
    if life == "H" and taste == "A":
        return "natural"
    if style == "F" and life == "H":
        return "logical"
    if taste == "S" and explore == "R":
        return "healing"
    if style == "F" and life == "J":
        return "logical"
    if life == "J":
        return "passion"
    if taste == "S" and life == "H":
        return "healing"
    if life == "H":
        return "natural"
    return "logical"


def catalog_entry(code):
    entry = TYPE_CATALOG.get(code) or TYPE_CATALOG["SFHR"]
    group = GROUPS[assign_group_id(code)]
    return {
        "code": code,
        "nickname": entry["nickname"],
        "catchcopy": entry["catchcopy"],
        "strengths": list(entry["strengths"]),
        "genres": list(entry["genres"]),
        "advice": entry["advice"],
        "char_title": entry.get("char_title") or group["char_name"],
        "group": group,
    }


def _apply_prefs(scores, prefs):
    prefs = prefs or {}
    custom = list(prefs.get("household_custom") or [])
    health = list(prefs.get("health_styles") or [])
    styles = list(prefs.get("meal_styles") or [])
    skill = str(prefs.get("cooking_skill") or "普通")
    if (
        "減塩意識（塩分控えめ）" in custom
        or "減塩意識" in custom
        or "減塩" in health
        or "減塩" in styles
    ):
        scores["H"] += 2.4
        scores["A"] += 1.2
    if (
        "筋トレ・高タンパク" in custom
        or "筋トレ/高タンパク" in custom
        or any("タンパク" in x for x in health + styles)
    ):
        scores["H"] += 1.8
    if any("カロリー" in x or "ダイエット" in x or "糖質" in x or "脂質" in x for x in health + styles):
        scores["H"] += 1.6
    try:
        limit = int(prefs.get("daily_calorie_limit") or 0)
    except (TypeError, ValueError):
        limit = 0
    if limit > 0:
        scores["H"] += 1.5
    if skill == "苦手":
        scores["F"] += 2.0
    elif skill == "得意":
        scores["C"] += 2.0
    if (
        not health
        and "減塩意識（塩分控えめ）" not in custom
        and "減塩意識" not in custom
        and "筋トレ・高タンパク" not in custom
        and "筋トレ/高タンパク" not in custom
        and limit <= 0
    ):
        scores["J"] += 0.8
    time_pref = str(prefs.get("cooking_time") or "")
    if "15" in time_pref or "時短" in time_pref or time_pref.startswith("15"):
        scores["F"] += 1.0
    if "40" in time_pref or "じっくり" in time_pref:
        scores["C"] += 1.0


def _feedback_taste_delta(item):
    deltas = {letter: 0.0 for letter in "SAFCHJRE"}
    taste = str(item.get("taste_intensity") or item.get("taste") or "")
    portion = str(item.get("portion") or "")
    comment = str(item.get("comment") or "")
    try:
        rating = int(item.get("rating") or 3)
    except (TypeError, ValueError):
        rating = 3
    if "濃" in taste:
        deltas["S"] += 2.0
        deltas["J"] += 0.6
    elif "薄" in taste:
        deltas["A"] += 2.0
        deltas["H"] += 0.4
    if "多" in portion and rating >= 4:
        deltas["J"] += 1.0
    if "少" in portion and rating >= 4:
        deltas["H"] += 0.6
    if any(key in comment for key in _EXPLORE_KEYS):
        deltas["E"] += 1.4
    if any(key in comment for key in _ROUTINE_KEYS):
        deltas["R"] += 0.8
    if any(key in comment for key in _SPICY_KEYS + _SWEET_KEYS):
        deltas["S"] += 0.8
    if any(key in comment for key in _ACID_KEYS):
        deltas["A"] += 0.8
    if rating >= 5:
        scale = 1.2
    elif rating >= 4:
        scale = 1.0
    elif rating <= 2:
        scale = 0.35
    else:
        scale = 0.7
    return {key: value * scale for key, value in deltas.items()}


def _minutes_from_payload(payload, fallback_time=""):
    payload = payload or {}
    raw = payload.get("cooking_time") or payload.get("time") or fallback_time
    try:
        if raw not in (None, ""):
            return int(raw)
    except (TypeError, ValueError):
        pass
    found = re.search(r"(\d+)", str(raw or ""))
    if not found:
        return None
    minutes = int(found.group(1))
    if minutes > 180:
        return None
    return minutes


def classify_cooking_log_flags(recipe=None):
    """調理ログ用の時短・ヘルシー・冒険フラグ。"""
    recipe = recipe or {}
    mid = str(recipe.get("master_id") or "")
    minutes = _minutes_from_payload(recipe)
    source = str(recipe.get("source") or "")
    category = str(recipe.get("category") or recipe.get("genre") or "")
    name = str(recipe.get("recipe_name") or "")
    kcal_raw = recipe.get("total_calories")
    if kcal_raw in (None, ""):
        kcal_raw = recipe.get("calories")
    try:
        kcal = float(kcal_raw) if kcal_raw not in (None, "") else None
    except (TypeError, ValueError):
        kcal = None
    ings = recipe.get("used_ingredients") or recipe.get("ingredients") or []
    ing_names = []
    for ing in ings:
        if isinstance(ing, dict):
            ing_names.append(str(ing.get("name") or ""))
        else:
            ing_names.append(str(ing or ""))
    included = [str(x) for x in (recipe.get("included_nutrients") or [])]
    blob = _text_of(name, category, source, mid, ing_names, included)
    is_quick = (
        (minutes is not None and minutes <= 20)
        or mid.startswith("quick-")
        or mid.startswith("set-")
        or source in {"quick_meal", "breakfast_set"}
        or _count_keys(blob, _FAST_KEYS) > 0
    )
    is_healthy = bool(
        (kcal is not None and kcal <= 400)
        or _count_keys(blob, _HEALTH_KEYS) > 0
        or "食物繊維" in included
    )
    is_adventurous = source in {"ai", "leftover", "rescue"} or _count_keys(blob, _EXPLORE_KEYS) > 0
    return {
        "is_quick": bool(is_quick),
        "is_healthy": bool(is_healthy),
        "is_adventurous": bool(is_adventurous),
    }


def diagnose_food_mbti(
    feedback=None,
    cooking_history=None,
    saved_recipes=None,
    favorite_master_ids=None,
    prefs=None,
    leftover_used=False,
    cooking_logs_summary=None,
):
    """蓄積データから 4文字タイプと属性グループを返す。"""
    scores = {letter: 0.0 for letter in "SAFCHJRE"}
    names = []
    genres = []
    sample_count = 0

    for item in cooking_history or []:
        name = str(item.get("recipe_name") or "")
        ingredients = item.get("ingredients") or []
        master_id = str(item.get("master_id") or "")
        minutes = _minutes_from_payload(item)
        if minutes is None and item.get("is_quick"):
            minutes = 15
        deltas = infer_recipe_deltas(
            name=name,
            ingredients=ingredients,
            minutes=minutes,
            calories=item.get("calories"),
            steps_n=len(item.get("steps") or []) or None,
            master_id=master_id,
            genre=item.get("category") or item.get("genre") or "",
            source=item.get("source") or "cook",
        )
        for key, value in deltas.items():
            scores[key] += value * 2.4
        if name:
            names.append(name)
        if item.get("category") or item.get("genre"):
            genres.append(item.get("category") or item.get("genre"))
        sample_count += 1

    for row in saved_recipes or []:
        details = row.get("details") if isinstance(row.get("details"), dict) else {}
        name = str(row.get("recipe_name") or details.get("recipe_name") or "")
        master_id = str(details.get("master_id") or row.get("master_id") or "")
        ings = details.get("ingredients") or row.get("ingredients") or []
        ing_names = []
        for ing in ings:
            if isinstance(ing, dict):
                ing_names.append(ing.get("name") or "")
            else:
                ing_names.append(str(ing or ""))
        source = str(details.get("source") or row.get("source") or "")
        weight = 2.0 if row.get("is_favorite") else 1.0
        deltas = infer_recipe_deltas(
            name=name,
            ingredients=ing_names,
            minutes=_minutes_from_payload(details, row.get("time")),
            calories=details.get("calories") or row.get("calories"),
            master_id=master_id,
            genre=row.get("category") or details.get("category") or "",
            source=source,
        )
        for key, value in deltas.items():
            scores[key] += value * weight
        if name:
            names.append(name)
        sample_count += 1

    for master_id in favorite_master_ids or []:
        deltas = infer_recipe_deltas(master_id=str(master_id or ""))
        for key, value in deltas.items():
            scores[key] += value * 2.0
        sample_count += 1

    for item in feedback or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("recipe_name") or "")
        master_id = str(item.get("master_id") or "")
        recipe_deltas = infer_recipe_deltas(name=name, master_id=master_id)
        extra = _feedback_taste_delta(item)
        try:
            rating = int(item.get("rating") or 3)
        except (TypeError, ValueError):
            rating = 3
        weight = 1.1 if rating >= 4 else 0.7
        for key in scores:
            scores[key] += recipe_deltas.get(key, 0) * weight + extra.get(key, 0)
        if name:
            names.append(name)
        sample_count += 1

    if leftover_used:
        scores["E"] += 1.6
        sample_count += 1

    if cooking_logs_summary and not cooking_history:
        sample_count += apply_cooking_logs_summary(scores, cooking_logs_summary)

    if names:
        uniq = len(set(names))
        ratio = uniq / max(len(names), 1)
        if len(names) >= 3 and ratio <= 0.45:
            scores["R"] += 2.2
        elif len(names) >= 3 and ratio >= 0.75:
            scores["E"] += 2.2
        counts = Counter(names)
        _top_name, top_c = counts.most_common(1)[0]
        if top_c >= 3 and top_c / len(names) >= 0.4:
            scores["R"] += 1.6
    if len(set(genres)) >= 3:
        scores["E"] += 1.2
    elif len(set(genres)) == 1 and len(genres) >= 3:
        scores["R"] += 0.8

    _apply_prefs(scores, prefs)
    return _finalize_diagnosis(scores, sample_count)


def _finalize_diagnosis(scores, sample_count=0):
    """スコアから 4文字タイプ・属性・軸内訳を組み立てる。"""
    scores = {letter: float(scores.get(letter) or 0.0) for letter in "SAFCHJRE"}
    try:
        n = int(sample_count or 0)
    except (TypeError, ValueError):
        n = 0
    code = (
        _pick_letter(scores["S"], scores["A"], "S", "A", True)
        + _pick_letter(scores["F"], scores["C"], "F", "C", True)
        + _pick_letter(scores["H"], scores["J"], "H", "J", True)
        + _pick_letter(scores["R"], scores["E"], "R", "E", True)
    )
    entry = catalog_entry(code)
    if n >= 5:
        confidence = "high"
    elif n >= 2:
        confidence = "mid"
    else:
        confidence = "low"
    axis = {}
    index_of = {"taste": 0, "style": 1, "life": 2, "explore": 3}
    for key, left, right, label, left_name, right_name in AXIS_ORDER:
        axis[key] = {
            "key": key,
            "label": label,
            "left": left,
            "right": right,
            "left_name": left_name,
            "right_name": right_name,
            "left_score": round(scores[left], 2),
            "right_score": round(scores[right], 2),
            "picked": entry["code"][index_of[key]],
        }
    result = dict(entry)
    result.update(
        {
            "scores": {k: round(v, 2) for k, v in scores.items()},
            "axis": axis,
            "confidence": confidence,
            "sample_count": n,
            "provisional": n < 2,
        }
    )
    return result


def _normalize_favorite_id(value):
    text = str(value or "").strip()
    if not text:
        return ""
    hyphen = text.replace("_", "-")
    if hyphen in MASTER_AXIS_HINTS:
        return hyphen
    return text


def apply_taste_preferences(scores, preferences):
    """自己申告の4軸ラベルをスコアへ足す。"""
    prefs = preferences or {}
    pairs = (
        ("seasoning", "S", "A", ("コク", "甘"), ("さっ", "酸")),
        ("cooking_style", "F", "C", ("爆速", "手軽"), ("こだわり", "じっくり")),
        ("health_priority", "H", "J", ("ヘルスケア", "健康"), ("美味しさ", "満足")),
        ("adventure_level", "R", "E", ("定番", "安心"), ("冒険", "アレンジ")),
    )
    for key, left, right, left_keys, right_keys in pairs:
        text = str(prefs.get(key) or "")
        if any(token in text for token in left_keys):
            scores[left] += 3.2
        elif any(token in text for token in right_keys):
            scores[right] += 3.2
    return scores


def apply_cooking_logs_summary(scores, summary):
    """調理回数の要約をスコアへ足し、サンプル件数を返す。"""
    summary = summary or {}

    def _count(name):
        try:
            return max(0, int(summary.get(name) or 0))
        except (TypeError, ValueError):
            return 0

    total = _count("total_cooked")
    quick = _count("quick_recipes_count")
    healthy = _count("healthy_recipes_count")
    adventurous = _count("adventurous_recipes_count")
    scores["F"] += quick * 0.9
    scores["C"] += max(total - quick, 0) * 0.35
    scores["H"] += healthy * 0.9
    scores["J"] += max(total - healthy, 0) * 0.25
    scores["E"] += adventurous * 1.1
    scores["R"] += max(total - adventurous, 0) * 0.35
    return max(total, quick + healthy + adventurous)


def diagnose_from_calculation_input(
    taste_preferences=None,
    cooking_logs_summary=None,
    favorites=None,
    user_id="",
):
    """API / ネイティブアプリ用。自己申告・調理要約・お気に入りから判定する。"""
    scores = {letter: 0.0 for letter in "SAFCHJRE"}
    sample_count = 0
    apply_taste_preferences(scores, taste_preferences)
    if any(str((taste_preferences or {}).get(key) or "") for key in (
        "seasoning",
        "cooking_style",
        "health_priority",
        "adventure_level",
    )):
        sample_count += 2
    sample_count += apply_cooking_logs_summary(scores, cooking_logs_summary)
    favorite_ids = []
    for raw in favorites or []:
        mid = _normalize_favorite_id(raw)
        if not mid:
            continue
        favorite_ids.append(mid)
        deltas = infer_recipe_deltas(master_id=mid, name=mid)
        for key, value in deltas.items():
            scores[key] += value * 2.0
        sample_count += 1
    result = _finalize_diagnosis(scores, sample_count)
    result["user_id"] = str(user_id or "")
    result["favorites"] = favorite_ids
    return result


def calculation_result_payload(result):
    """判定結果を JSON 互換の dict にする。"""
    result = dict(result or {})
    group = result.get("group") or {}
    if isinstance(group, dict):
        result["group"] = {
            "id": group.get("id") or "",
            "name": group.get("name") or "",
            "tag": group.get("tag") or "",
            "emoji": group.get("emoji") or "",
            "char_name": group.get("char_name") or "",
            "color": group.get("color") or "",
            "accent": group.get("accent") or "",
            "ink": group.get("ink") or "",
            "panel": group.get("panel") or "",
        }
    code = str(result.get("code") or "")
    result["letters"] = [
        {
            "letter": ch,
            "en": LETTER_LABELS.get(ch, ("", ""))[0],
            "ja": LETTER_LABELS.get(ch, ("", ""))[1],
        }
        for ch in code
    ]
    return result


def share_card_text(result, privacy=PRIVACY_TYPE_ONLY):
    """タイプのみのシェア文。履歴や個人情報は含めない。"""
    del privacy
    result = result or {}
    group = result.get("group") or {}
    lines = [
        "【食のMBTI】" + str(result.get("code") or ""),
        str(result.get("nickname") or ""),
        str(group.get("tag") or ""),
        str(result.get("catchcopy") or ""),
        "",
        "#食のMBTI #SmartKitchenAI",
    ]
    return "\n".join(line for line in lines if line is not None)


def share_intent_url(text):
    if not text:
        return ""
    return "https://twitter.com/intent/tweet?text=" + quote(text)


def axis_bar_html(axis_row):
    left = max(float(axis_row.get("left_score") or 0), 0.0)
    right = max(float(axis_row.get("right_score") or 0), 0.0)
    total = left + right
    if total <= 0:
        left_pct, right_pct = 50.0, 50.0
    else:
        left_pct = 100.0 * left / total
        right_pct = 100.0 - left_pct
    picked = axis_row.get("picked")
    left_letter = html.escape(str(axis_row.get("left") or ""))
    right_letter = html.escape(str(axis_row.get("right") or ""))
    label = html.escape(str(axis_row.get("label") or ""))
    left_name = html.escape(str(axis_row.get("left_name") or ""))
    right_name = html.escape(str(axis_row.get("right_name") or ""))
    left_cls = "is-picked" if picked == axis_row.get("left") else ""
    right_cls = "is-picked" if picked == axis_row.get("right") else ""
    return (
        f'<div class="mbti-axis">'
        f'<div class="mbti-axis-label">{label}</div>'
        f'<div class="mbti-axis-names">'
        f'<span class="{left_cls}">{left_letter} {left_name}</span>'
        f'<span class="{right_cls}">{right_letter} {right_name}</span>'
        f"</div>"
        f'<div class="mbti-axis-track">'
        f'<span class="left" style="width:{left_pct:.1f}%"></span>'
        f'<span class="right" style="width:{right_pct:.1f}%"></span>'
        f"</div></div>"
    )


def type_card_html(result):
    result = result or catalog_entry("SFHR")
    group = result.get("group") or GROUPS["healing"]
    gid = html.escape(str(group.get("id") or "healing"))
    code = html.escape(str(result.get("code") or ""))
    nick = html.escape(str(result.get("nickname") or ""))
    tag = html.escape(str(group.get("tag") or ""))
    catch = html.escape(str(result.get("catchcopy") or ""))
    emoji = html.escape(str(group.get("emoji") or "💛"))
    char_title = html.escape(str(result.get("char_title") or group.get("char_name") or ""))
    kicker = "FOOD MBTI"
    return (
        f'<div class="mbti-card {gid}">'
        f'<div class="mbti-kicker">{kicker}</div>'
        f'<div class="mbti-code">{code}</div>'
        f'<div class="mbti-nick">{nick}</div>'
        f'<div class="mbti-tag">{tag}</div>'
        f'<div class="mbti-catch">{catch}</div>'
        f'<div class="mbti-char-mini">{emoji} {char_title}</div>'
        f"</div>"
    )


def character_frame_html(result):
    result = result or catalog_entry("SFHR")
    group = result.get("group") or GROUPS["healing"]
    gid = html.escape(str(group.get("id") or "healing"))
    emoji = html.escape(str(group.get("emoji") or "💛"))
    title = html.escape(str(result.get("char_title") or group.get("char_name") or ""))
    return (
        f'<div class="mbti-char-frame {gid}">'
        f'<div class="mbti-char-emoji">{emoji}</div>'
        f'<div class="mbti-char-caption">{title}</div>'
        f"</div>"
    )


def _asset_dir():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "food_mbti")


def character_image_path(group_id):
    """属性カラーのキャラ枠PNG。無ければその場でプレースホルダを作る。"""
    gid = str(group_id or "healing")
    if gid not in GROUPS:
        gid = "healing"
    folder = _asset_dir()
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{gid}.png")
    if os.path.isfile(path):
        return path
    _write_character_placeholder(path, gid)
    return path if os.path.isfile(path) else ""


def ensure_character_placeholders():
    for gid in GROUPS:
        character_image_path(gid)


def _hex_rgb(value, fallback=(200, 200, 200)):
    text = str(value or "").lstrip("#")
    if len(text) != 6:
        return fallback
    try:
        return tuple(int(text[i : i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return fallback


def _write_character_placeholder(path, group_id):
    group = GROUPS[group_id]
    bg = _hex_rgb(group["accent"])
    body = _hex_rgb(group["color"])
    size = 640
    img = Image.new("RGB", (size, size), bg)
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([36, 36, 604, 604], radius=72, fill=body)
    draw.ellipse([150, 110, 490, 450], fill=(255, 252, 245))
    if group_id == "passion":
        draw.polygon([(320, 70), (470, 260), (170, 260)], fill=(255, 214, 170))
    elif group_id == "natural":
        draw.ellipse([240, 70, 400, 210], fill=(168, 216, 140))
        draw.ellipse([180, 120, 310, 250], fill=(120, 176, 96))
        draw.ellipse([330, 120, 460, 250], fill=(120, 176, 96))
    elif group_id == "logical":
        draw.rounded_rectangle([210, 80, 430, 210], radius=18, fill=(210, 230, 255))
        draw.rectangle([240, 150, 270, 200], fill=body)
        draw.rectangle([300, 130, 330, 200], fill=body)
        draw.rectangle([360, 110, 390, 200], fill=body)
    else:
        draw.ellipse([250, 70, 390, 210], fill=(255, 236, 150))
        draw.polygon([(320, 48), (338, 110), (302, 110)], fill=(255, 236, 150))
        draw.polygon([(438, 160), (390, 186), (372, 150)], fill=(255, 236, 150))
        draw.polygon([(202, 160), (250, 186), (268, 150)], fill=(255, 236, 150))
        draw.rectangle([310, 200, 330, 250], fill=(255, 236, 150))
    ink = (48, 36, 28)
    draw.ellipse([250, 250, 300, 310], fill=ink)
    draw.ellipse([340, 250, 390, 310], fill=ink)
    draw.arc([250, 280, 390, 400], start=20, end=160, fill=ink, width=10)
    cheek = (255, 176, 176) if group_id == "passion" else (255, 210, 170)
    draw.ellipse([214, 318, 258, 348], fill=cheek)
    draw.ellipse([382, 318, 426, 348], fill=cheek)
    img.save(path, "PNG")


def _axis_pct(axis_row, use_left=True):
    left = max(float((axis_row or {}).get("left_score") or 0), 0.0)
    right = max(float((axis_row or {}).get("right_score") or 0), 0.0)
    total = left + right
    if total <= 0:
        return 50
    value = left if use_left else right
    return int(round(100.0 * value / total))


def share_metric_rows(result):
    axis = (result or {}).get("axis") or {}
    return [
        ("エネルギー", "手軽さ", _axis_pct(axis.get("style"), True), (91, 141, 239)),
        ("意識", "ヘルスケア", _axis_pct(axis.get("life"), True), (61, 154, 74)),
        ("気質", "コク・甘み", _axis_pct(axis.get("taste"), True), (224, 154, 62)),
        ("戦術", "冒険", _axis_pct(axis.get("explore"), False), (196, 69, 54)),
    ]


def _jp_font(size, bold=False):
    candidates = [
        r"C:\Windows\Fonts\YuGothB.ttc" if bold else r"C:\Windows\Fonts\YuGothM.ttc",
        r"C:\Windows\Fonts\meiryo.ttc",
        r"C:\Windows\Fonts\msgothic.ttc",
        r"C:\Windows\Fonts\YuGothR.ttc",
    ]
    for path in candidates:
        if os.path.isfile(path):
            try:
                return ImageFont.truetype(path, size, index=0)
            except OSError:
                continue
    return ImageFont.load_default()


def generate_share_image(result):
    """16Personalities風: 左にキャラ、右に4指標バーの診断画像を返す。"""
    result = result or catalog_entry("SFHR")
    group = result.get("group") or GROUPS["healing"]
    gid = str(group.get("id") or "healing")
    bg = _hex_rgb(group.get("accent"), (255, 224, 122))
    body = _hex_rgb(group.get("color"), (184, 134, 11))
    ink = (48, 36, 28) if gid == "healing" else (255, 248, 246)
    muted = (80, 62, 48) if gid == "healing" else (255, 236, 228)
    width, height = 1200, 675
    img = Image.new("RGB", (width, height), bg)
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([28, 28, width - 28, height - 28], radius=42, fill=body)

    char_path = character_image_path(gid)
    if char_path and os.path.isfile(char_path):
        char = Image.open(char_path).convert("RGB")
        char = char.resize((430, 430))
        img.paste(char, (70, 130))

    title_font = _jp_font(28, bold=True)
    code_font = _jp_font(72, bold=True)
    nick_font = _jp_font(30, bold=True)
    label_font = _jp_font(22, bold=True)
    small_font = _jp_font(18)
    draw.text((70, 52), "FOOD MBTI", font=title_font, fill=muted)
    draw.text((520, 58), str(result.get("code") or ""), font=code_font, fill=ink)
    draw.text((520, 148), str(result.get("nickname") or ""), font=nick_font, fill=ink)
    draw.text((520, 196), str(group.get("tag") or ""), font=small_font, fill=muted)

    metrics = share_metric_rows(result)
    top = 250
    for index, (label, sub, pct, color) in enumerate(metrics):
        y = top + index * 88
        draw.text((520, y), f"{label}  {sub}", font=label_font, fill=ink)
        draw.text((1080, y), f"{int(pct)}%", font=label_font, fill=ink)
        track = [520, y + 36, 1108, y + 56]
        draw.rounded_rectangle(track, radius=10, fill=(255, 252, 245))
        fill_w = int((1108 - 520) * max(0, min(100, pct)) / 100)
        if fill_w > 12:
            draw.rounded_rectangle([520, y + 36, 520 + fill_w, y + 56], radius=10, fill=color)

    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()

