"""Offline placement → gameplay event regression tests."""
import unittest

from game_realization.element_placement.run_placement_pipeline import resolve_placements
from gameplay_logic.build_gameplay_path import infer_event


class ObjectiveEvents(unittest.TestCase):
    def resolve(self, purpose, requirement=None, **fields):
        rule = dict(element_type="objective_object", required_count=1, **(requirement or {}))
        item = dict(element_type="objective_object", source_requirement_index=0,
                    selected_candidate_id="a", placement_mode="on_ground",
                    gameplay_purpose=purpose, **fields)
        candidate = dict(candidate_id="a", candidate_kind="ground_surface", world_xyz=[0, 0, 0])
        elements, _ = resolve_placements({"placements": [item]}, [rule], [candidate])
        return elements[0]

    def test_interaction_intent(self):
        for purpose in ("Nearby interaction completes discovery without spawning rewards.",
                        "Place for inspection within 0.75 m. The chest stays closed.",
                        "Inspect the object to finish the goal", "Activate the console",
                        "靠近后检查箱子", "与石碑交互", "打开机关"):
            with self.subTest(purpose=purpose):
                self.assertEqual(infer_event(self.resolve(purpose), "ground"), "interact")

    def test_passive_and_negated(self):
        for purpose in ("Walk past an open chest", "Interaction is optional", "Observe from a distance", "No interaction required",
                        "Do not inspect", "Pass without interacting", "只路过", "远处观察",
                        "无需交互", "不要打开宝箱", "保护目标"):
            with self.subTest(purpose=purpose):
                self.assertEqual(infer_event(self.resolve(purpose), "ground"), "move")

    def test_component_restrictions_survive_placement(self):
        item = self.resolve("Inspect", {"components": ["Interactable"]})
        self.assertEqual(item["components"], ["Interactable"])

    def test_explicit_events_survive_placement(self):
        self.assertEqual(infer_event(self.resolve("Inspect", event_type="move",
                                                director_event_type="interact"), "ground"), "move")
        self.assertEqual(infer_event(self.resolve("Walk", director_event_type="interact"),
                                     "ground"), "interact")
        self.assertEqual(infer_event(self.resolve("Walk", {"event_type": "interact"}),
                                     "ground"), "interact")

    def test_other_modes_and_pickups(self):
        item = self.resolve("Inspect the object")
        self.assertEqual(infer_event(item, "flight"), "flight")
        item["element_type"] = "pickup"
        self.assertEqual(infer_event(item, "ground"), "collect")
        self.assertEqual(infer_event(item, "flight"), "flight_collectible")
