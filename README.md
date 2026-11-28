# Smart Kitchen AI

家の在庫と献立のあいだにある **小さな手間を消す**、個人開発のキッチンアプリです。

料理そのものより先に起きていること——在庫を思い出す、レシートを転記する、献立をゼロから考える——を、できるだけ画面遷移なしで済ませます。コンセプトは **摩擦ゼロ / Less is More**。

---

## 概要とコンセプト

「何作る？」の前に、人は冷蔵庫を開け、期限を思い出し、足りないものを買い物メモに書く。その摩擦を減らすのがこのアプリです。

- **入力を減らす**: 数量が分からなくても「ある」だけで在庫になる。レシート画像は確認リスト経由で 1 タップ登録。
- **記憶する**: 前回の人数・味の濃さ・評価を初期値にする。連打しても在庫は二重に減らない。
- **創らない**: AI はオリジナル料理を増やさない。登録済みの定番レシピから、今の在庫に合う組み合わせを選ぶ。

Streamlit で家庭向けの体験を先に固め、同じ仕様を **FastAPI + Flutter** に移植しています。

**公開デモ:** [https://smart-kitchen-ai-recipe.streamlit.app](https://smart-kitchen-ai-recipe.streamlit.app)

---

## 主な機能

| 機能 | 内容 |
| --- | --- |
| 在庫管理 | ロット単位の数量・期限。「ある / ない」だけでも登録可。作り置きも在庫として扱う |
| レシート解析 | 画像から食材・数量・期限の候補を出し、確認してから在庫へ |
| レシピ照合 | 今あるもので作れる／あと少しで作れる、を定番カタログと突き合わせる |
| AI 献立 | Gemini は創作せず、登録済みレシピ ID の組み合わせを返す |
| 献立カレンダー | 最大 5 日。主菜+副菜などスロット単位。残り物はごちゃ混ぜにしない |
| 世帯カスタム | 減塩・高タンパク・糖質オフ・子供向け。アレルギー / NG 食材 |
| 家族グループ | 招待トークンで世帯を共有 |
| 調理の記憶 | 評価は上書きせず追記。詳細画面は前回評価を初期表示 |
| その他 | 食の MBTI、単価の目安、不足栄養を足せるおすすめ食材（レシピ遷移なし） |

---

## 技術構成

プロトタイプを Streamlit で検証したあと、モバイル前提の API と UI に切り出しています。

```mermaid
flowchart LR
  subgraph web [Web デモ]
    ST[Streamlit :8502]
    IDB[(inventory.db)]
    ST --- IDB
  end
  subgraph mobile [モバイル刷新]
    FL[Flutter]
    API[FastAPI :8002]
    SDB[(smart_kitchen.db)]
    FL -->|REST JSON| API
    API --- SDB
  end
  CAT[定番カタログ / 共通 Recipe スキーマ]
  ST --> CAT
  API --> CAT
  GEM[Gemini]
  ST -.-> GEM
  API -.-> GEM
```

| 層 | 役割 |
| --- | --- |
| **Streamlit** (`streamlit_app/`) | 現行の Web デモ。UX の参照実装。家庭データは `inventory.db` |
| **FastAPI** (`api/core_app.py`) | Flutter 向けの確定 API。在庫・献立・評価・冪等キー。DB は `smart_kitchen.db`（本番の `inventory.db` には触れない） |
| **Flutter** (`flutter_app/`) | 在庫 / レシピ / 献立 / マイページ。API クライアントは `Idempotency-Key` を付与 |
| **Gemini** | レシート解析・栄養コメント・定番 ID の選定。キーは Secrets / 環境変数のみ |

互換用のレシピ生成 API は `uvicorn app:app`（`api/main.py`）です。Flutter の本線は `uvicorn api.core_app:app --port 8002` です。

---

## 技術的こだわり

### 1. 冪等性による連打対策

「食べた」や在庫追加、家族参加は `Idempotency-Key` を 24 時間保持します。同じキーの再送は在庫を再減算せず、前回の成功レスポンスを返します（`Idempotent-Replay: true`）。モバイルの通信リトライと、ボタン連打の両方を同じ仕組みで吸収します。

### 2. AI と定番レシピのスキーマ統一

定番カタログも AI 献立も、同じ `Recipe` / `RecipeSet` です。タイマーフィールドは持たせません。AI 経路はオリジナルの手順を増やさず、登録済み ID をスロット（主菜・副菜など）に割り当てます。UI は「AI 用の別カード」を持たないので、評価・検索・カレンダーが一本化されます。

### 3. 摩擦ゼロの細部

- レシピ検索はひらがな / カタカナ / 別名（しょうがやき → 豚の生姜焼き）を吸収
- 「何人分」はユーザーごとに記憶
- 不足栄養のおすすめ食材はチップと下処理だけで、別レシピへ飛ばない
- 料理スキル「苦手」のときだけ、切り方のガイドを出す

### 4. データを壊さない分割

Streamlit の `inventory.db` は CREATE / ALTER のみ。Flutter 用 API は別ファイルの SQLite で、既存の家庭データを実験用スキーマから守っています。

---

## ローカル起動

Python 3.11+ を想定しています。Gemini キーが無くても、定番カタログとスタブ献立は動きます。

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

`.env` または `streamlit_app/.streamlit/secrets.toml` に `GEMINI_API_KEY` を入れます。実キーはコミットしないでください。

```bash
# Web デモ（Cloud と同じ入口）
streamlit run app.py --server.port 8502

# Flutter 向け API
uvicorn api.core_app:app --host 127.0.0.1 --port 8002
# 互換 API
uvicorn api.main:app --host 127.0.0.1 --port 8000
```

Flutter は SDK 導入後:

```bash
cd flutter_app
flutter run --dart-define=API_BASE_URL=http://127.0.0.1:8002
```

### テスト

```bash
python -m unittest api.tests.test_core_logic -v
python -m unittest streamlit_app.test_ux_friction -v
```

---

## リポジトリ構成

```
.
├── app.py                 # Streamlit Cloud の入口（本体は streamlit_app/）
├── api_core.py            # uvicorn api_core:app（Flutter 確定 API のエイリアス）
├── api/                   # FastAPI（スキーマ・冪等性・在庫・献立）
├── flutter_app/           # Flutter クライアント
├── streamlit_app/         # Web デモ（参照実装）
│   ├── app_streamlit.py
│   ├── master_catalog.py  # 定番レシピ
│   └── assets/            # 水彩イラスト（アプリ用に生成）
├── .env.example
└── secrets.toml.example
```

定番料理の画像は写真素材ではなく、アプリ用の水彩イラストです。`streamlit_app/assets/images/` に自分で置いた写真は Git 対象外です。

---

## 環境変数

| 変数 | 用途 |
| --- | --- |
| `GEMINI_API_KEY` | レシート解析・AI 選定。未設定ならカタログ / スタブ |
| `ADMIN_USERNAME` / `ADMIN_PASSWORD_HASH` | Streamlit の管理者パネル（任意） |
| `MAINTENANCE_MODE` | 一般ユーザーの一時遮断 |
| `SMART_KITCHEN_API_DB_PATH` | FastAPI の SQLite パス上書き |
| `SMART_KITCHEN_V2_AI_STUB` | API テスト時に Gemini をスタブ化 |

---

学生の個人開発です。API キー・家庭の在庫 DB・管理者パスワードはリポジトリに含めていません。
