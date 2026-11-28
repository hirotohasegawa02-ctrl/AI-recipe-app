# -*- coding: utf-8 -*-
"""レシピ生成 API のリクエスト / レスポンス定義。"""
from __future__ import annotations

from typing import Any, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CookingTime = Literal["15分以内", "20〜30分", "40分以上"]
CookingSkill = Literal["苦手", "普通", "得意"]
PortionFeedback = Literal["少なめ", "ちょうどよい", "多め"]
TasteFeedback = Literal["薄め", "普通", "濃いめ"]

ALLOWED_INGREDIENT_UNITS = (
    "枚",
    "匹",
    "缶",
    "瓶",
    "箱",
    "個",
    "g",
    "ml",
    "本",
    "パック",
    "袋",
    "丁",
    "玉",
    "房",
    "切れ",
)
FORBIDDEN_UNITS = {"大匙", "小匙", "大さじ", "小さじ"}

_COOKING_TIME_ALIASES = {
    "15分以内": "15分以内",
    "10分以内": "15分以内",
    "10分以内（時短）": "15分以内",
    "時短": "15分以内",
    "20〜30分": "20〜30分",
    "20-30分": "20〜30分",
    "20分以内": "20〜30分",
    "30分以内": "20〜30分",
    "40分以上": "40分以上",
    "じっくり本格的": "40分以上",
    "指定なし": "20〜30分",
}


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


class IngredientIn(BaseModel):
    """選択された食材。数量・単位は省略可（有無だけでも登録できる）。"""

    model_config = ConfigDict(extra="ignore")

    name: str = Field(..., min_length=1, description="食材名")
    quantity: Optional[float] = Field(
        None, ge=0, description="数量。不明なら省略し has_stock のみで可"
    )
    unit: Optional[str] = Field(
        None,
        description="単位。枚/匹/缶/瓶/箱/個/g/ml など。大匙・小匙は不可",
    )
    has_stock: bool = Field(True, description="True なら在庫あり（数量不明でも可）")
    category: str = Field("", description="カテゴリ（任意）")
    expiry_date: Optional[str] = Field(None, description="賞味期限 YYYY-MM-DD")
    id: Optional[int] = Field(None, description="在庫ID（任意）")
    priority: bool = Field(False, description="True なら優先して使う")

    @field_validator("unit", mode="before")
    @classmethod
    def _normalize_unit(cls, value):
        if value is None:
            return None
        text = str(value).strip()
        if not text:
            return None
        if text in FORBIDDEN_UNITS:
            raise ValueError(
                "単位に大匙・小匙（大さじ・小さじ）は使えません。"
                "分量の決まらない調味料はレシピ側で quantity を「少々」にしてください。"
            )
        return text


class SeasoningFlags(BaseModel):
    """常備調味料フラグ。True なら買い足し不要。

    塩・しょうゆと同じ枠で、豆板醤・甜面醤・コチュジャンなども extra フィールド
    または owned_seasonings で指定する（特別扱いしない）。
    """

    model_config = ConfigDict(extra="allow")

    塩: bool = True
    砂糖: bool = True
    しょうゆ: bool = True
    みりん: bool = True
    料理酒: bool = True
    酢: bool = True
    油: bool = True
    こしょう: bool = True

    def owned_names(self) -> list[str]:
        names = []
        for key, owned in self.model_dump().items():
            if owned:
                names.append(str(key))
        return names


class RecipeFeedbackIn(BaseModel):
    """過去レシピへの評価。量・味の濃淡・星5段階。"""

    model_config = ConfigDict(extra="ignore")

    recipe_name: Optional[str] = Field(None, description="対象レシピ名（任意）")
    portion: PortionFeedback = Field("ちょうどよい", description="量の評価")
    taste_intensity: TasteFeedback = Field("普通", description="味付けの濃淡")
    rating: int = Field(3, ge=1, le=5, description="星5段階評価")
    comment: Optional[str] = Field(None, description="自由コメント")


class GenerateRecipeRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    ingredients: list[IngredientIn] = Field(
        ...,
        min_length=1,
        description="レシピ生成に使う食材リスト",
    )
    genre: str = Field("指定なし", description="和食 / 洋食 / 中華 など")
    cooking_time: CookingTime = Field("20〜30分", description="調理時間帯")
    cooking_skill: CookingSkill = Field("普通", description="調理スキル")
    daily_calorie_limit: Optional[int] = Field(
        None, ge=200, le=8000, description="1日の摂取カロリー上限（kcal）"
    )
    free_request: str = Field("", description="追加のリクエスト")
    servings: Union[str, int] = Field("2人分", description="人数。2 または 2人分")
    meal_slots: list[str] = Field(
        default_factory=lambda: ["主菜", "副菜"],
        description="献立構成（主食, 主菜, 副菜, 汁物, 付け合わせ, デザート）",
    )
    staple_type: str = Field("指定なし", description="主食タイプ")
    allergies: str = Field("", description="アレルギー・NG食材（カンマ区切り可）")
    meal_styles: list[str] = Field(
        default_factory=list,
        description="減塩, 低糖質, 低脂質, 低カロリー, 高タンパク",
    )
    seasoning_flags: SeasoningFlags = Field(
        default_factory=SeasoningFlags,
        description="常備調味料フラグ（塩・しょうゆ・豆板醤など同じ枠）",
    )
    owned_seasonings: list[str] = Field(
        default_factory=list,
        description="常備調味料名リスト。豆板醤・甜面醤・コチュジャンもここに含める",
    )
    past_feedback: list[RecipeFeedbackIn] = Field(
        default_factory=list,
        description="過去レシピの量・濃淡・星評価",
    )
    leftover_rescue: bool = Field(
        False,
        description="True なら期限間近の食材を主菜と副菜に分けて提案する",
    )
    prioritize_expiry: bool = Field(True, description="賞味期限が近い食材を優先")
    nutrition_priority_ingredients: list[str] = Field(
        default_factory=list,
        description="栄養面で優先したい食材名",
    )

    @field_validator("cooking_time", mode="before")
    @classmethod
    def _cooking_time(cls, value):
        return coerce_cooking_time(value)

    @field_validator("cooking_skill", mode="before")
    @classmethod
    def _cooking_skill(cls, value):
        return coerce_cooking_skill(value)


class UsedIngredient(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: Optional[int] = None
    name: str = ""
    quantity: Optional[Union[float, str]] = Field(
        None, description="数値のみ、または分量不明時は「少々」。単位は含めない"
    )
    used_quantity: Optional[Union[float, str]] = None
    unit: Optional[str] = Field(None, description="単位のみ。quantity と重複させない")
    display_amount: Optional[str] = Field(
        None,
        description="quantity と unit を1回だけ結合した表示。クライアントはこの値を優先",
    )


class MissingIngredient(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str = ""
    quantity: Optional[Union[float, str]] = None
    unit: Optional[str] = None
    category: Optional[str] = None


class TermExplanation(BaseModel):
    """調理が苦手な人向けの、火加減・切り方などのポップアップ説明。"""

    model_config = ConfigDict(extra="allow")

    term: str = Field(..., description="中火、みじん切り など")
    explanation: str = Field(..., description="ポップアップに出す短い説明")
    guide_image_url: Optional[str] = Field(None, description="切り方ガイド画像URL。未設定ならテキストのみ")


class RecipeStep(BaseModel):
    model_config = ConfigDict(extra="allow")

    text: str = ""
    term_explanations: list[TermExplanation] = Field(default_factory=list)


class RecipeDish(BaseModel):
    model_config = ConfigDict(extra="allow")

    slot: str = ""
    recipe_name: str = ""
    category: str = ""
    time: str = ""
    total_calories: Optional[int] = None
    used_ingredients: list[Any] = Field(default_factory=list)
    missing_ingredients: list[Any] = Field(default_factory=list)
    steps: list[Any] = Field(default_factory=list)
    point: str = ""


class NutritionAnalysis(BaseModel):
    """レーダーチャート用 1〜5 と、前向きなアドバイス。"""

    model_config = ConfigDict(extra="allow")

    protein: int = Field(3, ge=1, le=5, description="たんぱく質")
    fat: int = Field(3, ge=1, le=5, description="脂質")
    carbohydrate: int = Field(3, ge=1, le=5, description="炭水化物")
    vitamins: int = Field(3, ge=1, le=5, description="ビタミン類")
    fiber: int = Field(3, ge=1, le=5, description="食物繊維")
    advice: str = Field("", description="肯定的で前向きなコメント")


class GenerateRecipeResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    recipe_name: str = ""
    servings: str = "2人分"
    composition: list[str] = Field(default_factory=list)
    total_calories: int = Field(0, description="献立全体の推定カロリー kcal")
    image_prompt: str = Field(
        "",
        description="現実味のある水彩料理イラスト用の画像生成プロンプト",
    )
    nutrition_supplement_suggestion: str = Field(
        "",
        description="不足栄養を別メニューにせず、追加食材で補う提案",
    )
    included_nutrients: list[str] = Field(default_factory=list)
    missing_nutrients: list[str] = Field(default_factory=list)
    dishes: list[RecipeDish] = Field(default_factory=list)
    used_ingredients: list[Any] = Field(default_factory=list)
    missing_ingredients: list[Any] = Field(default_factory=list)
    steps: list[Any] = Field(default_factory=list)
    time: str = ""
    category: str = ""
    point: str = ""


class NutritionProfileIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    gender: str = ""
    age_group: str = ""
    activity_level: str = ""


class CookingHistoryItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    recipe_name: str = ""
    ingredients: list[str] = Field(default_factory=list)
    cooked_at: Optional[str] = None
    source: Optional[str] = None


class AnalyzeNutritionRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    history: list[CookingHistoryItem] = Field(
        ...,
        min_length=1,
        description="調理済み献立の履歴（栄養バランス診断専用）",
    )
    profile: NutritionProfileIn = Field(default_factory=NutritionProfileIn)
    meal_styles: list[str] = Field(default_factory=list)


class AnalyzeNutritionResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    score: int = 0
    summary: str = ""
    good_points: list[str] = Field(default_factory=list)
    lacking_nutrients: list[str] = Field(default_factory=list)
    recommended_ingredients: list[str] = Field(default_factory=list)
    age_group_advice: str = ""
    advice: str = ""
    nutrition_analysis: NutritionAnalysis = Field(
        default_factory=NutritionAnalysis,
        description="レーダーチャート用 1〜5。この診断APIでのみ返す",
    )


class HealthResponse(BaseModel):
    status: str
    service: str = "smart-kitchen-ai"


class FeaturedRecipeResponse(BaseModel):
    """月イチ特集レシピ。native アプリのホームバナー用。"""

    model_config = ConfigDict(extra="allow")

    target_month: str = Field(..., description='対象月。例: "2026-11"')
    recipe_id: str = Field(..., description="定番レシピ ID")
    recipe_name: str = ""
    admin_comment: str = ""
    recipe_details: Optional[Any] = Field(
        None,
        description="定番レシピの詳細（材料・手順など）。見つからなければ null",
    )


class TastePreferencesIn(BaseModel):
    """食のMBTI 4軸の自己申告ラベル。"""

    model_config = ConfigDict(extra="ignore")

    seasoning: str = Field("", description='味付け。例: "コク旨・甘め" / "さっぱり・酸味"')
    cooking_style: str = Field("", description='調理スタイル。例: "爆速・手軽" / "こだわり・じっくり"')
    health_priority: str = Field("", description='食生活。例: "ヘルスケア" / "美味しさ・満足度重視"')
    adventure_level: str = Field("", description='挑戦度。例: "定番" / "アレンジ・冒険派"')


class CookingLogsSummaryIn(BaseModel):
    """調理履歴の件数サマリー。"""

    model_config = ConfigDict(extra="ignore")

    total_cooked: int = Field(0, ge=0, description="調理した合計回数")
    quick_recipes_count: int = Field(0, ge=0, description="時短・手軽レシピの回数")
    healthy_recipes_count: int = Field(0, ge=0, description="ヘルシー寄りの回数")
    adventurous_recipes_count: int = Field(0, ge=0, description="冒険・アレンジ寄りの回数")


class MBTICalculationRequest(BaseModel):
    """食のMBTI判定リクエスト。"""

    model_config = ConfigDict(extra="ignore")

    user_id: str = Field("", description='匿名ID または登録ユーザーID。例: "user_r2c0nxpe"')
    taste_preferences: TastePreferencesIn = Field(default_factory=TastePreferencesIn)
    cooking_logs_summary: CookingLogsSummaryIn = Field(default_factory=CookingLogsSummaryIn)
    favorites: list[str] = Field(
        default_factory=list,
        description='お気に入り定番レシピ ID。例: ["hamburger", "ginger_pork"]',
    )

    @field_validator("taste_preferences", mode="before")
    @classmethod
    def _coerce_taste_preferences(cls, value):
        return value or {}

    @field_validator("cooking_logs_summary", mode="before")
    @classmethod
    def _coerce_cooking_logs(cls, value):
        return value or {}

    @field_validator("favorites", mode="before")
    @classmethod
    def _coerce_favorites(cls, value):
        if value is None:
            return []
        return value


class MBTIGroupOut(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str = ""
    name: str = ""
    tag: str = ""
    emoji: str = ""
    char_name: str = ""
    color: str = ""
    accent: str = ""
    ink: str = ""
    panel: str = ""


class MBTILetterOut(BaseModel):
    letter: str
    en: str = ""
    ja: str = ""


class MBTICalculationResponse(BaseModel):
    """食のMBTI判定結果。"""

    model_config = ConfigDict(extra="allow")

    user_id: str = ""
    code: str = Field(..., description="4文字タイプ。例: SFHR")
    nickname: str = ""
    catchcopy: str = ""
    strengths: list[str] = Field(default_factory=list)
    genres: list[str] = Field(default_factory=list)
    advice: str = ""
    char_title: str = ""
    group: MBTIGroupOut = Field(default_factory=MBTIGroupOut)
    letters: list[MBTILetterOut] = Field(default_factory=list)
    scores: dict[str, float] = Field(default_factory=dict)
    axis: dict[str, Any] = Field(default_factory=dict)
    confidence: str = Field("low", description="high / mid / low")
    sample_count: int = 0
    provisional: bool = True
    favorites: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Flutter 用確定スキーマ（AI献立と定番レシピで同一構造）
# 調理タイマー関連フィールドは禁止。
# ---------------------------------------------------------------------------

OriginValue = Literal["", "国産", "外国産"]
WashLevel = Literal[1, 2, 3]
DifficultyValue = Literal["", "簡単", "普通", "難しい"]
RecipeSource = Literal["master", "ai", "history", "featured", "prepared", "calendar"]
RecipeRole = Literal["main", "side", "staple", "soup", "dessert", "set"]
GroupRole = Literal["admin", "member"]
HouseholdCustomCode = Literal["reduce_salt", "high_protein", "low_carb", "kids_mild"]
PriceBand = Literal["bottom", "standard", "high", "unknown"]


class NutritionFacts(BaseModel):
    model_config = ConfigDict(extra="ignore")

    calories: float = 0
    protein_g: float = 0
    fat_g: float = 0
    carbohydrate_g: float = 0
    fiber_g: float = 0
    salt_g: float = 0
    included_nutrients: list[str] = Field(default_factory=list)
    missing_nutrients: list[str] = Field(default_factory=list)


class RecipeIngredient(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str
    quantity: Optional[float] = None
    unit: str = ""
    display_amount: str = ""
    is_seasoning: bool = False
    is_required: bool = True
    aliases: list[str] = Field(default_factory=list)


class LatestCookingLog(BaseModel):
    """そのユーザーがこのレシピを作った最新の評価・メモ。履歴の1件であり上書きではない。"""

    model_config = ConfigDict(extra="ignore")

    id: int = 0
    rating: int = 0
    portion: str = ""
    taste_intensity: str = ""
    memo: str = ""
    comment: str = ""
    difficulty: str = ""
    cooked_at: str = ""


class BoostFood(BaseModel):
    """不足栄養をさくっと足せる食材。レシピ遷移はしない。"""

    model_config = ConfigDict(extra="ignore")

    id: str
    name: str
    fills_nutrients: list[str] = Field(default_factory=list)
    prep_text: str = ""
    effort: str = "さくっと"


class RecipeProcedure(BaseModel):
    """手順テキストのみ。timer / timer_sec は受け取っても捨てる。"""

    model_config = ConfigDict(extra="ignore")

    step_no: int = 1
    instruction: str = ""
    term_explanations: list[TermExplanation] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _from_text(cls, data):
        if isinstance(data, str):
            return {"instruction": data.strip()}
        if not isinstance(data, dict):
            return data
        out = dict(data)
        if not str(out.get("instruction") or "").strip():
            out["instruction"] = str(out.get("text") or out.get("body") or "").strip()
        for key in (
            "timer",
            "timers",
            "timer_sec",
            "timer_seconds",
            "step_timer",
            "cook_timer",
            "cooking_timer",
        ):
            out.pop(key, None)
        return out


class Recipe(BaseModel):
    """定番・AI・履歴で共通のレシピ正本。"""

    model_config = ConfigDict(extra="ignore")

    id: str = ""
    source: RecipeSource = "master"
    name: str
    genre: str = ""
    role: RecipeRole = "main"
    difficulty: DifficultyValue = ""
    wash_level: WashLevel = 2
    cooking_minutes: Optional[int] = None
    servings: int = 2
    nutrition: NutritionFacts = Field(default_factory=NutritionFacts)
    ingredients: list[RecipeIngredient] = Field(default_factory=list)
    seasonings: list[RecipeIngredient] = Field(default_factory=list)
    steps: list[RecipeProcedure] = Field(default_factory=list)
    point: str = ""
    image_url: str = Field("", description="外部ストレージ上のサムネイルURL。バイナリは保存しない")
    image_path: str = Field("", description="互換用。image_url と同じ値")
    is_favorite: bool = False
    search_keywords: str = ""
    can_make_ahead: bool = False
    latest_log: Optional[LatestCookingLog] = None
    term_explanations: list[TermExplanation] = Field(default_factory=list)
    boost_foods: list[BoostFood] = Field(default_factory=list)
    missing_nutrients: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unify_image_url(self):
        url = str(self.image_url or self.image_path or "").strip()
        self.image_url = url
        self.image_path = url
        return self


class RecipeSet(BaseModel):
    """主菜+副菜など複数品の献立。中身はすべて Recipe。"""

    model_config = ConfigDict(extra="ignore")

    id: str = ""
    name: str = ""
    leftover_rescue: bool = False
    servings: int = 2
    dishes: list[Recipe] = Field(default_factory=list)
    household_advice: list[str] = Field(default_factory=list)
    reason: str = Field("", description="登録済みレシピを組み合わせた一言理由")


class JoinFamilyRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    invite_token: str = Field(..., min_length=4)


class JoinFamilyResponse(BaseModel):
    user_id: int
    family_group_id: int
    discarded_personal_group_id: Optional[int] = None
    discarded_inventory_lots: int = 0
    discarded_household_settings: bool = False
    message: str = ""


class CreateInviteResponse(BaseModel):
    token: str
    group_id: int
    expires_at: str
    invite_path: str


class EatMealRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    recipe: Optional[Recipe] = None
    recipe_id: str = ""
    prepared_meal_id: Optional[int] = None
    servings: Optional[float] = None
    eater_ids: list[int] = Field(default_factory=list)
    slot: str = ""
    memo: str = ""
    comment: str = Field("", description="互換用。memo に統合")
    quick_comment: str = Field("", description="互換用。memo に統合")
    difficulty: DifficultyValue = ""
    rating: Optional[int] = Field(None, ge=1, le=5, description="星評価。未指定なら前回値または未評価")
    portion: str = Field("", description="量の感想。少なめ / ちょうどよい / 多め")
    taste_intensity: str = Field("", description="味の濃さ。薄め / 普通 / 濃いめ")
    add_implied_staple: bool = True
    idempotency_key: str = Field("", description="ヘッダー Idempotency-Key の代替")

    @model_validator(mode="after")
    def _one_note(self):
        self.memo = str(self.memo or self.comment or self.quick_comment or "").strip()
        return self


class InventoryDeduction(BaseModel):
    lot_id: int
    name: str
    quantity_before: float
    quantity_after: float
    unit: str = ""
    depleted: bool = False


class EatMealResponse(BaseModel):
    cooking_log_id: int
    recipe_id: str = ""
    recipe_name: str
    inventory_deductions: list[InventoryDeduction] = Field(default_factory=list)
    prepared_meal_id: Optional[int] = None
    implied_staple: Optional[dict[str, Any]] = None
    nutrition: NutritionFacts = Field(default_factory=NutritionFacts)
    restocked: list[str] = Field(default_factory=list)
    mbti: dict[str, Any] = Field(default_factory=dict)
    cook_badge_count: int = 0


class InventoryLotIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str
    quantity: Optional[float] = None
    unit: str = ""
    category: str = ""
    expiry_date: str = ""
    origin: OriginValue = ""
    unit_price: Optional[float] = None
    purchase_price: int = 0
    has_stock: bool = True
    image_url: str = Field("", description="レシート画像の外部ストレージURL")


class InventoryLotOut(InventoryLotIn):
    id: int
    group_id: int
    is_active: bool = True
    created_at: str = ""
    price_band: PriceBand = "unknown"
    price_reason: str = ""


class HouseholdSettingsIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    reduce_salt: bool = False
    high_protein: bool = False
    low_carb: bool = False
    kids_mild: bool = False
    notes: str = ""
    ng_codes: list[str] = Field(default_factory=list)
    owned_seasonings: list[str] = Field(default_factory=list)


class HouseholdSettingsOut(HouseholdSettingsIn):
    group_id: int


class AuthGuestRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    device_id: str = Field(..., min_length=4)
    display_name: str = ""
    nickname: str = Field("", description="互換用。display_name に統合")

    @model_validator(mode="after")
    def _one_name(self):
        self.display_name = (self.display_name or self.nickname or "ゲスト").strip()
        return self


class AuthRegisterRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    display_name: str = ""
    username: str = ""
    password: str = ""
    pin: str = ""
    device_id: str = ""
    nickname: str = Field("", description="互換用。display_name に統合")

    @model_validator(mode="after")
    def _password_and_name(self):
        secret = (self.password or self.pin or "").strip()
        if len(secret) < 4:
            raise ValueError("password または pin は4文字以上必要です")
        self.password = secret
        name = (self.display_name or self.username or self.nickname).strip()
        if len(name) < 2:
            raise ValueError("表示名は2文字以上必要です")
        self.display_name = name
        self.username = name
        return self


class AuthLoginRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    display_name: str = ""
    username: str = ""
    password: str = ""
    pin: str = ""

    @model_validator(mode="after")
    def _password_or_pin(self):
        secret = (self.password or self.pin or "").strip()
        if not secret:
            raise ValueError("password または pin が必要です")
        self.password = secret
        name = (self.display_name or self.username).strip()
        if not name:
            raise ValueError("表示名が必要です")
        self.display_name = name
        self.username = name
        return self


class AuthTokenOut(BaseModel):
    token: str
    user_id: int
    username: str
    display_name: str = ""
    is_anonymous: bool
    family_group_id: Optional[int] = None


class UserMeOut(BaseModel):
    id: int
    username: str
    display_name: str = ""
    image_url: str = Field("", description="ユーザーアイコンの外部ストレージURL")
    is_anonymous: bool
    family_group_id: Optional[int] = None
    group_role: str = "admin"
    cook_badge_count: int = 0
    nutrition_badge_count: int = 0
    mbti_code: str = ""
    monthly_food_budget: int = 20000
    default_servings: int = 2
    gender: str = ""
    age_group: str = ""
    activity_level: str = ""
    cooking_skill: str = "普通"


class ProfileUpdateIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    display_name: str = ""
    nickname: str = Field("", description="互換用。display_name に統合")
    image_url: str = ""
    gender: str = ""
    age_group: str = ""
    activity_level: str = ""
    cooking_skill: Optional[str] = None
    daily_calorie_limit: Optional[int] = None
    monthly_food_budget: Optional[int] = None
    default_servings: Optional[int] = None

    @model_validator(mode="after")
    def _one_name(self):
        name = (self.display_name or self.nickname).strip()
        self.display_name = name
        return self


class ShoppingItemIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str
    quantity: Optional[float] = None
    unit: str = ""
    aisle: str = ""
    added_reason: str = ""


class ShoppingItemOut(ShoppingItemIn):
    id: int
    group_id: int
    is_bought: bool = False


class FeedbackIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    recipe_id: str = ""
    recipe_name: str
    portion: str = ""
    taste_intensity: str = ""
    rating: int = 3
    difficulty: DifficultyValue = ""
    comment: str = ""
    cooking_log_id: Optional[int] = None


class CookMemoIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    memo: str = ""


class GenerateCoreRecipeRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    leftover_rescue: bool = False
    servings: int = 2
    genre: str = ""
    cooking_time: str = "20〜30分"
    cooking_skill: str = "普通"
    free_request: str = ""
    allergies: str = ""
    meal_slots: list[str] = Field(default_factory=lambda: ["主菜", "副菜"])


class PreparedMealIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    recipe_id: str = ""
    recipe_name: str
    servings_total: float = 4
    calories_per_serving: float = 0
    protein_g: float = 0
    fat_g: float = 0
    carbohydrate_g: float = 0
    deduct_inventory: bool = True


class PreparedMealOut(BaseModel):
    id: int
    group_id: int
    recipe_id: str = ""
    recipe_name: str
    servings_total: float
    servings_left: float
    calories_per_serving: float = 0
    has_stock: bool = True


class CalendarSlotPref(BaseModel):
    model_config = ConfigDict(extra="ignore")

    date: str = ""
    slot: str = ""
    genre: str = ""
    mood: str = ""
    free_request: str = ""


class CalendarGenerateIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    days: int = 5
    start_date: str = ""
    servings: int = 2
    slots: list[CalendarSlotPref] = Field(
        default_factory=list,
        description="日付・食事枠ごとのジャンル/気分/自由リクエスト。全体設定ではない",
    )


class CalendarSlotUpdateIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    genre: str = ""
    mood: str = ""
    free_request: str = ""


class RecipeRecommendation(BaseModel):
    recipe: Recipe
    reason: str = ""
    fills_nutrients: list[str] = Field(default_factory=list)


class RecipeRecommendationsOut(BaseModel):
    recipe_id: str
    missing_nutrients: list[str] = Field(default_factory=list)
    items: list[RecipeRecommendation] = Field(default_factory=list)
    boost_foods: list[BoostFood] = Field(default_factory=list)


class UnitPriceJudgeOut(BaseModel):
    band: PriceBand
    reason: str
    sample_count: int = 0
    average: Optional[float] = None
    origin: OriginValue = ""
    ignored_unset_origin: bool = False


class DeviceTokenIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    fcm_token: str = Field(..., min_length=8)
    platform: str = ""
    device_name: str = ""


class DeviceTokenOut(BaseModel):
    id: int
    user_id: int
    fcm_token: str
    platform: str = ""
    device_name: str = ""
    is_active: bool = True
    last_seen_at: str = ""


class CookingHistoryItemOut(BaseModel):
    id: int
    user_id: Optional[int] = None
    recipe_id: str = ""
    recipe_name: str
    cooked_at: str
    slot: str = ""
    source: str = ""
    calories: float = 0
    memo: str = ""
    difficulty: str = ""
    image_url: str = ""


class PurchaseHistoryItemOut(BaseModel):
    id: int
    group_id: int
    user_id: Optional[int] = None
    name: str
    quantity: Optional[float] = None
    unit: str = ""
    price: int = 0
    unit_price: Optional[float] = None
    origin: str = ""
    image_url: str = Field("", description="レシート画像URL。バイナリは返さない")
    purchased_at: str = ""


class PaginatedCookingHistory(BaseModel):
    items: list[CookingHistoryItemOut] = Field(default_factory=list)
    total_count: int = 0
    limit: int = 20
    offset: int = 0


class PaginatedPurchaseHistory(BaseModel):
    items: list[PurchaseHistoryItemOut] = Field(default_factory=list)
    total_count: int = 0
    limit: int = 20
    offset: int = 0
