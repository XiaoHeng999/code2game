"""Offline, deterministic routing. Only trusted configuration can name providers."""
import json
from pathlib import Path
import re

from backend_registry import BackendRegistry, DEFAULTS, check_keys

LEVELS = ("simple", "standard", "complex")
STAGES = ("scene_understanding", "rules", "placements", "asset_plan")


def classify_asset(asset):
    if "difficulty" in asset:
        return asset["difficulty"], "asset.difficulty"
    name = str(asset.get("asset_name", "")).lower()
    role = str(asset.get("asset_role", "")).lower()
    prompt = str(asset.get("generation_prompt_en", "")).lower()
    if "character" in role or re.search(
        r"\b(horse|rider|person|character|humanoid|animal|dragon|creature|monster|warrior|robot|vehicle)\b|人物|角色|战马|怪物|载具",
        name,
    ):
        return "complex", "character, creature or vehicle"
    # Avoid counting common negative clauses such as "no people, no characters".
    design = re.sub(r"\b(?:no|without|avoid)\b[^.;\n]*", "", prompt)
    if re.search(r"\b(anatom\w*|articulated|intricate|mechanism|rigged|horse|humanoid|creature|dragon|character|vehicle)\b|精密|关节|骨骼|复杂", design):
        return "complex", "anatomy, articulation or intricate detail"
    if re.search(r"\b(box|chest|crate|barrel|cube|sphere|ball|coin|rock|cylinder|cone|plank)\b|箱子|木箱|宝箱|球体|石头|圆柱", name + " " + design):
        return "simple", "basic geometry or common prop"
    return "standard", "unknown geometry"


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
        level, reason = classify_asset(asset)
        if "difficulty" in override:
            level, reason = override["difficulty"], "configured difficulty"
        return self.decision(task, level, reason, override.get(task))
