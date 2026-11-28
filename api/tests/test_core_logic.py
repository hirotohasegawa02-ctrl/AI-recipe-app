# -*- coding: utf-8 -*-
from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

from api.db import connect
from api.models import SCHEMA_VERSION, strip_timer_fields
from api.schemas import EatMealRequest, InventoryLotIn, NutritionFacts, Recipe, RecipeIngredient
from api.services.recommend import recommend_for_recipe
from api.services import auth as auth_svc
from api.services import eat as eat_svc
from api.services import family as family_svc
from api.services import inventory as inventory_svc
from api.services import pricing as pricing_svc
from api.services.recipes import recipe_from_payload, recipe_set_from_ai


def _conn():
    handle, path = tempfile.mkstemp(suffix=".db")
    os.close(handle)
    return connect(path), path


class SchemaTests(unittest.TestCase):
    def test_schema_version_and_no_timer_columns(self):
        conn, path = _conn()
        try:
            version = conn.execute(
                "SELECT schema_value FROM schema_meta WHERE schema_key = 'schema_version'"
            ).fetchone()["schema_value"]
            self.assertEqual(version, str(SCHEMA_VERSION))
            cols = {
                row["name"]
                for table in ("recipes", "recipe_steps", "cooking_logs")
                for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
            }
            self.assertNotIn("timer", cols)
            self.assertNotIn("timer_sec", cols)
            self.assertNotIn("timer_seconds", cols)
            tables = {
                row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            self.assertIn("user_devices", tables)
            self.assertIn("idempotency_keys", tables)
            self.assertIn("cutting_terms", tables)
            recipe_cols = {
                row["name"] for row in conn.execute("PRAGMA table_info(recipes)").fetchall()
            }
            self.assertIn("search_keywords", recipe_cols)
            log_cols = {
                row["name"] for row in conn.execute("PRAGMA table_info(cooking_logs)").fetchall()
            }
            self.assertIn("rating", log_cols)
            self.assertIn("portion", log_cols)
            self.assertIn("taste_intensity", log_cols)
            for table in ("users", "recipes", "purchases"):
                col_types = {
                    row["name"]: str(row["type"] or "").upper()
                    for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
                }
                self.assertIn("image_url", col_types)
                self.assertNotEqual(col_types["image_url"], "BLOB")
        finally:
            conn.close()
            Path(path).unlink(missing_ok=True)


class RecipeUnifyTests(unittest.TestCase):
    def test_ai_and_master_share_recipe_model_and_drop_timers(self):
        ai_raw = {
            "recipe_name": "残り物炒め",
            "difficulty": "普通",
            "wash_level": 2,
            "timer_sec": 600,
            "nutrition": {"calories": 430, "protein_g": 22, "fat_g": 12, "carbohydrate_g": 40},
            "ingredients": [{"name": "トマト", "quantity": 2, "unit": "個"}],
            "seasonings": [{"name": "しょうゆ", "quantity": None, "is_seasoning": True}],
            "steps": [{"text": "切る", "timer": 30, "timer_sec": 30}, {"instruction": "炒める"}],
        }
        master_raw = {
            "id": "ginger-pork",
            "name": "豚の生姜焼き",
            "source": "master",
            "difficulty": "簡単",
            "wash_up_score": 1,
            "ingredients": [{"name": "豚肉", "quantity": 300, "unit": "g"}],
            "steps": ["豚肉を焼く"],
        }
        ai_recipe = recipe_from_payload(ai_raw, source="ai")
        master_recipe = recipe_from_payload(master_raw, source="master")
        self.assertIsInstance(ai_recipe, Recipe)
        self.assertIsInstance(master_recipe, Recipe)
        self.assertEqual(ai_recipe.difficulty, "普通")
        self.assertEqual(ai_recipe.wash_level, 2)
        self.assertEqual(master_recipe.wash_level, 1)
        dumped = ai_recipe.model_dump()
        self.assertNotIn("timer", dumped)
        self.assertNotIn("timer_sec", dumped)
        self.assertTrue(all("timer" not in step.model_dump() for step in ai_recipe.steps))
        stripped = strip_timer_fields(ai_raw)
        self.assertNotIn("timer_sec", stripped)
        menu = recipe_set_from_ai({"recipe_name": "セット", "dishes": [ai_raw, master_raw]})
        self.assertEqual(len(menu.dishes), 2)
        self.assertTrue(all(isinstance(d, Recipe) for d in menu.dishes))


class JoinFamilyTests(unittest.TestCase):
    def test_guest_inventory_is_discarded_on_join(self):
        conn, path = _conn()
        try:
            host = auth_svc.create_guest(conn, "host-device-0001", "ホスト")
            guest = auth_svc.create_guest(conn, "guest-device-0002", "ゲスト")
            inventory_svc.add_lot(
                conn,
                int(host["family_group_id"]),
                InventoryLotIn(name="トマト", quantity=3, unit="個", origin="国産"),
                int(host["id"]),
            )
            inventory_svc.add_lot(
                conn,
                int(guest["family_group_id"]),
                InventoryLotIn(name="オクラ", quantity=5, unit="本", origin="国産"),
                int(guest["id"]),
            )
            invite = family_svc.create_invite(conn, int(host["family_group_id"]), int(host["id"]))
            result = family_svc.join_family(conn, guest, invite["token"])
            self.assertEqual(result["family_group_id"], int(host["family_group_id"]))
            self.assertEqual(result["discarded_personal_group_id"], int(guest["family_group_id"]))
            self.assertGreaterEqual(result["discarded_inventory_lots"], 1)
            joined = auth_svc.get_user_by_id(conn, int(guest["id"]))
            lots = inventory_svc.list_lots(conn, int(joined["family_group_id"]))
            names = {row["name"] for row in lots}
            self.assertIn("トマト", names)
            self.assertNotIn("オクラ", names)
            old_active = conn.execute(
                "SELECT COUNT(*) AS n FROM inventory_lots WHERE group_id = ? AND is_active = 1",
                (guest["family_group_id"],),
            ).fetchone()["n"]
            self.assertEqual(old_active, 0)
        finally:
            conn.close()
            Path(path).unlink(missing_ok=True)


class PricingTests(unittest.TestCase):
    def test_unset_origin_is_excluded_from_averages(self):
        conn, path = _conn()
        try:
            user = auth_svc.create_guest(conn, "price-device-0003", "家計")
            gid = int(user["family_group_id"])
            inventory_svc.add_lot(conn, gid, InventoryLotIn(name="トマト", quantity=1, unit="個", origin="国産", unit_price=100, purchase_price=100), int(user["id"]))
            inventory_svc.add_lot(conn, gid, InventoryLotIn(name="トマト", quantity=1, unit="個", origin="国産", unit_price=110, purchase_price=110), int(user["id"]))
            inventory_svc.add_lot(conn, gid, InventoryLotIn(name="トマト", quantity=1, unit="個", origin="", unit_price=900, purchase_price=900), int(user["id"]))
            inventory_svc.add_lot(conn, gid, InventoryLotIn(name="トマト", quantity=1, unit="個", origin="外国産", unit_price=40, purchase_price=40), int(user["id"]))
            judged = pricing_svc.judge_unit_price(conn, gid, "トマト", "個", "国産", 200)
            self.assertEqual(judged["band"], "high")
            self.assertFalse(judged["ignored_unset_origin"])
            self.assertLess(judged["average"], 200)
            unset = pricing_svc.judge_unit_price(conn, gid, "トマト", "個", "", 900)
            self.assertEqual(unset["band"], "unknown")
            self.assertTrue(unset["ignored_unset_origin"])
            samples = pricing_svc.comparable_unit_prices(conn, gid, "トマト", "個", "国産")
            self.assertTrue(all(price < 200 for price in samples))
            self.assertNotIn(900, samples)
        finally:
            conn.close()
            Path(path).unlink(missing_ok=True)


class EatTests(unittest.TestCase):
    def test_eat_deducts_inventory_adds_staple_and_logs(self):
        conn, path = _conn()
        try:
            user = auth_svc.create_guest(conn, "eat-device-0004", "調理")
            gid = int(user["family_group_id"])
            inventory_svc.add_lot(
                conn,
                gid,
                InventoryLotIn(name="トマト", quantity=3, unit="個", origin="国産"),
                int(user["id"]),
            )
            recipe = recipe_from_payload(
                {
                    "id": "tomato-salad",
                    "name": "トマトサラダ",
                    "difficulty": "簡単",
                    "wash_level": 1,
                    "nutrition": {"calories": 80, "protein_g": 2, "fat_g": 1, "carbohydrate_g": 10},
                    "ingredients": [{"name": "トマト", "quantity": 1, "unit": "個"}],
                    "steps": ["切って盛る"],
                },
                source="ai",
            )
            result = eat_svc.eat_meal(
                conn,
                user,
                EatMealRequest(recipe=recipe, slot="夜", memo="さっぱり"),
            )
            lot = conn.execute(
                "SELECT quantity, has_stock FROM inventory_lots WHERE group_id = ? AND name = ?",
                (gid, "トマト"),
            ).fetchone()
            self.assertEqual(lot["quantity"], 2)
            self.assertEqual(lot["has_stock"], 1)
            self.assertIsNotNone(result["implied_staple"])
            self.assertGreater(result["implied_staple"]["calories"], 0)
            self.assertGreater(result["nutrition"].calories, 80)
            log = conn.execute("SELECT * FROM cooking_logs WHERE id = ?", (result["cooking_log_id"],)).fetchone()
            self.assertEqual(log["memo"], "さっぱり")
            nutrition_n = conn.execute(
                "SELECT COUNT(*) AS n FROM nutrition_logs WHERE cooking_log_id = ?",
                (result["cooking_log_id"],),
            ).fetchone()["n"]
            self.assertEqual(nutrition_n, 1)
            self.assertGreaterEqual(result["cook_badge_count"], 1)
            self.assertEqual(result["mbti"]["sample_count"], 1)
        finally:
            conn.close()
            Path(path).unlink(missing_ok=True)


class CoreApiEndpointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        handle, path = tempfile.mkstemp(suffix=".db")
        os.close(handle)
        cls.db_path = path
        os.environ["SMART_KITCHEN_API_DB_PATH"] = path
        os.environ["SMART_KITCHEN_V2_AI_STUB"] = "1"
        from fastapi.testclient import TestClient
        from api.core_app import app

        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        cls.client.close()
        from api.db import dispose_engines

        dispose_engines()
        Path(cls.db_path).unlink(missing_ok=True)

    def _guest(self, device, nick):
        res = self.client.post("/api/auth/guest", json={"device_id": device, "nickname": nick})
        self.assertEqual(res.status_code, 200, res.text)
        data = res.json()
        return {"Authorization": f"Bearer {data['token']}"}, data

    def test_join_family_and_eat_endpoints(self):
        host_headers, host = self._guest("api-host-device-01", "ホスト")
        guest_headers, guest = self._guest("api-guest-device-02", "ゲスト")
        added = self.client.post(
            "/api/inventory",
            headers=guest_headers,
            json={"name": "オクラ", "quantity": 4, "unit": "本", "origin": "国産"},
        )
        self.assertEqual(added.status_code, 200, added.text)
        invite = self.client.post("/api/groups/invites", headers=host_headers)
        self.assertEqual(invite.status_code, 200, invite.text)
        joined = self.client.post(
            "/api/users/join_family",
            headers=guest_headers,
            json={"invite_token": invite.json()["token"]},
        )
        self.assertEqual(joined.status_code, 200, joined.text)
        self.assertEqual(joined.json()["family_group_id"], host["family_group_id"])
        lots = self.client.get("/api/inventory", headers=guest_headers)
        names = {row["name"] for row in lots.json()}
        self.assertNotIn("オクラ", names)

        self.client.post(
            "/api/inventory",
            headers=guest_headers,
            json={"name": "トマト", "quantity": 2, "unit": "個", "origin": "国産"},
        )
        eaten = self.client.post(
            "/api/meals/eat",
            headers=guest_headers,
            json={
                "slot": "夜",
                "recipe": {
                    "id": "api-tomato",
                    "name": "トマトサラダ",
                    "difficulty": "簡単",
                    "wash_level": 1,
                    "nutrition": {"calories": 90},
                    "ingredients": [{"name": "トマト", "quantity": 1, "unit": "個"}],
                    "steps": [{"instruction": "切る"}],
                },
            },
        )
        self.assertEqual(eaten.status_code, 200, eaten.text)
        body = eaten.json()
        self.assertTrue(body["inventory_deductions"])
        self.assertIsNotNone(body["implied_staple"])
        self.assertGreater(body["nutrition"]["calories"], 90)
        self.assertNotIn("timer", body)

    def test_eat_idempotency_replays_without_second_write(self):
        headers, _user = self._guest("idem-device-0001", "連打")
        self.client.post(
            "/api/inventory",
            headers=headers,
            json={"name": "キャベツ", "quantity": 3, "unit": "個", "origin": "国産"},
        )
        payload = {
            "slot": "昼",
            "recipe": {
                "id": "idem-cabbage",
                "name": "キャベツ炒め",
                "difficulty": "簡単",
                "wash_level": 1,
                "nutrition": {"calories": 70},
                "ingredients": [{"name": "キャベツ", "quantity": 1, "unit": "個"}],
                "steps": [{"instruction": "炒める"}],
            },
        }
        first = self.client.post(
            "/api/meals/eat",
            headers={**headers, "Idempotency-Key": "eat-cabbage-1"},
            json=payload,
        )
        second = self.client.post(
            "/api/meals/eat",
            headers={**headers, "Idempotency-Key": "eat-cabbage-1"},
            json=payload,
        )
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(second.status_code, 200, second.text)
        self.assertEqual(first.json()["cooking_log_id"], second.json()["cooking_log_id"])
        self.assertEqual(second.headers.get("idempotent-replay"), "true")
        lots = self.client.get("/api/inventory", headers=headers).json()
        cabbage = next(row for row in lots if row["name"] == "キャベツ")
        self.assertEqual(cabbage["quantity"], 2)
        history = self.client.get(
            f"/api/users/{_user['user_id']}/cooking_history",
            headers=headers,
            params={"limit": 20, "offset": 0},
        )
        self.assertEqual(history.status_code, 200, history.text)
        self.assertEqual(history.json()["total_count"], 1)

    def test_device_token_and_paginated_shopping_history(self):
        headers, user = self._guest("device-token-0001", "通知")
        saved = self.client.put(
            "/api/users/me/devices",
            headers=headers,
            json={"fcm_token": "fcm-token-android-abcdef", "platform": "android", "device_name": "Pixel"},
        )
        self.assertEqual(saved.status_code, 200, saved.text)
        again = self.client.put(
            "/api/users/me/devices",
            headers=headers,
            json={"fcm_token": "fcm-token-android-abcdef", "platform": "android"},
        )
        self.assertEqual(again.json()["id"], saved.json()["id"])
        devices = self.client.get("/api/users/me/devices", headers=headers)
        self.assertEqual(len(devices.json()), 1)
        for i in range(3):
            self.client.post(
                "/api/inventory",
                headers=headers,
                json={
                    "name": "にんじん",
                    "quantity": 1,
                    "unit": "本",
                    "origin": "国産",
                    "purchase_price": 80,
                    "image_url": f"https://cdn.example.com/receipts/{i}.jpg",
                },
            )
        page = self.client.get(
            f"/api/family/{user['family_group_id']}/shopping_history",
            headers=headers,
            params={"limit": 2, "offset": 0},
        )
        self.assertEqual(page.status_code, 200, page.text)
        body = page.json()
        self.assertEqual(body["limit"], 2)
        self.assertEqual(body["offset"], 0)
        self.assertGreaterEqual(body["total_count"], 3)
        self.assertEqual(len(body["items"]), 2)
        self.assertTrue(all(item["image_url"].startswith("https://") for item in body["items"]))

    def test_display_name_memo_unify_recommendations_and_slot_prefs(self):
        headers, user = self._guest("unify-device-0001", "表示名ユーザー")
        self.assertEqual(user["display_name"], "表示名ユーザー")
        self.assertNotIn("nickname", user)
        self.client.post(
            "/api/inventory",
            headers=headers,
            json={"name": "豚肉", "quantity": 200, "unit": "g", "origin": "国産"},
        )
        eaten = self.client.post(
            "/api/meals/eat",
            headers=headers,
            json={
                "quick_comment": "味が濃かったので次は薄める",
                "recipe": {
                    "id": "unify-pork",
                    "name": "豚肉炒め",
                    "difficulty": "普通",
                    "wash_level": 2,
                    "nutrition": {"calories": 400, "protein_g": 20},
                    "ingredients": [{"name": "豚肉", "quantity": 100, "unit": "g"}],
                    "steps": [{"instruction": "炒める"}],
                },
            },
        )
        self.assertEqual(eaten.status_code, 200, eaten.text)
        history = self.client.get(
            f"/api/users/{user['user_id']}/cooking_history",
            headers=headers,
        )
        self.assertEqual(history.status_code, 200, history.text)
        self.assertEqual(history.json()["items"][0]["memo"], "味が濃かったので次は薄める")

        recs = self.client.get("/api/recipes/unify-pork/recommendations", headers=headers)
        self.assertEqual(recs.status_code, 200, recs.text)
        self.assertIn("items", recs.json())
        self.assertIn("missing_nutrients", recs.json())

        plan = self.client.post(
            "/api/calendar/generate",
            headers=headers,
            json={"days": 2, "slots": [{"date": "", "slot": "夜", "genre": "和食"}]},
        )
        self.assertEqual(plan.status_code, 200, plan.text)
        self.assertIn("days_plan", plan.json())
        self.assertNotIn("extra_total", plan.json())
        first = plan.json()["slots"][0]
        updated = self.client.patch(
            f"/api/calendar/slots/{first['id']}",
            headers=headers,
            json={"genre": "中華", "mood": "時短", "free_request": "野菜多め"},
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["genre"], "中華")
        self.assertEqual(updated.json()["mood"], "時短")

    def test_search_latest_log_boost_foods_cutting_and_catalog_menu(self):
        headers, user = self._guest("ux-friction-0001", "摩擦ゼロ")
        ginger = self.client.get("/api/recipes", headers=headers, params={"q": "しょうがやき"})
        self.assertEqual(ginger.status_code, 200, ginger.text)
        ginger_names = [row["name"] for row in ginger.json()]
        self.assertTrue(any("生姜" in name for name in ginger_names), ginger_names)
        mapo = self.client.get("/api/recipes", headers=headers, params={"q": "マーボー"})
        self.assertTrue(any("麻婆" in row["name"] for row in mapo.json()), mapo.text)
        v2 = self.client.get("/api/v2/recipes", headers=headers, params={"q": "麻婆"})
        self.assertTrue(any("麻婆" in row["name"] for row in v2.json().get("recipes") or []))

        catalog = self.client.get("/api/recipes", headers=headers)
        self.assertEqual(catalog.status_code, 200, catalog.text)
        catalog_ids = {row["id"] for row in catalog.json()}
        target = next(row for row in catalog.json() if "生姜" in row["name"])
        rid = target["id"]
        self.client.post(
            "/api/inventory",
            headers=headers,
            json={"name": "豚肉", "quantity": 600, "unit": "g", "origin": "国産"},
        )
        first = self.client.post(
            "/api/meals/eat",
            headers=headers,
            json={
                "recipe_id": rid,
                "rating": 3,
                "memo": "初回メモ",
                "portion": "少なめ",
                "taste_intensity": "薄め",
            },
        )
        second = self.client.post(
            "/api/meals/eat",
            headers=headers,
            json={
                "recipe_id": rid,
                "rating": 5,
                "memo": "二回目はちょうどよい",
                "portion": "ちょうどよい",
                "taste_intensity": "普通",
            },
        )
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(second.status_code, 200, second.text)
        self.assertNotEqual(first.json()["cooking_log_id"], second.json()["cooking_log_id"])
        detail = self.client.get(f"/api/recipes/{rid}", headers=headers)
        self.assertEqual(detail.status_code, 200, detail.text)
        latest = detail.json().get("latest_log") or {}
        self.assertEqual(latest.get("memo"), "二回目はちょうどよい")
        self.assertEqual(latest.get("rating"), 5)
        self.assertEqual(latest.get("portion"), "ちょうどよい")
        history = self.client.get(
            f"/api/users/{user['user_id']}/cooking_history",
            headers=headers,
        )
        self.assertGreaterEqual(history.json()["total_count"], 2)

        recs = self.client.get(f"/api/recipes/{rid}/recommendations", headers=headers)
        self.assertEqual(recs.status_code, 200, recs.text)
        foods = recs.json().get("boost_foods") or []
        self.assertTrue(foods)
        self.assertTrue(foods[0].get("prep_text"))
        self.assertTrue(detail.json().get("boost_foods"))

        patched = self.client.patch("/api/users/me", headers=headers, json={"cooking_skill": "苦手"})
        self.assertEqual(patched.status_code, 200, patched.text)
        self.assertEqual(patched.json()["cooking_skill"], "苦手")
        beginner = self.client.get(f"/api/recipes/{rid}", headers=headers)
        terms = beginner.json().get("term_explanations") or []
        self.assertTrue(terms, beginner.text)
        with_image = [row for row in terms if row.get("guide_image_url")]
        self.assertTrue(with_image, terms)

        plan = self.client.post("/api/calendar/generate", headers=headers, json={"days": 2})
        self.assertEqual(plan.status_code, 200, plan.text)
        self.assertTrue(plan.json().get("combination_reason") or plan.json().get("reason"))
        for slot in plan.json()["slots"]:
            self.assertIn(slot["recipe"]["id"], catalog_ids)

        menu = self.client.post(
            "/api/recipes/generate",
            headers=headers,
            json={"leftover_rescue": True, "meal_slots": ["主菜", "副菜"]},
        )
        self.assertEqual(menu.status_code, 200, menu.text)
        dish_ids = [dish["id"] for dish in menu.json().get("dishes") or []]
        self.assertGreaterEqual(len(dish_ids), 2)
        self.assertTrue(set(dish_ids) <= catalog_ids)
        self.assertTrue(menu.json().get("reason") or menu.json().get("household_advice"))


class RecommendFilterTests(unittest.TestCase):
    def test_main_recipe_does_not_recommend_mains_or_staples(self):
        source = Recipe(
            id="ginger-pork",
            name="豚の生姜焼き",
            role="main",
            ingredients=[RecipeIngredient(name="豚肉", quantity=300, unit="g")],
        )
        pasta = Recipe(
            id="tomato-pasta",
            name="トマトパスタ",
            role="main",
            ingredients=[RecipeIngredient(name="トマト", quantity=2, unit="個")],
            nutrition=NutritionFacts(protein_g=12, fiber_g=4, carbohydrate_g=50),
        )
        stirfry = Recipe(
            id="vegetable-stirfry",
            name="野菜炒め",
            role="main",
            ingredients=[RecipeIngredient(name="キャベツ", quantity=0.5, unit="個")],
        )
        broccoli = Recipe(
            id="broccoli-salt",
            name="ブロッコリーの塩ゆで",
            role="side",
            ingredients=[RecipeIngredient(name="ブロッコリー", quantity=1, unit="株")],
        )
        soup = Recipe(
            id="miso-soup",
            name="わかめの味噌汁",
            role="soup",
            ingredients=[RecipeIngredient(name="豆腐", quantity=0.5, unit="丁")],
        )
        out = recommend_for_recipe(source, [pasta, stirfry, broccoli, soup])
        ids = [item.recipe.id for item in out.items]
        self.assertNotIn("tomato-pasta", ids)
        self.assertNotIn("vegetable-stirfry", ids)
        self.assertTrue(ids)
        self.assertTrue(set(ids) <= {"broccoli-salt", "miso-soup"})


if __name__ == "__main__":
    unittest.main()
