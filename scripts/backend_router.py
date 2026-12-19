"""Offline, deterministic routing. Only trusted configuration can name providers."""
import json
from pathlib import Path
import re
import os

from backend_registry import BackendRegistry, DEFAULTS, KINDS, check_keys
from asset_library import AssetLibrary
from mesh_quality import validate_limits
from routing_history import RoutingHistory
from procedural_mesh import match_shape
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
        check_keys(config, ("providers", "routes", "stages", "assets", "policy", "quality", "finishing"), "backend config")
        for section, value in config.items():
            if not isinstance(value, dict):
                raise ValueError(f"{section} must be an object")
        self.registry = BackendRegistry(config.get("providers", {}))
        self.providers = self.registry.providers
        self.config_dir = Path(path).resolve().parent if path else Path.cwd()
        self.libraries = {}

        self.finishing = config.get("finishing", {})
        self.quality = config.get("quality", {})
        validate_limits(self.quality)
        policy = config.get("policy", {})
        check_keys(policy, ("weights", "ratings", "history"), "policy")
        self.history = None
        if "history" in policy:
            if not isinstance(policy["history"], str) or not policy["history"].strip():
                raise ValueError("policy.history must be a SQLite file path")
            self.history = RoutingHistory(self.config_dir / policy["history"])
        self.weights = policy.get("weights", {})
        self.ratings = policy.get("ratings", {})
        check_keys(self.ratings, self.providers, "ratings")
        for scores in [self.weights, *self.ratings.values()]:
            check_keys(scores, ("quality", "cost", "latency"), "scores")
            if any(type(x) not in (float, int) or not 0 <= x <= 1 for x in scores.values()):
                raise ValueError("Policy values must be in [0, 1]")

        routes = config.get("routes", {})
        check_keys(routes, DEFAULTS, "routes")
        self.routes = {}
        for task, default in DEFAULTS.items():
            choices = routes.get(task, {})
            check_keys(choices, LEVELS, task)
            self.routes[task] = {}
            for level in LEVELS:
                value = choices.get(level, default)
                candidates = value if isinstance(value, list) else [value]
                if not candidates:
                    raise ValueError(f"Empty route: {task}.{level}")
                for name in candidates:
                    self.registry.validate(task, name)
                if len(set(candidates)) != len(candidates):
                    raise ValueError(f"Duplicate candidate: {task}.{level}")
                self.routes[task][level] = candidates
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
        names = {n for route in self.routes.values() for group in route.values() for n in group}
        names.update(self.stages.values())
        names.update(n for spec in self.assets.values() for k, n in spec.items() if k != "difficulty")
        return names

    def uses(self, kind):
        return any(self.providers[n]["kind"] == kind for n in self.active_names())

    def has_local_mesh(self):
        return any(KINDS[self.providers[n]["kind"]].local_geometry for n in self.active_names())

    def assess(self, name, asset, references, alternatives):
        spec = self.providers[name]
        kind = KINDS[spec["kind"]]
        if references and kind.local_geometry:
            return {"rejected": "local geometry cannot transfer a style reference"}
        if spec["kind"] == "library":
            if name not in self.libraries:
                self.libraries[name] = AssetLibrary(self.config_dir / spec["catalog"], spec)
            return self.libraries[name].lookup(asset, self.quality)
        if spec["kind"] == "procedural":
            shape = match_shape(asset, estimate(asset))
            return {"shape": shape} if shape else {"rejected": "no compatible static prop"}
        if references and kind.task == "image" and not kind.supports_references:
            return {"rejected": "style-reference unsupported"}
        if alternatives and any(k in spec and not os.environ.get(spec[k]) for k in ("base_url_env", "api_key_env")):
            return {"rejected": "gateway environment missing"}
        return {}

    def score(self, rating):
        return sum(weight * rating.get(key, 0.5) * (1 if key == "quality" else -1)
                   for key, weight in self.weights.items())

    def decision(self, task, level, reason, override, asset=None, references=False):
        if level not in LEVELS:
            raise ValueError(f"Invalid difficulty: {level}. Choose from {LEVELS}")
        names = [override] if override else self.routes[task][level]
        evaluations = []
        for name in names:
            info = self.assess(name, asset, references, len(names) > 1)
            if name == "procedural" and level != "simple":
                info = {"rejected": "requires simple mesh difficulty"}
            rating = self.ratings.get(name, {})
            if task == "mesh" and self.history:
                rating, observed = self.history.adjust(name, level, rating)
                info.update(observed)
            evaluations.append({"provider": name, "score": self.score(rating), **info})
        eligible = [item for item in evaluations if "rejected" not in item]
        if not eligible:
            raise ValueError(f"No eligible {task} backend: {evaluations}")
        selected = max(eligible, key=lambda item: item["score"])
        kind = self.providers[selected["provider"]]["kind"]
        return {**selected, "difficulty": level, "reason": reason, "kind": kind,
                "override": override is not None, "candidates": evaluations}

    def stage(self, stage, prompt):
        return self.decision("agent", *classify_stage(stage, prompt), self.stages.get(stage))

    def asset(self, task, asset, references=False):
        override = self.assets.get(asset["asset_id"], {})
        dimensions = estimate(asset)
        level, reason = asset_level(task, asset, dimensions)
        if "difficulty" in override:
            level, reason = override["difficulty"], "configured difficulty"
        route = self.decision(task, level, reason, override.get(task), asset, references)
        route["dimensions"] = dimensions
        if task == "mesh":
            route["requires_image"] = KINDS[route["kind"]].requires_image
            retries = []
            for item in sorted(route["candidates"], key=lambda x: -x["score"]):
                if "rejected" in item or item["provider"] == route["provider"]:
                    continue
                kind = self.providers[item["provider"]]["kind"]
                if KINDS[kind].requires_image == route["requires_image"]:
                    retries.append({**item, "kind": kind})
            route["retries"] = retries[:self.quality.get("max_attempts", 1) - 1]
        return route

    def plan(self, asset, references=False):
        mesh = self.asset("mesh", asset, references)
        image = self.asset("image", asset, references) if mesh["requires_image"] else None
        plan = {"asset_id": asset["asset_id"], "mesh": mesh, "image": image}
        if self.finishing:
            assignments = self.finishing.get("assignments", {})
            key = assignments.get(asset["asset_id"], assignments.get("*"))
            spec = self.finishing.get("materials", {}).get(key, {})
            mesh_options = self.finishing.get("mesh", {})
            plan["finishing"] = {
                "material": key,
                "texture_provider": spec.get("texture_provider"),
                "runs_texture_command": "texture_command" in spec,
                "mesh": mesh_options.get(asset["asset_id"], mesh_options.get("*", {})),
            }
        return plan


def needs_hunyuan(routes):
    return any(choice["kind"] == "hunyuan3d" for route in routes for choice in (route, *route["retries"]))
