# -*- coding: utf-8 -*-
"""レシピ名・読み仮名・別名の表記ゆれを search_keywords に畳み込む。"""
from __future__ import annotations

import re

from ..schemas import Recipe

# 定番レシピの別名／ひらがな。部分一致検索用。
NAME_ALIASES = {
    "豚の生姜焼き": ("生姜焼き", "しょうがやき", "しょうが焼き", "ショウガ焼き", "生姜焼"),
    "麻婆豆腐": ("マーボー", "まーぼー", "マーボー豆腐", "まーぼーどうふ", "麻婆", "マボ豆腐", "mapo"),
    "肉じゃが": ("にくじゃが", "肉じゃが煮"),
    "親子丼": ("おやこどん", "おやこ丼"),
    "チャーハン": ("ちゃはん", "炒飯", "焼き飯"),
    "カレーライス": ("かれー", "カレー"),
    "トマトパスタ": ("とまとぱすた", "ナポリタン"),
    "ハンバーグ": ("はんばーぐ", "hamburg"),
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
    compact = compact.replace("ー", "ー")
    compact = re.sub(r"[\s　]+", "", compact)
    return compact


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


def build_search_keywords(recipe: Recipe) -> str:
    tokens = [
        recipe.id or "",
        recipe.name or "",
        kata_to_hira(recipe.name or ""),
        recipe.genre or "",
        recipe.role or "",
        recipe.point or "",
    ]
    tokens.extend(_alias_tokens(recipe.name or ""))
    for item in list(recipe.ingredients) + list(recipe.seasonings):
        tokens.append(item.name)
        tokens.append(kata_to_hira(item.name))
        tokens.extend(item.aliases or [])
        tokens.extend(_alias_tokens(item.name))
    seen = []
    blob = []
    for raw in tokens:
        text = str(raw or "").strip()
        if not text:
            continue
        key = normalize_search_text(text)
        if not key or key in seen:
            continue
        seen.append(key)
        blob.append(text)
        hira = kata_to_hira(text)
        if hira != text:
            blob.append(hira)
    return " ".join(blob)


def recipe_matches_query(recipe: Recipe, query: str) -> bool:
    needle = normalize_search_text(query)
    if not needle:
        return True
    hay = normalize_search_text(
        " ".join(
            [
                recipe.id or "",
                recipe.name or "",
                recipe.search_keywords or "",
                recipe.genre or "",
                " ".join(item.name for item in recipe.ingredients),
                " ".join(item.name for item in recipe.seasonings),
            ]
        )
    )
    return needle in hay
