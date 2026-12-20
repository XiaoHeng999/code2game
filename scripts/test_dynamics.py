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
