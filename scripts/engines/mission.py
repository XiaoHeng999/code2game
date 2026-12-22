"""Compile placed Game IR entities to a portable, ordered single-player mission."""
import math
import re

from .components import COMPONENTS, registry


def positive(value, name):
    if type(value) not in (float, int) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be a positive finite number")
    return value


def discovery(game):
    """Compatibility for legacy single-target discovery plans, never replay beats."""
    rules = game["rules"]
    targets = [i for i in game["instances"] if i["type"] != "player_spawn"]
    if (len(targets) != 1 or targets[0]["type"] not in ("objective_object", "interaction_point")
            or "interact" not in rules.get("allowed_actions", [])
            or not re.search(r"\binteract\b|交互", rules.get("win_condition", ""), re.I)):
        raise ValueError("Provide an explicit --mission for this ruleset")
    distance = re.search(r"within ([0-9.]+) meters?", rules.get("core_loop", ""), re.I)
    scores = re.findall(r"award (\d+) points", " ".join(rules.get("scoring_rules", [])), re.I)
    if len(scores) > 1:
        raise ValueError("Ambiguous scoring, supply --mission")
    return {"time_limit_seconds": rules.get("time_limit_seconds"),
            "steps": [{"target": targets[0]["id"], "action": "interact",
                       "label": rules.get("objective") or "Inspect target",
                       "range_m": float(distance[1]) if distance else .75,
                       "points": int(scores[0]) if scores else 0}]}


def compile_mission(game, spec=None):
    objects = registry(game["instances"])
    entities = {item["id"]: item for item in game["instances"]}
    spawns = [i for i in entities.values() if i["type"] == "player_spawn"]
    if len(spawns) != 1:
        raise ValueError("Expected one player_spawn")
    if spec is None:
        spec = game["rules"].get("mission")
        if spec is None:
            spec = discovery(game)
    if not isinstance(spec, dict) or set(spec) - {"time_limit_seconds", "steps"}:
        raise ValueError("Unknown mission fields")
    limit = positive(spec.get("time_limit_seconds"), "time_limit_seconds")
    if not isinstance(spec.get("steps"), list) or not spec["steps"]:
        raise ValueError("Mission needs steps")
    steps, inventory, removed = [], set(), set()
    active = {}
    for step in spec["steps"]:
        if not isinstance(step, dict) or set(step) - {
                "action", "target", "label", "range_m", "points", "requires", "gives"}:
            raise ValueError("Invalid mission step")
        action, target = step.get("action"), step.get("target")
        if not isinstance(target, str) or target not in entities or target in removed:
            raise ValueError(f"Unavailable target: {target}")
        if not isinstance(action, str) or action not in objects[target]:
            raise ValueError(f"Unsupported action {action} for {target}")
        entity = entities[target]
        name = objects[target][action]
        component = COMPONENTS[name]
        active.setdefault(target, {})[name] = dict(trigger=component.trigger,
            geometry=component.geometry, consume=component.consume)
        for key in ("requires", "gives", "label"):
            if key in step and (not isinstance(step[key], str) or not step[key].strip()):
                raise ValueError(f"Invalid {key}")
        if "requires" in step and step["requires"] not in inventory:
            raise ValueError("Required item unavailable before step")
        if "gives" in step:
            inventory.add(step["gives"])
        if component.consume:
            removed.add(target)
        points = step.get("points", 0)
        if type(points) is not int or points < 0:
            raise ValueError("Invalid points")
        steps.append({**step, "component": name, "range_m": positive(step.get("range_m", .75), "range_m"),
                      "points": points, "label": step.get("label", f"{action} {target}"),
                      "position_m": entity["position_m"]})
    return {"version": 2, "components": active, "spawn_m": spawns[0]["position_m"], "steps": steps,
            "time_limit_seconds": limit}
