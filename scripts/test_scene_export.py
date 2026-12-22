import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from export_scene import export_scene, layout, mesh_nodes


class SceneTests(unittest.TestCase):
    def test_coordinates_and_unbound_anchors(self):
        anchor = dict(placement_id="origin", element_type="anchor", world_xyz=[1, 2, 3])
        item = dict(anchor, placement_id="prop", instance_objects=["mesh"])
        records, bindings = layout(dict(ok=True, placements=[anchor, item]))
        self.assertEqual(records["origin"]["position_m"], [1, 3, -2])
        self.assertEqual(bindings, {"mesh": "prop"})
        for bad in ([anchor, anchor], [item, dict(item, placement_id="other")],
                    [dict(item, world_xyz=[1, 2, float("nan")])]):
            with self.assertRaises(ValueError):
                layout(dict(ok=True, placements=bad))

    def test_invalid_input_never_replaces_output(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)
            with self.assertRaises(FileExistsError):
                export_scene(folder, "unused", scene="missing")
            with self.assertRaises(FileNotFoundError):
                export_scene(folder/"result", "unused", scene="missing")
            self.assertFalse(list(folder.iterdir()))
            (folder/"invalid").write_bytes(b"bad")
            with self.assertRaises(ValueError):
                mesh_nodes(folder/"invalid")

    @unittest.skipUnless(shutil.which(os.environ.get("BLENDER_BIN", "blender")), "Needs Blender")
    def test_standalone_scene_without_game_data(self):
        blender = os.environ.get("BLENDER_BIN", "blender")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root/"cube.blend"
            subprocess.run([blender, "-b", "--factory-startup", "--python-exit-code", "1",
                            "--python-expr", f"import bpy; bpy.ops.wm.save_as_mainfile(filepath={str(source)!r})"],
                           check=True, stdout=subprocess.DEVNULL)
            output = export_scene(root/"portable", blender, scene=source)
            self.assertEqual({p.name for p in output.iterdir()}, {"scene.json", "world.glb"})
            manifest = json.loads((output/"scene.json").read_text())
            self.assertEqual(manifest["instances"], [])
            self.assertEqual(manifest["mesh_node_count"], 1)
            self.assertEqual(mesh_nodes(output/"world.glb")[0][1], "Cube")

    def test_pipeline_scene_boundary(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from unittest.mock import patch
        import run_codex_pipeline as pipeline
        with patch("sys.argv", ["runner", "run", "--dry-run", "--scene-output", "package"]):
            args = pipeline.parse_args()
        self.assertEqual(args.to_stage, 9)
        buffer = StringIO()
        with redirect_stdout(buffer):
            pipeline.run_pipeline(args)
        actions = [item["name"] for item in json.loads(buffer.getvalue())]
        self.assertEqual(actions[-2:], ["stage_assets", "export_scene"])
        self.assertNotIn("stage_npc", actions)
        with patch("sys.argv", ["runner", "run"]):
            self.assertEqual(pipeline.parse_args().to_stage, 12)
