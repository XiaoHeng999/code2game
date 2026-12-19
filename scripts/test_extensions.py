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

    def test_semantic_library(self):
        import sys
        from procedural_mesh import generate_prop
        source = generate_prop(self.root, "chest", {})
        catalog = [{"name": "chest", "path": str(source)}, {"name": "horse", "path": "missing.glb"}]
        (self.root / "lib.json").write_text(json.dumps(catalog))
        worker = "import json,sys; print(json.dumps([[0,1] if 'horse' in t else [1,0] for t in json.load(sys.stdin)]))"
        provider = dict(kind="library", catalog="lib.json", embedding_command=[sys.executable, "-c", worker],
                        min_similarity=.9)
        self.config.write_text(json.dumps(dict(providers={"lib": provider}, assets={"a": {"mesh": "lib"}})))
        router = Router(self.config)
        route = router.asset("mesh", dict(asset_id="a", asset_name="木制宝箱"))
        self.assertEqual(route["matched_name"], "chest")
        self.assertEqual(route["similarity"], 1)
        self.assertIsNone(router.asset("mesh", dict(asset_id="a", asset_name="chest"))["similarity"])

    def test_material_contract(self):
        from asset_finish import material_spec
        import sys
        self.assertEqual(material_spec({"metallic": .7}, self.root, self.root, {}), {"metallic": .7})
        with self.assertRaises(ValueError):
            material_spec({"color": [2, 0, 1]}, self.root, self.root, {})
        worker = ("import json,sys; from PIL import Image; "
                  "Image.new('RGB',(64,64)).save(json.load(sys.stdin)['output'])")
        material = material_spec({"texture_command": [sys.executable, "-c", worker]}, self.root, self.root, {})
        self.assertTrue(Path(material["base_color_map"]).is_file())

    def test_mesh_options(self):
        from asset_finish import mesh_options
        for bad in ({"ratio": 2}, {"lod_ratios": [.2, .9]}, {"quad_faces": 0}, {"collision": "bad"}):
            with self.assertRaises(ValueError):
                mesh_options(bad)
        self.assertEqual(mesh_options({"collision": "box"}), {"collision": "box"})

    def test_finished_plan_drives_staging(self):
        from unittest.mock import patch
        import run_codex_pipeline as runner
        self.config.write_text(json.dumps({"finishing": {"mesh": {"*": {"collision": "box"}}}}))
        with patch("sys.argv", ["runner", "run", "--backend-config", str(self.config)]):
            stages = runner.stage_commands(runner.parse_args())
        plan = stages[7][2][-1]
        self.assertEqual(plan.parent.name, "finished")
        self.assertIn(str(plan), stages[8][1])
        self.assertIn(str(plan), stages[10][1])

    def test_game_ir(self):
        from game_ir import build_ir, validate_ir
        stage = self.root / "demo"
        (stage / "asset_placement").mkdir(parents=True)
        (stage / "gameplay_path").mkdir()
        (self.root / "test.glb").write_bytes(b"fixture")
        plan = {"assets": [dict(asset_id="a", asset_name="rock", expected_glb_path="test.glb",
                                expected_size_meters=[1, 2, 3], placement_ids=["p"])]}
        instance = dict(placement_id="p", element_type="landmark", asset_id="a", world_xyz=[1, 2, 3])
        (stage / "asset_placement/asset_placement_report.json").write_text(json.dumps(
            dict(ok=True, placements=[instance])))
        (stage / "gameplay_path/gameplay_path.json").write_text(json.dumps(
            dict(fps=24, beats=[{"placement_id": "p", "asset_id": "a"}])))
        result = build_ir(stage, self.root, plan)
        self.assertEqual(result["assets"][0]["mesh"], "../test.glb")
        self.assertEqual(result["instances"][0]["position_m"], [1, 2, 3])
        self.assertFalse(build_ir(stage, self.root, plan, assets_only=True)["timeline"])
        result["timeline"]["beats"][0]["asset_id"] = "invalid"
        with self.assertRaisesRegex(ValueError, "Dangling asset"):
            validate_ir(result)
        plan["assets"][0]["expected_glb_path"] = "missing.glb"
        with self.assertRaises(FileNotFoundError):
            build_ir(stage, self.root, plan)

    def test_ai_texture_backend(self):
        from asset_finish import material_spec
        from unittest.mock import patch
        from types import SimpleNamespace
        args = SimpleNamespace(router=Router(), image_timeout=20, codex="codex", codex_model=None)
        with patch("asset_finish.make_backend") as factory:
            def generate(prompt, target):
                self.assertIn("tileable", prompt)
                target.write_bytes(b"test")
                return {"provider": "fixture"}
            factory.return_value.generate_image.side_effect = generate
            spec = material_spec({"texture_provider": "codex_native_image", "texture_prompt": "oak"},
                                 self.root, self.root, {"generation_prompt_en": "wood"}, args)
            self.assertTrue(Path(spec["base_color_map"]).exists())
            self.assertTrue((self.root / "texture_record.json").exists())

    def test_preview_reveals_texture_calls(self):
        self.config.write_text(json.dumps({"finishing": {
            "assignments": {"*": "wood"},
            "materials": {"wood": {"texture_provider": "codex_native_image"}}
        }, "routes": {"mesh": {"simple": "procedural"}}}))
        plan = Router(self.config).plan({"asset_id": "a", "asset_name": "chest"})
        self.assertIsNone(plan["image"])
        self.assertEqual(plan["finishing"]["texture_provider"], "codex_native_image")
