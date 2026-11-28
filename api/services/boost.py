# -*- coding: utf-8 -*-
"""不足栄養を補う、さくっと足せる食材マスタ。レシピ遷移はしない。"""
from __future__ import annotations

from ..schemas import BoostFood

BOOST_FOODS = (
    BoostFood(
        id="cherry-tomato",
        name="プチトマト",
        fills_nutrients=["ビタミン", "ビタミンC"],
        prep_text="洗ってヘタを取るだけ。そのままだしても、半分に切って添えてもOK。",
    ),
    BoostFood(
        id="natto",
        name="納豆",
        fills_nutrients=["たんぱく質", "食物繊維", "鉄分"],
        prep_text="パックを開けて付属のたれと混ぜるだけ。ごはんやサラダにのせてもよい。",
    ),
    BoostFood(
        id="hiyayakko",
        name="冷奴",
        fills_nutrients=["たんぱく質", "カルシウム"],
        prep_text="豆腐を器にのせて、しょうゆ・ねぎ・生姜を振るだけ。水切り不要。",
    ),
    BoostFood(
        id="boiled-egg",
        name="ゆで卵",
        fills_nutrients=["たんぱく質"],
        prep_text="市販のゆで卵なら殻をむくだけ。なければ卵を8分ゆでて冷水へ。",
    ),
    BoostFood(
        id="banana",
        name="バナナ",
        fills_nutrients=["炭水化物", "食物繊維"],
        prep_text="皮をむいてそのままで完成。食後のデザート代わりにも。",
    ),
    BoostFood(
        id="yogurt",
        name="ヨーグルト",
        fills_nutrients=["たんぱく質", "カルシウム"],
        prep_text="カップを開けるだけ。果物を乗せるなら洗って載せるだけで十分。",
    ),
    BoostFood(
        id="cheese",
        name="チーズ",
        fills_nutrients=["たんぱく質", "カルシウム"],
        prep_text="スライスやベビーチーズを出すだけ。加熱しなくてよい。",
    ),
    BoostFood(
        id="spinach-blanch",
        name="ほうれん草（レンジ）",
        fills_nutrients=["鉄分", "ビタミン", "食物繊維"],
        prep_text="洗って耐熱皿に入れ、ラップして600Wで2分。水気を絞ってしょうゆ少々。",
    ),
    BoostFood(
        id="broccoli",
        name="ブロッコリー",
        fills_nutrients=["ビタミン", "ビタミンC", "食物繊維"],
        prep_text="小房に分けてレンジで2分、塩を振るだけ。冷凍なら解凍して温める。",
    ),
    BoostFood(
        id="kiwi-orange",
        name="みかん・キウイ",
        fills_nutrients=["ビタミン", "ビタミンC"],
        prep_text="皮をむくだけ。ビタミンCを足したいときの最短ルート。",
    ),
    BoostFood(
        id="edamame",
        name="冷凍枝豆",
        fills_nutrients=["たんぱく質", "食物繊維"],
        prep_text="袋の表示どおりレンジか熱湯で温めて塩を振るだけ。",
    ),
    BoostFood(
        id="seaweed",
        name="わかめ（乾燥）",
        fills_nutrients=["食物繊維", "カルシウム", "鉄分"],
        prep_text="水で戻して器に盛り、しょうゆかだしをかけるだけ。",
    ),
)


def boost_foods_for(missing: list[str], limit: int = 4) -> list[BoostFood]:
    labels = [str(item).strip() for item in (missing or []) if str(item).strip()]
    if not labels:
        return list(BOOST_FOODS[: min(limit, 3)])
    ranked = []
    for food in BOOST_FOODS:
        filled = [n for n in food.fills_nutrients if any(n in label or label in n for label in labels)]
        if not filled:
            continue
        ranked.append((len(filled), food))
    ranked.sort(key=lambda row: -row[0])
    picked = [food for _score, food in ranked[:limit]]
    if not picked:
        picked = list(BOOST_FOODS[: min(limit, 3)])
    return picked
