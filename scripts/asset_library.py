"""Explicitly indexed, local GLBs. Asset plans never supply source paths."""
from collections import defaultdict
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shared_representation"))
from mesh_quality import inspect_glb_flat_base


def normalize(value):
    return re.sub(r"[\s_-]+", " ", value.casefold()).strip()


class AssetLibrary:
    def __init__(self, path):
        self.index = defaultdict(list)
        catalog = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(catalog, list):
            raise ValueError("Library must be an array")
        for entry in catalog:
            if not isinstance(entry, dict) or set(entry) - {"name", "aliases", "path", "role", "style"}:
                raise ValueError(f"Invalid library entry in {path}")
            aliases = entry.get("aliases", [])
            if not isinstance(aliases, list) or not isinstance(entry.get("path"), str):
                raise ValueError(f"Invalid aliases or path in {path}")
            source = (path.parent / entry["path"]).resolve()
            if source.suffix.lower() != ".glb":
                raise ValueError("Expected a .glb library file")
            for key in [entry.get("name"), *aliases]:
                if not isinstance(key, str) or not normalize(key):
                    raise ValueError("Expected nonempty asset name or alias")
                self.index[normalize(key)].append((entry, source))

    def lookup(self, asset, quality):
        matches = self.index.get(normalize(asset["asset_name"]), ())
        rejected = []
        for item, path in matches:
            if item.get("role") and item["role"] != asset.get("asset_role"):
                continue
            if asset.get("style") and item.get("style") != asset["style"]:
                continue
            try:
                if path.stat().st_size <= 1024:
                    raise ValueError("undersized file")
                with path.open("rb") as stream:
                    if stream.read(4) != b"glTF":
                        raise ValueError("bad header")
                check = inspect_glb_flat_base(path, asset, y_up=True, limits=quality)
                if not check["quality"]["passed"]:
                    raise ValueError(", ".join(check["quality"]["issues"]))
            except Exception as exc:
                rejected.append(f"{path.name}: {exc}")
                continue
            return {"source": str(path), "matched_name": item["name"], "excluded_files": rejected}
        return {"rejected": "no compatible library asset", "excluded_files": rejected}
