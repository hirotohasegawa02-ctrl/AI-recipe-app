# -*- coding: utf-8 -*-
import unittest

import ux_friction


class UxFrictionTests(unittest.TestCase):
    def test_search_aliases_ginger_pork(self):
        master = {"id": "ginger-pork", "name": "豚の生姜焼き", "ingredients": [{"name": "豚肉"}]}
        self.assertTrue(ux_friction.master_matches_query(master, "しょうがやき"))
        self.assertTrue(ux_friction.master_matches_query(master, "ショウガ焼き"))
        self.assertTrue(ux_friction.master_matches_query(master, "生姜焼き"))

    def test_search_aliases_mapo(self):
        master = {"id": "mapo-tofu", "name": "麻婆豆腐", "ingredients": [{"name": "豆腐"}]}
        self.assertTrue(ux_friction.master_matches_query(master, "マーボー"))
        self.assertTrue(ux_friction.master_matches_query(master, "まーぼーどうふ"))

    def test_boost_foods_match_vitamin(self):
        foods = ux_friction.boost_foods_for(["ビタミンC"])
        names = [row["name"] for row in foods]
        self.assertTrue(any("トマト" in name or "キウイ" in name or "みかん" in name for name in names))
        self.assertTrue(all(row.get("prep_text") for row in foods))

    def test_cutting_terms_have_images(self):
        found = ux_friction.terms_in_text("玉ねぎをみじん切りにして、豚肉は薄切りにする")
        terms = {row["term"] for row in found}
        self.assertIn("みじん切り", terms)
        self.assertIn("薄切り", terms)
        images = [row.get("guide_image_url") for row in found if row["term"] in ("みじん切り", "薄切り")]
        self.assertTrue(all(images))

    def test_portion_alias(self):
        options = ["少なめ", "ちょうどいい", "多め"]
        self.assertEqual(ux_friction.map_portion_option("ちょうどよい", options), "ちょうどいい")

    def test_stub_leftover_picks_main_and_side(self):
        catalog = [
            {"id": "a", "role": "main", "title": "肉じゃが"},
            {"id": "b", "role": "side", "title": "おひたし"},
        ]
        out = ux_friction.stub_pick_dishes(catalog, ["主菜"], leftover=True)
        roles = {row["role"] for row in out["dishes"]}
        self.assertEqual(roles, {"main", "side"})
        self.assertEqual(len(out["dishes"]), 2)


if __name__ == "__main__":
    unittest.main()
