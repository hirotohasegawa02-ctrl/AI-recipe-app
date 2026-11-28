# -*- coding: utf-8 -*-
"""分量提案・優先消費・カテゴリ・初心者ヒントなど、レシピUIの補助ロジック。"""
import html
import re
from datetime import date, datetime

from database import names_match_ingredient, parse_expiry_date

KITCHEN_ASSIST_VERSION = 2
MEAL_SLOT_FILTERS = ["すべて", "主食", "主菜", "副菜", "汁物", "付け合わせ", "デザート"]
PRIORITY_STALE_DAYS = 7
PRIORITY_EXPIRY_DAYS = 3

SEASONING_HINT_KEYS = (
    "塩",
    "しお",
    "しょうゆ",
    "醤油",
    "味噌",
    "みそ",
    "砂糖",
    "みりん",
    "豆板醤",
    "こしょう",
    "胡椒",
    "ソース",
    "めんつゆ",
)

MASTER_MEAL_SLOTS = {
    "ginger-pork": "主菜",
    "nikujaga": "主菜",
    "tomato-pasta": "主食",
    "curry-rice": "主食",
    "fried-rice": "主食",
    "oyakodon": "主食",
    "hamburger": "主菜",
    "mapo-tofu": "主菜",
    "vegetable-stirfry": "主菜",
    "salmon-salt": "主菜",
    "miso-soup": "汁物",
    "spinach-ohitashi": "副菜",
    "tomato-salad": "付け合わせ",
    "kinpira-gobo": "副菜",
    "broccoli-salt": "付け合わせ",
}

STAPLE_NAME_KEYS = ("丼", "うどん", "そば", "パスタ", "ラーメン", "チャーハン", "カレー", "ライス", "ご飯")
SOUP_NAME_KEYS = ("汁", "スープ", "味噌汁", "みそ汁", "お吸い")
DESSERT_NAME_KEYS = ("デザート", "スイーツ", "プリン", "ケーキ", "アイス", "ゼリー")
SIDE_NAME_KEYS = ("おひたし", "和え", "ナムル", "きんぴら")
GARNISH_NAME_KEYS = ("サラダ", "付け合わせ", "塩ゆで")

PERISHABLE_NAME_KEYS = (
    "もやし",
    "豆腐",
    "牛乳",
    "ミルク",
    "刺身",
    "魚",
    "肉",
    "ヨーグルト",
    "納豆",
    "葉",
    "きのこ",
)
PERISHABLE_CAT_KEYS = ("水産", "畜産", "乳")

BEGINNER_TERMS = (
    ("みじん切り", "5mm以下の細かい角切りです。刃先を上下させて、同じ場所を何度か通します。"),
    ("くし切り", "玉ねぎなどを放射状に切る切り方です。芯を残して扇形にします。"),
    ("そぎ切り", "包丁を寝かせ、厚みを均一に削ぐように切る切り方です。"),
    ("乱切り", "向きを変えながら斜めに切る、大きさ不揃いの切り方です。"),
    ("薄切り", "1〜2mm程度の薄いスライスです。刃を手前に引くと切りやすいです。"),
    ("隠し包丁", "表面に浅く切り込みを入れて、火の通りと味しみを良くします。"),
    ("落とし蓋", "具の上に直接乗せる蓋です。アルミホイルでも代用できます。"),
    ("下茹で", "本調理の前に一度ゆでて、アクや硬さを取る工程です。"),
    ("中まで火を通す", "断面の色が変わり、竹串がすっと通る状態です。"),
    ("香ばしく", "薄い焼き色がつき、香ばしい匂いが出るまで火を入れた状態です。"),
    ("しんなり", "野菜が透明感を帯び、歯ごたえが残るやわらかさです。"),
    ("半熟", "卵なら白身は固まり、黄身はとろっと残る状態です。"),
    ("パラパラ", "ご飯粒がくっついていない、さらっとした炒め上がりです。"),
    ("ひとつまみ", "親指・人差し指・中指で摘んだ、塩なら0.5g前後の量です。"),
    ("強火", "鍋底がすぐに熱くなり、じゅわっと強く音がする火加減です。"),
    ("中火", "フライパンの中央で食材がじわっと音を立てるくらいの火加減です。"),
    ("弱火", "小さな泡がゆっくり出る、煮込みやルー溶かし向きの火加減です。"),
    ("アク", "煮汁の表面に浮く泡や灰汁です。スプーンでそっとすくいます。"),
    ("少々", "ひとつまみ〜小さじ1/8くらいの、味を整える少量です。"),
)


def empty_taste_profile():
    return {
        "salt_scale": 1.0,
        "sweet_scale": 1.0,
        "source_label": "",
        "learned": False,
        "confirmations": 0,
    }


def normalize_taste_profile(raw):
    base = empty_taste_profile()
    if isinstance(raw, dict):
        try:
            base["salt_scale"] = float(raw.get("salt_scale") or 1.0)
        except (TypeError, ValueError):
            pass
        try:
            base["sweet_scale"] = float(raw.get("sweet_scale") or 1.0)
        except (TypeError, ValueError):
            pass
        base["source_label"] = str(raw.get("source_label") or "")
        base["learned"] = bool(raw.get("learned"))
        try:
            base["confirmations"] = int(raw.get("confirmations") or 0)
        except (TypeError, ValueError):
            base["confirmations"] = 0
    base["salt_scale"] = max(0.4, min(1.6, base["salt_scale"]))
    base["sweet_scale"] = max(0.4, min(1.6, base["sweet_scale"]))
    return base


def _clamp(value, lo, hi):
    return max(lo, min(hi, value))


def apply_taste_feedback(profile, taste_intensity, rating, comment="", used_suggestion=False):
    """評価から味覚プロファイルを更新する。元の分量は変えず、提案倍率だけ動かす。"""
    profile = normalize_taste_profile(profile)
    taste = str(taste_intensity or "")
    note = str(comment or "")
    try:
        stars = int(rating or 0)
    except (TypeError, ValueError):
        stars = 0
    if "濃" in taste or "こい" in note or "濃い" in note:
        profile["salt_scale"] = _clamp(profile["salt_scale"] * 0.82, 0.4, 1.6)
        profile["source_label"] = "味が濃い"
    elif "薄" in taste or "うす" in note:
        profile["salt_scale"] = _clamp(profile["salt_scale"] * 1.18, 0.4, 1.6)
        profile["source_label"] = "味が薄い"
    if "甘" in note and "しょっぱ" not in note:
        profile["sweet_scale"] = _clamp(profile["sweet_scale"] * 1.12, 0.4, 1.6)
        if not profile["source_label"]:
            profile["source_label"] = "甘い味が好き"
    if "あまじょっぱ" in note or "甘じょっぱ" in note:
        profile["sweet_scale"] = _clamp(profile["sweet_scale"] * 1.08, 0.4, 1.6)
        profile["salt_scale"] = _clamp(profile["salt_scale"] * 1.05, 0.4, 1.6)
        profile["source_label"] = "あまじょっぱい味が好き"
    if used_suggestion and stars >= 4:
        profile["learned"] = True
        profile["confirmations"] = int(profile.get("confirmations") or 0) + 1
        if not profile["source_label"]:
            profile["source_label"] = "提案分量での高評価"
    elif stars >= 4 and "ちょうど" in taste:
        if abs(profile["salt_scale"] - 1.0) >= 0.08:
            profile["learned"] = True
            profile["confirmations"] = int(profile.get("confirmations") or 0) + 1
    return profile


def apply_quick_eat_feedback(profile, stamp="", quick_comment="", difficulty=""):
    """1タップ評価（スタンプ・定型コメント）を味覚プロファイルへ反映する。"""
    profile = normalize_taste_profile(profile)
    stamp = str(stamp or "")
    note = str(quick_comment or "")
    if stamp in ("😋最高", "👍リピ決定") or "大好評" in note or "また近いうち" in note:
        profile["learned"] = True
        profile["confirmations"] = int(profile.get("confirmations") or 0) + 1
        profile["source_label"] = stamp or note or "高評価スタンプ"
    if "濃" in note:
        profile["salt_scale"] = _clamp(profile["salt_scale"] * 0.85, 0.4, 1.6)
        profile["source_label"] = "少し味が濃かった"
    if stamp == "🥦ヘルシー" or difficulty == "簡単":
        if not profile["source_label"]:
            profile["source_label"] = stamp or difficulty
    return profile


def taste_profile_active(profile):
    profile = normalize_taste_profile(profile)
    return abs(profile["salt_scale"] - 1.0) >= 0.08 or abs(profile["sweet_scale"] - 1.0) >= 0.08 or profile["learned"]


def _seasoning_kind(name):
    text = str(name or "")
    if any(key in text for key in ("砂糖", "みりん", "はちみつ", "蜂蜜")):
        return "sweet"
    if any(key in text for key in SEASONING_HINT_KEYS):
        return "salt"
    return ""


def _format_scaled_number(value):
    for num, den in ((1, 8), (1, 4), (1, 3), (1, 2), (2, 3), (3, 4)):
        if abs(value - (num / den)) < 0.03:
            return f"{num}/{den}"
    if abs(value - round(value)) < 0.05:
        return str(int(round(value)))
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return text or "0"


def scale_amount_label(amount, scale):
    """元の表示は残し、提案用の分量テキストだけ返す。"""
    text = str(amount or "").strip()
    if not text or abs(scale - 1.0) < 0.08:
        return ""
    if text in {"少々", "適量", "適宜"}:
        if scale < 1:
            return "ひとつまみ"
        return "少し多め"
    found = re.match(r"^\s*(\d+(?:\.\d+)?(?:\s*/\s*\d+(?:\.\d+)?)?)\s*(.*)$", text)
    if not found:
        if scale < 1:
            return "半量"
        return "やや多め"
    raw_num, rest = found.group(1), found.group(2) or ""
    if "/" in raw_num:
        left, right = raw_num.split("/", 1)
        try:
            value = float(left.strip()) / float(right.strip())
        except (TypeError, ValueError, ZeroDivisionError):
            return "半量" if scale < 1 else "やや多め"
    else:
        try:
            value = float(raw_num)
        except (TypeError, ValueError):
            return ""
    scaled = value * scale
    if scaled <= 0:
        return "ひとつまみ"
    return (_format_scaled_number(scaled) + rest).strip()


def ingredient_portion_suggestion(name, amount, profile):
    """調味料の提案分量。元の amount は上書きしない。"""
    profile = normalize_taste_profile(profile)
    if not taste_profile_active(profile):
        return None
    kind = _seasoning_kind(name)
    if not kind:
        return None
    scale = profile["sweet_scale"] if kind == "sweet" else profile["salt_scale"]
    suggested = scale_amount_label(amount, scale)
    if not suggested or suggested == str(amount or "").strip():
        return None
    label = profile.get("source_label") or "これまでの味の評価"
    return {
        "original": amount,
        "suggested": suggested,
        "reason": label,
        "html": (
            f'<span class="ing-suggest">💡前回「{html.escape(label)}」との評価に基づき '
            f"{html.escape(suggested)} を提案</span>"
        ),
    }


def master_meal_slot(master):
    master = master or {}
    mid = str(master.get("id") or "")
    if mid in MASTER_MEAL_SLOTS:
        return MASTER_MEAL_SLOTS[mid]
    name = str(master.get("name") or "")
    role = str(master.get("role") or "main")
    if any(key in name for key in DESSERT_NAME_KEYS):
        return "デザート"
    if any(key in name for key in SOUP_NAME_KEYS):
        return "汁物"
    if any(key in name for key in GARNISH_NAME_KEYS):
        return "付け合わせ"
    if any(key in name for key in SIDE_NAME_KEYS) or role == "side":
        return "副菜"
    if any(key in name for key in STAPLE_NAME_KEYS):
        return "主食"
    return "主菜"


def filter_masters_by_slot(masters, slot):
    if not slot or slot == "すべて":
        return list(masters or [])
    return [m for m in (masters or []) if master_meal_slot(m) == slot]


def annotate_step_with_term_tips(text, enabled=True):
    """苦手ユーザー向けに、専門用語へホバー／タップ用チップを付ける。"""
    raw = str(text or "")
    if not enabled or not raw:
        return html.escape(raw)
    escaped = html.escape(raw)
    for term, explanation in sorted(BEGINNER_TERMS, key=lambda row: len(row[0]), reverse=True):
        safe_term = html.escape(term)
        if safe_term not in escaped:
            continue
        tip = (
            f'<span class="term-tip" tabindex="0">{safe_term}'
            f'<span class="term-bubble">{html.escape(explanation)}</span></span>'
        )
        escaped = escaped.replace(safe_term, tip)
    return escaped


def is_easy_master(master):
    mins = _minutes(master)
    steps = len((master or {}).get("steps") or [])
    wash = int((master or {}).get("wash_up_score") or 2)
    return mins <= 20 and wash <= 2 and steps <= 5


def is_choimuzu_master(master):
    mins = _minutes(master)
    steps = len((master or {}).get("steps") or [])
    wash = int((master or {}).get("wash_up_score") or 2)
    if is_easy_master(master):
        return False
    return mins >= 25 or wash >= 3 or steps >= 6


def resolve_choimuzu(master, skill="", stats=None, personal_difficulty=""):
    """調理後の難易度評価を優先し、データがなければ工程から判定する。"""
    personal = str(personal_difficulty or "").strip()
    if personal == "難しい":
        return True
    stats = stats if isinstance(stats, dict) else {}
    hard = _safe_count(stats.get("難しい"))
    easy = _safe_count(stats.get("簡単"))
    normal = _safe_count(stats.get("普通"))
    total = hard + easy + normal
    if total > 0:
        if hard >= 1 and hard >= easy and hard * 2 >= total:
            return True
        if easy > hard:
            return False
        return False
    return bool(skill == "苦手" and is_choimuzu_master(master))


def _safe_count(value):
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _minutes(master):
    raw = (master or {}).get("cooking_time")
    try:
        if raw not in (None, ""):
            return int(raw)
    except (TypeError, ValueError):
        pass
    found = re.search(r"(\d+)", str((master or {}).get("time") or ""))
    return int(found.group(1)) if found else 30


def mix_beginner_pairs(pairs, skill, every=3, difficulty_map=None, personal_map=None):
    """苦手向け: 簡単レシピ中心に、一定間隔でちょいムズを混ぜる。"""
    difficulty_map = difficulty_map if isinstance(difficulty_map, dict) else {}
    personal_map = personal_map if isinstance(personal_map, dict) else {}
    tagged = []
    for master, match in pairs or []:
        row = dict(match or {})
        mid = str((master or {}).get("id") or "")
        row["choimuzu"] = resolve_choimuzu(
            master,
            skill=skill,
            stats=difficulty_map.get(mid) or {},
            personal_difficulty=personal_map.get(mid) or "",
        )
        tagged.append((master, row))
    if skill != "苦手":
        return tagged
    easy = [item for item in tagged if not item[1].get("choimuzu")]
    hard = [item for item in tagged if item[1].get("choimuzu")]
    if not easy or not hard:
        return tagged
    mixed = []
    hi = 0
    for index, item in enumerate(easy):
        mixed.append(item)
        if every and (index + 1) % every == 0 and hi < len(hard):
            mixed.append(hard[hi])
            hi += 1
    mixed.extend(hard[hi:])
    return mixed


def genre_frequency(cooking_history, feedback, saved_recipes=None):
    counts = {}
    for item in list(cooking_history or []) + list(feedback or []):
        if not isinstance(item, dict):
            continue
        genre = str(item.get("category") or item.get("genre") or "").strip()
        if genre:
            counts[genre] = counts.get(genre, 0) + 1
    for row in saved_recipes or []:
        genre = str(row.get("category") or "").strip()
        if genre:
            counts[genre] = counts.get(genre, 0) + 1
    return counts


def preference_score(master, genre_counts, profile, favorite=False):
    """よく作るジャンルと味覚ベクトルから好みスコアを返す。"""
    master = master or {}
    score = 0.0
    genre = str(master.get("category") or "")
    score += 3.0 * float(genre_counts.get(genre, 0))
    if favorite:
        score += 2.5
    profile = normalize_taste_profile(profile)
    slot = master_meal_slot(master)
    mid = str(master.get("id") or "")
    light_ids = {"salmon-salt", "vegetable-stirfry", "spinach-ohitashi", "tomato-salad", "broccoli-salt"}
    rich_ids = {"curry-rice", "hamburger", "nikujaga", "oyakodon", "ginger-pork", "mapo-tofu"}
    if profile["salt_scale"] < 0.92:
        if mid in light_ids or slot in {"付け合わせ", "副菜", "汁物"}:
            score += 4.0
        if mid in rich_ids:
            score -= 1.5
    elif profile["salt_scale"] > 1.08:
        if mid in rich_ids:
            score += 4.0
    if profile["sweet_scale"] > 1.08 and mid in {"nikujaga", "oyakodon", "kinpira-gobo", "curry-rice"}:
        score += 2.0
    mins = _minutes(master)
    if mins <= 20:
        score += 0.4
    return score


def _parse_created_at(value):
    if value in (None, ""):
        return None
    try:
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
    except (TypeError, ValueError):
        return None
    text = str(value).strip()[:19].replace("/", "-")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return parse_expiry_date(value)


def _is_perishable(name, category):
    text = str(name or "")
    cat = str(category or "")
    if any(key in cat for key in PERISHABLE_CAT_KEYS):
        return True
    return any(key in text for key in PERISHABLE_NAME_KEYS)


def priority_consume_reason(row, history_names=None, matcher=None):
    """優先消費にする理由。該当しなければ空文字。"""
    matcher = matcher or names_match_ingredient
    name = str(row.get("name") or "").strip()
    category = str(row.get("category") or "")
    reasons = []
    days_left = None
    exp = parse_expiry_date(row.get("expiry_date"))
    if exp is not None:
        days_left = (exp - date.today()).days
        if days_left <= PRIORITY_EXPIRY_DAYS:
            reasons.append("期限が近い")
    created = _parse_created_at(row.get("created_at"))
    if created is not None and (date.today() - created).days >= PRIORITY_STALE_DAYS:
        reasons.append("登録から1週間以上未消費")
    if _is_perishable(name, category) and days_left is not None and days_left <= 5:
        if "期限が近い" not in reasons:
            reasons.append("傷みやすい食材")
    for past in history_names or []:
        if name and past and matcher(name, past):
            reasons.append("以前も優先消費になった食材")
            break
    return "／".join(reasons)


def remember_priority_names(current, new_names, limit=40):
    out = []
    seen = set()
    for name in list(new_names or []) + list(current or []):
        text = str(name or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        out.append(text)
        if len(out) >= limit:
            break
    return out
