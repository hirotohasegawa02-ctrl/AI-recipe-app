# -*- coding: utf-8 -*-
"""料理スキル「苦手」向けの切り方・火加減ガイド。guide_image_url は nullable。"""
from __future__ import annotations

import sqlite3
from typing import Optional

from ..schemas import TermExplanation

# 切り方はガイド画像付き。火加減などはテキストのみ。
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
        "guide_image_url": None,
    },
    {
        "term": "落とし蓋",
        "explanation": "具の上に直接乗せる蓋です。アルミホイルでも代用できます。",
        "guide_image_url": None,
    },
    {
        "term": "下茹で",
        "explanation": "本調理の前に一度ゆでて、アクや硬さを取る工程です。",
        "guide_image_url": None,
    },
    {
        "term": "中まで火を通す",
        "explanation": "断面の色が変わり、竹串がすっと通る状態です。",
        "guide_image_url": None,
    },
    {
        "term": "香ばしく",
        "explanation": "薄い焼き色がつき、香ばしい匂いが出るまで火を入れた状態です。",
        "guide_image_url": None,
    },
    {
        "term": "しんなり",
        "explanation": "野菜が透明感を帯び、歯ごたえが残るやわらかさです。",
        "guide_image_url": None,
    },
    {
        "term": "半熟",
        "explanation": "卵なら白身は固まり、黄身はとろっと残る状態です。",
        "guide_image_url": None,
    },
    {
        "term": "パラパラ",
        "explanation": "ご飯粒がくっついていない、さらっとした炒め上がりです。",
        "guide_image_url": None,
    },
    {
        "term": "ひとつまみ",
        "explanation": "親指・人差し指・中指で摘んだ、塩なら0.5g前後の量です。",
        "guide_image_url": None,
    },
    {
        "term": "強火",
        "explanation": "鍋底がすぐに熱くなり、じゅわっと強く音がする火加減です。",
        "guide_image_url": None,
    },
    {
        "term": "中火",
        "explanation": "フライパンの中央で食材がじわっと音を立てるくらいの火加減です。",
        "guide_image_url": None,
    },
    {
        "term": "弱火",
        "explanation": "小さな泡がゆっくり出る、煮込みやルー溶かし向きの火加減です。",
        "guide_image_url": None,
    },
    {
        "term": "アク",
        "explanation": "煮汁の表面に浮く泡や灰汁です。スプーンでそっとすくいます。",
        "guide_image_url": None,
    },
    {
        "term": "少々",
        "explanation": "ひとつまみ〜小さじ1/8くらいの、味を整える少量です。",
        "guide_image_url": None,
    },
)

_SORTED_TERMS = tuple(sorted(CUTTING_TERMS, key=lambda row: len(row["term"]), reverse=True))


def seed_cutting_terms(conn: sqlite3.Connection) -> int:
    count = 0
    for row in CUTTING_TERMS:
        conn.execute(
            "INSERT INTO cutting_terms (term, explanation, guide_image_url) VALUES (?,?,?) "
            "ON CONFLICT(term) DO UPDATE SET explanation=excluded.explanation, "
            "guide_image_url=excluded.guide_image_url",
            (row["term"], row["explanation"], row["guide_image_url"]),
        )
        count += 1
    return count


def _as_term(row) -> TermExplanation:
    url = row["guide_image_url"] if isinstance(row, dict) else row["guide_image_url"]
    url_text = str(url or "").strip() or None
    term = row["term"] if isinstance(row, dict) else row["term"]
    explanation = row["explanation"] if isinstance(row, dict) else row["explanation"]
    return TermExplanation(term=term, explanation=explanation, guide_image_url=url_text)


def load_cutting_terms(conn: Optional[sqlite3.Connection] = None) -> list[TermExplanation]:
    if conn is not None:
        try:
            rows = conn.execute(
                "SELECT term, explanation, guide_image_url FROM cutting_terms ORDER BY length(term) DESC"
            ).fetchall()
            if rows:
                return [_as_term(row) for row in rows]
        except sqlite3.Error:
            pass
    return [_as_term(row) for row in _SORTED_TERMS]


def explanations_for_text(text: str, catalog: Optional[list[TermExplanation]] = None) -> list[TermExplanation]:
    blob = str(text or "")
    found = []
    used = set()
    for item in catalog or [_as_term(row) for row in _SORTED_TERMS]:
        if item.term and item.term in blob and item.term not in used:
            used.add(item.term)
            found.append(item)
    return found
