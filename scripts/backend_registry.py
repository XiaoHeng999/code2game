"""Capability catalog and validation shared by preview and execution."""
from dataclasses import dataclass, asdict

DEFAULTS = {"agent": "codex", "image": "codex_native_image", "mesh": "hunyuan3d"}
BUILTINS = {name: {"kind": name} for name in (*DEFAULTS.values(), "procedural")}


@dataclass(frozen=True)
class BackendKind:
    task: str
    requires_image: bool = False
    supports_references: bool = False
    local_geometry: bool = False


KINDS = {
    "codex": BackendKind("agent"),
    "chat_completions": BackendKind("agent"),
    "codex_native_image": BackendKind("image", supports_references=True),
    "images_generations": BackendKind("image"),
    "hunyuan3d": BackendKind("mesh", requires_image=True),
    "library": BackendKind("mesh", local_geometry=True),
    "procedural": BackendKind("mesh", local_geometry=True),
    "mesh_command": BackendKind("mesh", requires_image=True),
    "placeholder": BackendKind("unavailable"),
}


def check_keys(obj, allowed, context):
    if not isinstance(obj, dict) or set(obj) - set(allowed):
        raise ValueError(f"Invalid {context}, allowed keys: {sorted(allowed)}")


class BackendRegistry:
    def __init__(self, providers):
        self.providers = dict(BUILTINS)
        for name, spec in providers.items():
            if name in BUILTINS or not name or not isinstance(spec, dict):
                raise ValueError(f"Invalid or reserved provider: {name}")
            kind = spec.get("kind")
            for field in ("api_key_env", "base_url_env", "model"):
                if field in spec and (not isinstance(spec[field], str) or not spec[field].strip()):
                    raise ValueError(f"Invalid {name}.{field}")
            if kind in ("chat_completions", "images_generations"):
                check_keys(spec, ("kind", "base_url_env", "api_key_env", "model"), name)
                for field in ("base_url_env", "model"):
                    if field not in spec:
                        raise ValueError(f"{name} requires {field}")
            elif kind == "library":
                check_keys(spec, ("kind", "catalog", "embedding_command", "min_similarity"), name)
                if "embedding_command" in spec or "min_similarity" in spec:
                    cmd = spec.get("embedding_command")
                    if not isinstance(cmd, list) or not cmd or not all(isinstance(v, str) and v for v in cmd):
                        raise ValueError(f"{name} requires an embedding_command array")
                    score = spec.get("min_similarity")
                    if type(score) not in (float, int) or not 0 <= score <= 1:
                        raise ValueError(f"{name} requires min_similarity in [0, 1]")
                if not isinstance(spec.get("catalog"), str) or not spec["catalog"].strip():
                    raise ValueError(f"{name} requires a catalog")
            elif kind == "mesh_command":
                check_keys(spec, ("kind", "command", "timeout"), name)
                if "timeout" in spec and (type(spec["timeout"]) is not int or spec["timeout"] <= 0):
                    raise ValueError(f"Invalid {name}.timeout")
                cmd = spec.get("command")
                if not isinstance(cmd, list) or not cmd or not all(isinstance(x, str) and x for x in cmd):
                    raise ValueError(f"{name} requires a command array")
            elif kind == "hunyuan3d":
                check_keys(spec, ("kind", "steps", "octree_resolution"), name)
                for field in set(spec) - {"kind"}:
                    if type(spec[field]) is not int or spec[field] < 1:
                        raise ValueError(f"Invalid {name}.{field}")
            elif kind == "codex":
                check_keys(spec, ("kind", "model"), name)
            elif kind == "placeholder":
                check_keys(spec, ("kind",), name)
            else:
                raise ValueError(f"Unknown backend kind for {name}: {kind}")
            self.providers[name] = spec

    def validate(self, task, name):
        if not isinstance(name, str):
            raise ValueError(f"Expected {task} provider name")
        kind = self.providers.get(name, {}).get("kind")
        if kind == "placeholder":
            raise ValueError(f"{name} is a placeholder. Configure an adapter before routing to it.")
        if kind not in KINDS or KINDS[kind].task != task:
            raise ValueError(f"Unsupported {task} provider: {name}")

    def describe(self):
        return {name: {"kind": spec["kind"], **asdict(KINDS[spec["kind"]])}
                for name, spec in self.providers.items()}
