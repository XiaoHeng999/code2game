import unittest

from evaluate_scenes import bridge_pass, route_suite


class SceneEvaluationTests(unittest.TestCase):
    def test_movement_alone_does_not_satisfy_an_interaction(self):
        row = dict(interaction_planned=True, timing_ok=True, seconds=5, samples=3,
                   first_hits={"ground":3}, eye_ray_hits_chest=True, inside_box_xy=False,
                   gap_to_box_xy_m=.6)
        self.assertTrue(bridge_pass(row, 10))
        for change in [dict(interaction_planned=False), dict(timing_ok=False), dict(seconds=11),
                       dict(first_hits={"ground":2}), dict(eye_ray_hits_chest=False),
                       dict(inside_box_xy=True), dict(gap_to_box_xy_m=.9)]:
            with self.subTest(change=change):
                self.assertFalse(bridge_pass(dict(row, **change), 10))

    def test_template_suite_covers_rejections_and_successes(self):
        cases = route_suite()
        self.assertTrue(any(r["expected"] is None for r in cases))
        self.assertTrue(any(r["expected"] and r["passed"] for r in cases))

    def test_template_regressions(self):
        for row in route_suite():
            with self.subTest(name=row["name"], prompt=row["prompt"]):
                self.assertEqual(row["shape"], row["expected"])

    def test_compounds_motion_and_static_controls(self):
        from pathlib import Path
        from backend_router import Router
        router = Router(Path(__file__).with_name("backends.adaptive.json"))
        cases = [
            ("Rock wall", "Stone masonry", None),
            ("Coin holder", "Leather wallet", None),
            ("宝箱钥匙", "一把铜钥匙", None),
            ("金币袋", "布袋", None),
            ("Crate", "A lid that opens on command", None),
            ("木箱", "无需贴图，但箱盖可开合", None),
            ("Wooden chest", "No engraving, with a movable lid", None),
            ("旧宝箱", "不需要打开，保持闭合", "chest"),
            ("木箱", "无需旋转或开合", "crate"),
            ("Gold_coin_02", "No animation", "coin"),
            ("Weathered rock", "Grey stone", "rock"),
            ("Closed chest", "Inspect without opening the lid", "chest"),
            ("金币", "一枚普通金币", "coin"),
            ("小石头", "普通石头", "rock"),
        ]
        for name, prompt, expected in cases:
            with self.subTest(name=name, prompt=prompt):
                route = router.asset("mesh", dict(asset_id="probe", asset_name=name,
                                                  generation_prompt_en=prompt))
                self.assertEqual(route.get("shape"), expected)
