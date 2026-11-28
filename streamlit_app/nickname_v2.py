# -*- coding: utf-8 -*-
"""公開ニックネーム／ユーザー名の不適切ワード検査。"""
from __future__ import annotations

import re
import unicodedata

NICKNAME_BLOCKED_MESSAGE = "このニックネームは使用できません"

# 下ネタ・暴言・差別的な呼び方など。部分一致（正規化後）。
_NICKNAME_NG_WORDS = (
    "死ね",
    "殺す",
    "ころす",
    "くたばれ",
    "ばかやろう",
    "バカヤロウ",
    "馬鹿野郎",
    "くそったれ",
    "クソったれ",
    "くそだめ",
    "うんこ",
    "うんち",
    "うんこちゃん",
    "ちんこ",
    "ちんぽ",
    "ちんちん",
    "まんこ",
    "おまんこ",
    "おっぱい",
    "セックス",
    "せっくす",
    "エロ",
    "av女優",
    "ポルノ",
    "fuck",
    "fucker",
    "fucking",
    "shit",
    "bitch",
    "asshole",
    "dick",
    "pussy",
    "porn",
    "sex",
    "nazi",
    "rape",
    "rapist",
)

_STRIP_RE = re.compile(r"[\s\u3000\-_.・･!！?？~～★☆♡♥]+")


def fold_nickname(text: str) -> str:
    folded = unicodedata.normalize("NFKC", str(text or ""))
    folded = folded.lower()
    folded = _STRIP_RE.sub("", folded)
    return folded


def is_blocked_nickname(text: str) -> bool:
    folded = fold_nickname(text)
    if not folded:
        return False
    return any(word.lower() in folded for word in _NICKNAME_NG_WORDS)


def validate_public_nickname(text: str) -> str:
    """通れば元の文字列（前後空白のみ除去）。不適切なら ValueError。"""
    raw = str(text or "").strip()
    if not raw:
        raise ValueError("ニックネームを入力してください")
    if len(raw) > 40:
        raise ValueError("ニックネームが長すぎます")
    if is_blocked_nickname(raw):
        raise ValueError(NICKNAME_BLOCKED_MESSAGE)
    return raw
