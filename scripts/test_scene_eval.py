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
