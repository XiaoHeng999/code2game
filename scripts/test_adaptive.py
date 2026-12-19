"""Offline checks for capability-based routing and local asset generation."""
import unittest
import json
from pathlib import Path
import tempfile
from unittest.mock import patch
import os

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

    def router(self, **config):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "config.json"
        path.write_text(json.dumps(config))
        return Router(path)

    def test_rank_and_filter(self):
        router = self.router(
            providers={"fast": {"kind": "images_generations", "base_url_env": "FAST_URL", "model": "f"}},
            routes={"image": {"simple": ["codex_native_image", "fast"]}},
            policy={"weights": {"latency": 1}, "ratings": {"fast": {"latency": 0.1}}})
        asset = {"asset_id": "a", "asset_name": "cube"}
        with patch.dict(os.environ, FAST_URL="local"):
            self.assertEqual(router.asset("image", asset)["provider"], "fast")
            self.assertEqual(router.asset("image", asset, True)["provider"], "codex_native_image")
        with patch.dict(os.environ, FAST_URL=""):
            self.assertIn("rejected", router.asset("image", asset)["candidates"][1])
        with self.assertRaises(ValueError):
            self.router(policy={"weights": {"cost": -1}})
