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

    def test_prop_geometry(self):
        import trimesh
        from procedural_mesh import SHAPES, generate_prop
        with tempfile.TemporaryDirectory() as folder:
            for shape in SHAPES:
                path = generate_prop(Path(folder), shape, {"expected_size_meters": [2, 1, 3]})
                self.assertGreater(path.stat().st_size, 1024, shape)
                mesh = trimesh.load(str(path), force="mesh")
                self.assertAlmostEqual(mesh.bounds[0, 1], 0, places=5)
                self.assertEqual(mesh.extents.round(4).tolist(), [2, 3, 1])
                self.assertEqual(mesh.visual.kind, "vertex")

    def test_local_batch_needs_no_image_or_gpu(self):
        import subprocess
        import sys
        from procedural_mesh import SHAPES
        scripts = Path(__file__).parent
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            assets = [dict(asset_id=s, asset_name=s, generation_prompt_en=s,
                           expected_glb_path=str(root / (s + ".glb")),
                           flat_base_policy="allow" if s in ("box", "cylinder") else "reject")
                      for s in SHAPES]
            plan = root / "plan.json"
            plan.write_text(json.dumps({"assets": assets}))
            for command in ("images", "meshes"):
                child = subprocess.run([sys.executable, str(scripts / "run_codex_pipeline.py"), command,
                                        "--backend-config", str(scripts / "backends.adaptive.json"),
                                        "--codex", "unused", "--asset-plan", str(plan)],
                                       env=dict(os.environ, CODE2WORLDS_ROOT=folder), text=True, capture_output=True)
                self.assertEqual(child.returncode, 0, child.stdout + child.stderr)
            out = root / "output/game_staging/codex_demo/asset_generation"
            images = json.loads((out / "codex_image_manifest.json").read_text())
            self.assertTrue(all(e["status"] == "not_required" for e in images["assets"]))
            result = json.loads((out / "asset_generation_manifest.json").read_text())
            self.assertEqual(len(result["assets"]), len(assets))
            self.assertTrue(all(e["status"] == "success" for e in result["assets"]))

    def test_library_match_and_fallback(self):
        from procedural_mesh import generate_prop
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            glb = generate_prop(root, "chest", {})
            catalog = root / "catalog.json"
            item = {"name": "箱子", "aliases": ["Wooden Chest"], "style": "Song", "role": "goal"}
            catalog.write_text(json.dumps([dict(item, path="bad.glb"), dict(item, path=str(glb.relative_to(root)))]))
            router = self.router(providers={"stock": {"kind": "library", "catalog": str(catalog)}},
                                 routes={"mesh": {"simple": ["stock", "procedural", "hunyuan3d"]}})
            asset = dict(asset_id="a", asset_name="wooden_chest", style="Song", asset_role="goal")
            plan = router.plan(asset)
            self.assertIsNone(plan["image"])
            self.assertEqual(plan["mesh"]["source"], str(glb))
            self.assertEqual(len(plan["mesh"]["excluded_files"]), 1)
            self.assertEqual(router.plan(dict(asset, style="modern"))["mesh"]["provider"], "procedural")
            self.assertEqual(router.plan(asset, references=True)["mesh"]["provider"], "hunyuan3d")

    def test_quality_limits(self):
        from mesh_quality import inspect_glb_flat_base
        from procedural_mesh import generate_prop
        with tempfile.TemporaryDirectory() as folder:
            path = generate_prop(Path(folder), "sphere", {})
            result = inspect_glb_flat_base(path, {}, True, {"max_faces": 20})
            self.assertEqual(result["quality"]["issues"], ["above max_faces"])
            self.assertTrue(result["quality"]["watertight"])
            self.assertEqual(result["quality"]["degenerate_fraction"], 0)
        for limits in [{"min_faces": 50, "max_faces": 5}, {"max_attempts": 0}, {"max_degenerate_fraction": 2}]:
            with self.assertRaises(ValueError):
                self.router(quality=limits)

    def test_retry_only_after_quality_rejection(self):
        import subprocess
        import sys
        from procedural_mesh import generate_prop
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            glb = generate_prop(root, "sphere", {})
            (root / "catalog.json").write_text(json.dumps([{"name": "chest", "path": str(glb)}]))
            config = {"providers": {"stock": {"kind": "library", "catalog": "catalog.json"}},
                      "routes": {"mesh": {"simple": ["procedural", "hunyuan3d", "stock"]}},
                      "quality": {"min_faces": 500, "max_attempts": 2}}
            config_path = root / "config.json"
            config_path.write_text(json.dumps(config))
            dest = root / "result.glb"
            plan = root / "plan.json"
            asset = dict(asset_id="x", asset_name="chest", generation_prompt_en="chest", expected_glb_path=str(dest))
            plan.write_text(json.dumps({"assets": [asset]}))
            command = [sys.executable, str(Path(__file__).with_name("run_codex_pipeline.py")), "meshes",
                       "--asset-plan", str(plan), "--backend-config", str(config_path)]
            child = subprocess.run(command, env=dict(os.environ, CODE2WORLDS_ROOT=folder),
                                   text=True, capture_output=True)
            self.assertEqual(child.returncode, 0, child.stdout + child.stderr)
            manifest = root / "output/game_staging/codex_demo/asset_generation/asset_generation_manifest.json"
            entry = json.loads(manifest.read_text())["assets"][0]
            self.assertEqual([a["provider"] for a in entry["attempts"]], ["procedural", "stock"])
            self.assertEqual(entry["attempts"][0]["quality"]["issues"], ["below min_faces"])
            self.assertTrue(entry["quality"]["passed"])
            self.assertEqual(dest.read_bytes(), glb.read_bytes())
            config["quality"]["max_attempts"] = 1
            config_path.write_text(json.dumps(config))
            child = subprocess.run(command, env=dict(os.environ, CODE2WORLDS_ROOT=folder), capture_output=True)
            self.assertNotEqual(child.returncode, 0)
            self.assertEqual(dest.read_bytes(), glb.read_bytes())
            self.assertEqual(len(json.loads(manifest.read_text())["assets"][0]["attempts"]), 1)

    def test_external_plan_and_report(self):
        from build_pipeline_report import stage_files, mesh_summary
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            plan = root / "custom.json"
            path = root / "result.glb"
            path.touch()
            plan.write_text(json.dumps({"assets": [{"expected_glb_path": str(path)}]}))
            command = ["meshes", "--asset-plan", str(plan)]
            self.assertIn(plan, stage_files(root, 8, "inputs", command))
            self.assertIn(path, stage_files(root, 8, "outputs", command))
            entry = {"asset_id": "<test>", "route": {"difficulty": "simple"},
                     "attempts": [{"provider": "first"}, {"provider": "other"}]}
            manifest = root / "asset_generation/asset_generation_manifest.json"
            manifest.parent.mkdir()
            manifest.write_text(json.dumps({"assets": [entry]}))
            self.assertIn("first → other", mesh_summary(root))
            self.assertIn("&lt;test&gt;", mesh_summary(root))
