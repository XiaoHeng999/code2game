import json
from pathlib import Path
import tempfile
import unittest

from backend_router import Router


class ExtensionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.config = self.root / "config.json"

    def test_learn_from_attempts(self):
        self.config.write_text(json.dumps({
            "policy": {"history": "history.db", "weights": {"quality": 1, "latency": .5}},
            "routes": {"mesh": {"simple": ["procedural", "hunyuan3d"]}}
        }))
        asset = dict(asset_id="test", asset_name="chest")
        router = Router(self.config)
        route = router.asset("mesh", asset)
        self.assertEqual(route["provider"], "procedural")
        router.history.record(route, False, 200)
        self.assertEqual(router.asset("mesh", asset), route)
        next_route = Router(self.config).asset("mesh", asset)
        self.assertEqual(next_route["provider"], "hunyuan3d")
        self.assertEqual(next_route["candidates"][0]["observed"]["samples"], 1)
