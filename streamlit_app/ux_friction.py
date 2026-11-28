# -*- coding: utf-8 -*-
"""Streamlit 向けの摩擦ゼロ補助。検索・おすすめ食材・切り方ガイド。"""
from __future__ import annotations

import re

NAME_ALIASES = {
    "豚の生姜焼き": ("生姜焼き", "しょうがやき", "しょうが焼き", "ショウガ焼き", "生姜焼"),
    "麻婆豆腐": ("マーボー", "まーぼー", "マーボー豆腐", "まーぼーどうふ", "麻婆", "マボ豆腐"),
    "肉じゃが": ("にくじゃが", "肉じゃが煮"),
    "親子丼": ("おやこどん", "おやこ丼"),
    "チャーハン": ("ちゃはん", "炒飯", "焼き飯"),
    "カレーライス": ("かれー", "カレー"),
    "トマトパスタ": ("とまとぱすた", "ナポリタン"),
    "ハンバーグ": ("はんばーぐ",),
    "野菜炒め": ("やさいいため",),
    "鮭の塩焼き": ("さけのしおやき", "塩鮭"),
    "わかめの味噌汁": ("みそしる", "味噌汁", "わかめ汁"),
    "ほうれん草のおひたし": ("ほうれんそう", "おひたし"),
    "きんぴらごぼう": ("金平ごぼう", "きんぴら"),
}

GENERIC_ALIAS_RULES = (
    ("生姜", ("しょうが", "ショウガ")),
    ("しょうが", ("生姜", "ショウガ")),
    ("麻婆", ("マーボー", "まーぼー", "麻婆")),
    ("マーボー", ("麻婆", "まーぼー")),
    ("焼", ("やき",)),
    ("丼", ("どん", "どんぶり")),
    ("豆腐", ("どうふ", "とうふ")),
)

BOOST_FOODS = (
    {
        "id": "cherry-tomato",
        "name": "プチトマト",
        "fills_nutrients": ["ビタミン", "ビタミンC"],
        "prep_text": "洗ってヘタを取るだけ。そのままだしても、半分に切って添えてもOK。",
    },
    {
        "id": "natto",
        "name": "納豆",
        "fills_nutrients": ["たんぱく質", "食物繊維", "鉄分"],
        "prep_text": "パックを開けて付属のたれと混ぜるだけ。ごはんやサラダにのせてもよい。",
    },
    {
        "id": "hiyayakko",
        "name": "冷奴",
        "fills_nutrients": ["たんぱく質", "カルシウム"],
        "prep_text": "豆腐を器にのせて、しょうゆ・ねぎ・生姜を振るだけ。水切り不要。",
    },
    {
        "id": "boiled-egg",
        "name": "ゆで卵",
        "fills_nutrients": ["たんぱく質"],
        "prep_text": "市販のゆで卵なら殻をむくだけ。なければ卵を8分ゆでて冷水へ。",
    },
    {
        "id": "banana",
        "name": "バナナ",
        "fills_nutrients": ["炭水化物", "食物繊維"],
        "prep_text": "皮をむいてそのままで完成。食後のデザート代わりにも。",
    },
    {
        "id": "yogurt",
        "name": "ヨーグルト",
        "fills_nutrients": ["たんぱく質", "カルシウム"],
        "prep_text": "カップを開けるだけ。果物を乗せるなら洗って載せるだけで十分。",
    },
    {
        "id": "cheese",
        "name": "チーズ",
        "fills_nutrients": ["たんぱく質", "カルシウム"],
        "prep_text": "スライスやベビーチーズを出すだけ。加熱しなくてよい。",
    },
    {
        "id": "spinach-blanch",
        "name": "ほうれん草（レンジ）",
        "fills_nutrients": ["鉄分", "ビタミン", "食物繊維"],
        "prep_text": "洗って耐熱皿に入れ、ラップして600Wで2分。水気を絞ってしょうゆ少々。",
    },
    {
        "id": "broccoli",
        "name": "ブロッコリー",
        "fills_nutrients": ["ビタミン", "ビタミンC", "食物繊維"],
        "prep_text": "小房に分けてレンジで2分、塩を振るだけ。冷凍なら解凍して温める。",
    },
    {
        "id": "kiwi-orange",
        "name": "みかん・キウイ",
        "fills_nutrients": ["ビタミン", "ビタミンC"],
        "prep_text": "皮をむくだけ。ビタミンCを足したいときの最短ルート。",
    },
    {
        "id": "edamame",
        "name": "冷凍枝豆",
        "fills_nutrients": ["たんぱく質", "食物繊維"],
        "prep_text": "袋の表示どおりレンジか熱湯で温めて塩を振るだけ。",
    },
    {
        "id": "seaweed",
        "name": "わかめ（乾燥）",
        "fills_nutrients": ["食物繊維", "カルシウム", "鉄分"],
        "prep_text": "水で戻して器に盛り、しょうゆかだしをかけるだけ。",
    },
)

CUTTING_TERMS = (
    {
        "term": "みじん切り",
        "explanation": "5mm以下の細かい角切りです。刃先を上下させて、同じ場所を何度か通します。",
        "guide_image_url": "https://picsum.photos/seed/cutting-mijin/640/360",
    },
    {
        "term": "くし切り",
        "explanation": "玉ねぎなどを放射状に切る切り方です。芯を残して扇形にします。",
        "guide_image_url": "https://picsum.photos/seed/cutting-kushi/640/360",
    },
    {
        "term": "そぎ切り",
        "explanation": "包丁を寝かせ、厚みを均一に削ぐように切る切り方です。",
        "guide_image_url": "https://picsum.photos/seed/cutting-sogi/640/360",
    },
    {
        "term": "乱切り",
        "explanation": "向きを変えながら斜めに切る、大きさ不揃いの切り方です。",
        "guide_image_url": "https://picsum.photos/seed/cutting-ran/640/360",
    },
    {
        "term": "薄切り",
        "explanation": "1〜2mm程度の薄いスライスです。刃を手前に引くと切りやすいです。",
        "guide_image_url": "https://picsum.photos/seed/cutting-usu/640/360",
    },
    {
        "term": "千切り",
        "explanation": "細長い線状に切る切り方です。まず薄切りにしてから重ね、細く切ります。",
        "guide_image_url": "https://picsum.photos/seed/cutting-sen/640/360",
    },
    {
        "term": "ざく切り",
        "explanation": "形を気にせず、食べやすい大きさにざっくり切る切り方です。",
        "guide_image_url": "https://picsum.photos/seed/cutting-zaku/640/360",
    },
    {
        "term": "隠し包丁",
        "explanation": "表面に浅く切り込みを入れて、火の通りと味しみを良くします。",
        "guide_image_url": "",
    },
    {
        "term": "中火",
        "explanation": "フライパンの中央で食材がじわっと音を立てるくらいの火加減です。",
        "guide_image_url": "",
    },
    {
        "term": "強火",
        "explanation": "鍋底がすぐに熱くなり、じゅわっと強く音がする火加減です。",
        "guide_image_url": "",
    },
    {
        "term": "弱火",
        "explanation": "小さな泡がゆっくり出る、煮込みやルー溶かし向きの火加減です。",
        "guide_image_url": "",
    },
    {
        "term": "しんなり",
        "explanation": "野菜が透明感を帯び、歯ごたえが残るやわらかさです。",
        "guide_image_url": "",
    },
)

_SORTED_CUTTING = tuple(sorted(CUTTING_TERMS, key=lambda row: len(row["term"]), reverse=True))
ROLE_FROM_SLOT = {
    "主菜": "main",
    "副菜": "side",
    "主食": "staple",
    "汁物": "soup",
    "デザート": "dessert",
    "付け合わせ": "side",
}


def kata_to_hira(text: str) -> str:
    out = []
    for ch in str(text or ""):
        code = ord(ch)
        if 0x30A1 <= code <= 0x30F6:
            out.append(chr(code - 0x60))
        else:
            out.append(ch)
    return "".join(out)


def normalize_search_text(text: str) -> str:
    compact = kata_to_hira(str(text or "").strip().lower())
    return re.sub(r"[\s　]+", "", compact)


def _alias_tokens(name: str) -> list[str]:
    tokens = []
    text = str(name or "").strip()
    if not text:
        return tokens
    for key, aliases in NAME_ALIASES.items():
        if key in text or text in key:
            tokens.extend(aliases)
            tokens.append(key)
    for needle, aliases in GENERIC_ALIAS_RULES:
        if needle in text:
            tokens.extend(aliases)
    return tokens


def master_search_blob(master: dict) -> str:
    parts = [
        str((master or {}).get("id") or ""),
        str((master or {}).get("name") or ""),
        str((master or {}).get("category") or ""),
        str((master or {}).get("point") or ""),
        str((master or {}).get("prep_tips") or ""),
    ]
    parts.extend(_alias_tokens(str((master or {}).get("name") or "")))
    for ing in (master or {}).get("ingredients") or []:
        if isinstance(ing, dict):
            parts.append(str(ing.get("name") or ""))
            parts.extend(str(x) for x in (ing.get("aliases") or []) if x)
        else:
            parts.append(str(ing or ""))
    return " ".join(parts)


def master_matches_query(master: dict, query: str) -> bool:
    needle = normalize_search_text(query)
    if not needle:
        return True
    return needle in normalize_search_text(master_search_blob(master))


def boost_foods_for(missing, limit: int = 4) -> list[dict]:
    labels = [str(item).strip() for item in (missing or []) if str(item).strip()]
    if not labels:
        return [dict(row) for row in BOOST_FOODS[: min(limit, 3)]]
    ranked = []
    for food in BOOST_FOODS:
        filled = [
            n
            for n in food["fills_nutrients"]
            if any(n in label or label in n for label in labels)
        ]
        if filled:
            ranked.append((len(filled), food))
    ranked.sort(key=lambda row: -row[0])
    picked = [dict(food) for _score, food in ranked[:limit]]
    return picked or [dict(row) for row in BOOST_FOODS[: min(limit, 3)]]


def terms_in_text(text: str) -> list[dict]:
    blob = str(text or "")
    found = []
    used = set()
    for item in _SORTED_CUTTING:
        term = item["term"]
        if term and term in blob and term not in used:
            used.add(term)
            found.append(dict(item))
    return found


def catalog_card(master: dict) -> dict:
    role = str((master or {}).get("role") or "").strip()
    if role in ("side", "副菜"):
        role_code = "side"
        role_label = "副菜"
    elif role in ("soup", "汁物"):
        role_code = "soup"
        role_label = "汁物"
    elif role in ("staple", "主食"):
        role_code = "staple"
        role_label = "主食"
    else:
        name = str((master or {}).get("name") or "")
        if any(key in name for key in ("汁", "スープ", "味噌汁")):
            role_code, role_label = "soup", "汁物"
        elif any(key in name for key in ("おひたし", "和え", "きんぴら", "サラダ")):
            role_code, role_label = "side", "副菜"
        else:
            role_code, role_label = "main", "主菜"
    mains = []
    for ing in (master or {}).get("ingredients") or []:
        name = ing.get("name") if isinstance(ing, dict) else str(ing or "")
        if name:
            mains.append(str(name))
        if len(mains) >= 5:
            break
    return {
        "id": str((master or {}).get("id") or ""),
        "title": str((master or {}).get("name") or ""),
        "role": role_code,
        "role_label": role_label,
        "make_ahead": role_code in ("side", "soup"),
        "main_ingredients": mains,
        "nutrition_trend": list((master or {}).get("included_nutrients") or [])[:4],
        "genre": str((master or {}).get("category") or ""),
        "cooking_minutes": (master or {}).get("cooking_time"),
        "calories": (master or {}).get("calories"),
    }


def stub_pick_dishes(catalog: list[dict], slots: list[str], leftover: bool = False) -> dict:
    wanted = list(slots or [])
    if leftover:
        wanted = ["主菜", "副菜"]
    used = set()
    dishes = []
    for slot in wanted:
        role = ROLE_FROM_SLOT.get(str(slot), "main")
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
        rid = str(pick.get("id") or "")
        used.add(rid)
        dishes.append({"recipe_id": rid, "role": pick.get("role") or role})
    reason = (
        "在庫と定番レシピの相性から、主菜と副菜を組み合わせました"
        if leftover
        else "登録済みの定番レシピから選びました"
    )
    return {"dishes": dishes, "reason": reason, "leftover_rescue": leftover}


def map_portion_option(value: str, options: list[str]) -> str:
    text = str(value or "").strip()
    if text in options:
        return text
    aliases = {
        "ちょうどよい": "ちょうどいい",
        "ちょうどいい": "ちょうどいい",
        "普通": "ちょうどいい",
    }
    mapped = aliases.get(text, text)
    return mapped if mapped in options else (options[1] if len(options) > 1 else options[0])


def map_taste_option(value: str, options: list[str]) -> str:
    text = str(value or "").strip()
    if text in options:
        return text
    aliases = {"普通": "ちょうどいい", "ちょうどよい": "ちょうどいい"}
    mapped = aliases.get(text, text)
    return mapped if mapped in options else (options[1] if len(options) > 1 else options[0])
