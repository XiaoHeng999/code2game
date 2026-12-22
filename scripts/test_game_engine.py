import unittest
from engines.mission import compile_mission


class MissionTests(unittest.TestCase):
    def setUp(self):
        self.game = {"instances": [
            dict(id="start", type="player_spawn", position_m=[0,0,0]),
            dict(id="key", type="item_pickup", position_m=[1,0,0], instance_objects=["Key"]),
            dict(id="gate", type="objective_object", position_m=[2,0,0], instance_objects=["Gate"])],
            "rules": {}}
        self.spec = dict(time_limit_seconds=25, steps=[
            dict(target="key", action="pickup", gives="token"),
            dict(target="gate", action="interact", requires="token", points=30)])

    def test_inventory_chain(self):
        self.game["rules"]["mission"] = self.spec
        plan = compile_mission(self.game)
        self.assertEqual(plan["steps"][1]["position_m"], [2,0,0])
        self.assertEqual(plan["steps"][1]["points"], 30)

    def test_invalid_contracts(self):
        for change in [dict(requires="missing"), dict(target="key"), dict(action="destroy"),
                       dict(range_m=float("nan")), dict(points=-1), dict(target="unknown")]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                compile_mission(self.game, dict(self.spec, steps=[
                    self.spec["steps"][0], dict(self.spec["steps"][1], **change)]))
        with self.assertRaises(ValueError):
            compile_mission(self.game)

    def test_legacy_discovery(self):
        self.game["instances"].pop(1)
        self.game["rules"].update(allowed_actions=["interact"], time_limit_seconds=10,
            core_loop="Within 1.25 meters", win_condition="Interact with the target",
            scoring_rules=["Award 80 points once"])
        step = compile_mission(self.game)["steps"][0]
        self.assertEqual((step["target"], step["range_m"], step["points"]), ("gate", 1.25, 80))

    def test_registered_components(self):
        self.game["instances"][1]["components"] = ["Pickup"]
        compiled = compile_mission(self.game, self.spec)
        self.assertTrue(compiled["components"]["key"]["Pickup"]["consume"])
        self.assertEqual(compiled["steps"][1]["component"], "Interactable")
        for invalid in (["Destination"], ["Unknown"], ["Pickup", "Pickup"], "Pickup"):
            self.game["instances"][1]["components"] = invalid
            with self.assertRaises(ValueError):
                compile_mission(self.game, self.spec)
