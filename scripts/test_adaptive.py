"""Offline checks for capability-based routing and local asset generation."""
import unittest

from backend_router import Router


class AdaptiveTests(unittest.TestCase):
    def test_dimensions(self):
        router = Router()
        asset = {"asset_id": "a", "asset_name": "wooden_box", "generation_prompt_en": "intricate embroidery. No character."}
        self.assertEqual(router.asset("mesh", asset)["difficulty"], "simple")
        self.assertEqual(router.asset("image", asset)["difficulty"], "complex")
        asset["generation_prompt_en"] = "Exact dimensions, tolerance 1 mm"
        self.assertEqual(router.asset("mesh", asset)["difficulty"], "complex")
        self.assertEqual(router.asset("image", asset)["difficulty"], "simple")
        asset["asset_role"] = "animated_character_source"
        self.assertEqual(router.asset("mesh", asset)["dimensions"]["motion"], "complex")
