"""Offline routing, real loopback HTTP, and mesh worker integration tests."""
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from PIL import Image
import trimesh

from backend_router import Router, DEFAULTS, LEVELS
from backend_adapters import Gateway
import run_codex_pipeline as runner


class RoutingTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.config = self.root / "backends.json"
        self.plan = self.root / "plan.json"
        self.assets = [dict(asset_id=name, asset_name=name, generation_prompt_en=name,
                            expected_glb_path=str(self.root / (name + ".glb")))
                       for name in ("crate", "lantern", "horse")]
        self.plan.write_text(json.dumps({"assets": self.assets}))
        self.env = patch.dict(os.environ, CODE2WORLDS_ROOT=str(self.root), CODE2GAMES_DEMO_NAME="trial",
                              CODE2GAMES_CACHE_DIR=str(self.root / "cache"), CODE2GAMES_BACKEND_CONFIG="")
        self.env.start()
        self.addCleanup(self.env.stop)

    def configure(self, **config):
        self.config.write_text(json.dumps(config))
        return Router(self.config)

    def args(self, command, *extra):
        with patch("sys.argv", ["runner", command, "--demo", "trial", "--asset-plan", str(self.plan),
                                "--backend-config", str(self.config), *extra]):
            return runner.parse_args()

    def test_default_and_example(self):
        default = Router()
        example = Router(Path(__file__).with_name("backends.example.json"))
        for asset, level, steps in zip(self.assets, LEVELS, [15, 30, 40]):
            for task in ("image", "mesh"):
                route = default.asset(task, asset)
                self.assertEqual(route["difficulty"], level)
                self.assertEqual(route["provider"], DEFAULTS[task])
            name = example.asset("mesh", asset)["provider"]
            self.assertEqual(example.providers[name].get("steps", 30), steps)
        self.assertEqual(default.stage("rules", "多阶段分支")["difficulty"], "complex")
        self.assertEqual(default.stage("rules", "collect a coin")["provider"], "codex")

    def test_overrides_and_invalid_routes(self):
        router = self.configure(providers={"fast": {"kind": "hunyuan3d", "steps": 12}},
                                assets={"horse": {"mesh": "fast", "difficulty": "standard"}})
        asset = dict(self.assets[-1], difficulty="simple")
        self.assertEqual(router.asset("mesh", asset)["provider"], "fast")
        self.assertEqual(router.asset("image", asset)["difficulty"], "standard")
        self.assertEqual(Router().asset("image", asset)["difficulty"], "simple")
        with self.assertRaisesRegex(ValueError, "placeholder"):
            self.configure(providers={"meshy": {"kind": "placeholder"}}, routes={"mesh": {"simple": "meshy"}})
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            self.configure(routes={"image": {"simple": "codex"}})
        with self.assertRaises(ValueError):
            self.configure(routes={"mesh": {"easy": "hunyuan3d"}})

    def test_gateway_bridge_and_reference_stage(self):
        requests = []
        image = io.BytesIO()
        Image.new("RGB", (512, 512), "white").save(image, "PNG")
        encoded = base64.b64encode(image.getvalue()).decode()

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append((self.path, self.headers.get("Authorization"), body))
                response = ({"data": [{"b64_json": encoded}]} if self.path.endswith("/generations")
                            else {"choices": [{"message": {"content": '{"ok": true}'}}]})
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(response).encode())

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        os.environ.update(TEST_URL=f"http://127.0.0.1:{server.server_port}/v1", TEST_KEY="local-key")
        common = dict(base_url_env="TEST_URL", api_key_env="TEST_KEY")
        self.configure(providers={"kimi": dict(common, kind="chat_completions", model="test-agent"),
                                  "flux": dict(common, kind="images_generations", model="test-image")},
                       stages={"rules": "kimi"}, routes={"image": dict.fromkeys(LEVELS, "flux")})
        with patch.object(runner, "get_staging_root", return_value=self.root):
            runner.smoke(self.args("smoke"))
        runner.generate_images(self.args("images"))
        runner.generate_images(self.args("images", "--reuse-images"))
        self.assertEqual(len(requests), 4)
        self.assertEqual(requests[0][2]["model"], "test-agent")
        self.assertEqual(requests[1][2]["model"], "test-image")
        self.assertTrue(all(r[1] == "Bearer local-key" for r in requests))
        with self.assertRaisesRegex(ValueError, "style-reference"):
            Gateway(self.root, "flux", {}, 1).generate_image("x", self.root / "out.png", ["ref"])

    def test_mixed_meshes_and_cache(self):
        source = self.root / "source.glb"
        trimesh.creation.icosphere(subdivisions=1).export(source)
        command = [sys.executable, "-c", "import sys,json,shutil; r=json.load(sys.stdin); "
                   "assert r['asset']['asset_id']=='crate'; shutil.copyfile(sys.argv[1],r['output'])", str(source)]
        self.configure(providers={"worker": {"kind": "mesh_command", "command": command},
                                  "detail": {"kind": "hunyuan3d", "steps": 45}},
                       routes={"mesh": {"simple": "worker", "complex": "detail"}})
        module = runner.asset_module()
        for image in runner.reference_paths(module, self.assets):
            image.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (512, 512), "white").save(image)
        with patch.object(runner, "asset_module", return_value=module), \
                patch.object(module, "LocalHunyuanBackend") as local, \
                patch.object(module, "run_hunyuan_generation_backend", return_value=("a","b",None,{},1)) as gen, \
                patch.object(module, "run_hunyuan_export_backend", return_value=str(source)), \
                patch.object(module.time, "sleep"):
            args = self.args("meshes", "--weights", str(self.root / "unused"), "--hunyuan-repo", str(self.root))
            runner.generate_meshes(args)
            entries = json.loads(module.MANIFEST_PATH.read_text())["assets"]
            self.assertEqual([e["route"]["provider"] for e in entries], ["worker", "hunyuan3d", "detail"])
            self.assertTrue(all(e["glb_base_check"]["checked"] for e in entries))
            self.assertEqual([call.args[-1].steps for call in gen.call_args_list], [30, 45])
            args.skip_existing = True
            runner.generate_meshes(args)
            local.assert_called_once()
            self.assertTrue(all(e["status"] == "skipped" for e in json.loads(module.MANIFEST_PATH.read_text())["assets"]))

    def test_bad_mesh_fails_without_fallback_or_replacing_output(self):
        command = [sys.executable, "-c", "import json,sys; open(json.load(sys.stdin)['output'],'wb').write(b'x'*2048)"]
        self.configure(providers={"worker": {"kind": "mesh_command", "command": command}},
                       routes={"mesh": dict.fromkeys(LEVELS, "worker")})
        module = runner.asset_module()
        self.plan.write_text(json.dumps({"assets": self.assets[:1]}))
        image = runner.reference_paths(module, self.assets)[0]
        image.parent.mkdir(parents=True)
        Image.new("RGB", (512, 512), "white").save(image)
        destination = Path(self.assets[0]["expected_glb_path"])
        destination.write_bytes(b"keep")
        with patch.object(runner, "asset_module", return_value=module), \
                patch.object(module, "LocalHunyuanBackend") as local, \
                patch.object(module, "generate_reference_image") as fallback:
            with self.assertRaisesRegex(RuntimeError, "asset generation failed"):
                runner.generate_meshes(self.args("meshes"))
            local.assert_not_called()
            fallback.assert_not_called()
        self.assertEqual(destination.read_bytes(), b"keep")
        entry = json.loads(module.MANIFEST_PATH.read_text())["assets"][0]
        self.assertIn("Invalid GLB header", entry["error"])
        self.assertEqual(entry["status"], "failed")

    def test_bad_configuration(self):
        for config in [{"providers": []}, {"assets": {"x": {"difficulty": "oops"}}},
                       {"providers": {"cmd": {"kind": "mesh_command", "command": "shell string"}}},
                       {"providers": {"api": {"kind": "chat_completions", "model": "m"}}}]:
            with self.subTest(config=config), self.assertRaises(ValueError):
                self.configure(**config)

    def test_external_only_worker_and_config_forwarding(self):
        self.configure(providers={"worker": {"kind": "mesh_command", "command": ["unused"]}},
                       routes={"mesh": dict.fromkeys(LEVELS, "worker")})
        args = self.args("run", "--dry-run")
        stages = runner.stage_commands(args)
        self.assertEqual(stages[7][1][0], args.python)
        for index in (6, 7):
            self.assertIn(str(self.config), stages[index][1])


if __name__ == "__main__":
    unittest.main()
