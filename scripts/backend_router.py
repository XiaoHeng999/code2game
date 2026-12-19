"""Offline, deterministic routing. Only trusted configuration can name providers."""
import json
from pathlib import Path
import re

from backend_registry import BackendRegistry, DEFAULTS, check_keys

from difficulty import LEVELS, estimate, asset_level

STAGES = ("scene_understanding", "rules", "placements", "asset_plan")


def classify_stage(stage, prompt):
    if len(prompt) >= 400 or re.search(r"multi[- ]?stage|branching|complex|多阶段|分支|复杂|联动", prompt, re.I):
        return "complex", "long or multi-stage intent"
    if stage in ("placements", "scene_understanding"):
        return "standard", "spatial or visual analysis"
    if 0 < len(prompt) <= 80:
        return "simple", "short planning intent"
    return "standard", "general planning"


class Router:
    def __init__(self, path=None):
        config = json.loads(Path(path).read_text(encoding="utf-8")) if path else {}
        check_keys(config, ("providers", "routes", "stages", "assets"), "backend config")
        for section, value in config.items():
            if not isinstance(value, dict):
                raise ValueError(f"{section} must be an object")
        self.registry = BackendRegistry(config.get("providers", {}))
        self.providers = self.registry.providers

        routes = config.get("routes", {})
        check_keys(routes, DEFAULTS, "routes")
        self.routes = {}
        for task, default in DEFAULTS.items():
            choices = routes.get(task, {})
            check_keys(choices, LEVELS, task)
            self.routes[task] = {level: choices.get(level, default) for level in LEVELS}
            for name in self.routes[task].values():
                self.registry.validate(task, name)
        self.stages = config.get("stages", {})
        check_keys(self.stages, STAGES, "stages")
        for name in self.stages.values():
            self.registry.validate("agent", name)
        self.assets = config.get("assets", {})
        for asset_id, override in self.assets.items():
            check_keys(override, ("image", "mesh", "difficulty"), asset_id)
            for task, name in override.items():
                if task == "difficulty":
                    if name not in LEVELS:
                        raise ValueError(f"Invalid difficulty for {asset_id}: {name}")
                else:
                    self.registry.validate(task, name)

    def active_names(self):
        names = {n for route in self.routes.values() for n in route.values()}
        names.update(self.stages.values())
        names.update(n for spec in self.assets.values() for k, n in spec.items() if k != "difficulty")
        return names

    def uses(self, kind):
        return any(self.providers[n]["kind"] == kind for n in self.active_names())

    def decision(self, task, level, reason, override):
        if level not in LEVELS:
            raise ValueError(f"Invalid difficulty: {level}. Choose from {LEVELS}")
        name = override or self.routes[task][level]
        return {"difficulty": level, "reason": reason, "provider": name,
                "kind": self.providers[name]["kind"], "override": override is not None}

    def stage(self, stage, prompt):
        return self.decision("agent", *classify_stage(stage, prompt), self.stages.get(stage))

    def asset(self, task, asset):
        override = self.assets.get(asset["asset_id"], {})
        dimensions = estimate(asset)
        level, reason = asset_level(task, asset, dimensions)
        if "difficulty" in override:
            level, reason = override["difficulty"], "configured difficulty"
        return dict(self.decision(task, level, reason, override.get(task)), dimensions=dimensions)
