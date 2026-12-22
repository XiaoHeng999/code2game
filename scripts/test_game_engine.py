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

    def test_simple_instructions(self):
        from engines.planning import plan_mission
        self.game["instances"].pop(1)
        for text in ("30秒内先检查目标，然后拾取它，返回起点", "Within 30 seconds inspect the item, pick up it and return to start"):
            spec, route = plan_mission(self.game, text, self.fail)
            self.assertEqual(route, "local")
            self.assertEqual(spec["time_limit_seconds"], 30)
            self.assertEqual([s["action"] for s in spec["steps"]], ["interact", "pickup", "reach"])
            self.assertEqual(spec["steps"][-1]["requires"], "cargo")

    def test_agent_receives_capabilities_and_cannot_invent_targets(self):
        import json
        from engines.planning import plan_mission
        def agent(payload):
            data = json.loads(payload["messages"][1]["content"])
            self.assertEqual(data["entities"][0]["actions"], ["reach"])
            return {"choices": [{"message": {"content": json.dumps(self.spec)}}]}
        spec, route = plan_mission(self.game, "取钥匙再激活机关", agent)
        self.assertEqual((spec, route), (self.spec, "rules_agent"))
        self.spec["steps"][0]["target"] = "made_up"
        with self.assertRaisesRegex(ValueError, "Unavailable target"):
            plan_mission(self.game, "取钥匙再激活机关", agent)
