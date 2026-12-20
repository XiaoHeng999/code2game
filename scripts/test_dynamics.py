import unittest
from dynamics.terrain import Valley


class DynamicTests(unittest.TestCase):
    def test_surface_matches_triangles(self):
        valley = Valley(cells=64)
        self.assertEqual(valley.points, Valley(cells=64).points)
        self.assertNotEqual(valley.points, Valley(cells=64, seed=19).points)
        for face in valley.faces[::31]:
            x,y,z = [sum(axis)/3 for axis in zip(*(valley.points[i] for i in face))]
            self.assertAlmostEqual(z, valley.sample(x,y))
        self.assertAlmostEqual(valley.sample(48,48),valley.points[-1][2])
        with self.assertRaises(ValueError):
            valley.sample(49,0)

    def test_profiles(self):
        from run_dynamic import validate
        game = {"version":"code2games/1","coordinates":{"unit":"meter","up":"Z","handedness":"right","mesh_up":"Y"},
                "assets":[{"id":"horse"}],"instances":[],"characters":[],"timeline":{}}
        actor = {"id":"a","quadruped":{"asset":"horse","height":2}}
        validate(game,{"actors":[actor]})
        for profile in [{"actors":[actor,actor]}, {"actors":[dict(actor,effects=["cape"])]},
                        {"actors":[dict(actor,gait="run")]}, {"fps":0}, {"actors":[{"id":"a"}]}]:
            with self.assertRaises(ValueError):
                validate(game,profile)

    def test_blender_riding(self):
        """Optional round trip with the project's generated GLBs and Blender."""
        import json
        import os
        from pathlib import Path
        import shutil
        import subprocess
        import sys
        import tempfile
        root = Path(__file__).resolve().parents[1]
        blender = shutil.which(os.environ.get("BLENDER_BIN", "blender"))
        assets = root/"assets/generated_glb/song_riding_20261124"
        profile = json.loads((root/"scripts/dynamics/riding.json").read_text())
        profile.update(frames=12,terrain={"cells":48})
        paths = [assets/(name+".glb") for name in ("song_horse","song_rider")]
        if not blender or not all(p.is_file() for p in paths):
            self.skipTest("Needs Blender and the two local Song riding GLBs")
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            ir = folder/"game_ir.json"
            config = folder/"profile.json"
            out = folder/"scene"
            config.write_text(json.dumps(profile))
            game = {"version":"code2games/1","coordinates":{"unit":"meter","up":"Z","handedness":"right","mesh_up":"Y"},
                    "assets":[{"id":p.stem,"mesh":str(p)} for p in paths],"instances":[],"characters":[],"timeline":{}}
            ir.write_text(json.dumps(game))
            subprocess.run([sys.executable,str(root/"scripts/run_dynamic.py"),"--blender",blender,
                            "--ir",str(ir),"--profile",str(config),"--ue5","--output",str(out)],check=True)
            report = json.loads((out/"report.json").read_text())
            actor, = report["actors"]
            self.assertLess(actor["max_ik_target_error_m"],1e-4)
            self.assertEqual(len(actor["effects"]),3)
            readback = json.loads((out/"UE5/blender_readback.json").read_text())
            self.assertEqual(readback[-1]["images"],2)
            self.assertEqual(readback[-1]["frames"],12)
            self.assertEqual(readback[-1]["bones"],31)
            self.assertTrue((out/"world.blend").is_file())
