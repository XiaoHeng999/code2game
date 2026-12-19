"""Explicitly indexed, local GLBs. Asset plans never supply source paths."""
from collections import defaultdict
import json
from pathlib import Path
import re
import sys
import subprocess

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "shared_representation"))
from mesh_quality import inspect_glb_flat_base


def normalize(value):
    return re.sub(r"[\s_-]+", " ", value.casefold()).strip()


class AssetLibrary:
    def __init__(self, path, spec=None):
        self.spec = spec or {}
        self.items = []
        self.cache = {}
        self.index = defaultdict(list)
        catalog = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(catalog, list):
            raise ValueError("Library must be an array")
        for entry in catalog:
            if not isinstance(entry, dict) or set(entry) - {"name", "aliases", "path", "role", "style", "description"}:
                raise ValueError(f"Invalid library entry in {path}")
            aliases = entry.get("aliases", [])
            if not isinstance(aliases, list) or not isinstance(entry.get("path"), str):
                raise ValueError(f"Invalid aliases or path in {path}")
            source = (path.parent / entry["path"]).resolve()
            if source.suffix.lower() != ".glb":
                raise ValueError("Expected a .glb library file")
            self.items.append((entry, source))
            for key in [entry.get("name"), *aliases]:
                if not isinstance(key, str) or not normalize(key):
                    raise ValueError("Expected nonempty asset name or alias")
                self.index[normalize(key)].append((entry, source))

    def ranked(self, asset):
        def compatible(item):
            return ((not item.get("role") or item["role"] == asset.get("asset_role"))
                    and (not asset.get("style") or item.get("style") == asset["style"]))

        key = normalize(asset["asset_name"])
        exact = self.index.get(key, ())
        for item, path in exact:
            if compatible(item):
                yield item, path, None
        if not self.spec.get("embedding_command"):
            return
        candidates = [(item, path) for item, path in self.items if compatible(item) and (item, path) not in exact]
        if not candidates:
            return
        import numpy as np
        texts = ["query: " + key] + [
            "passage: " + " ".join([item["name"], *item.get("aliases", []), item.get("description", "")]).strip()
            for item, _ in candidates]
        missing = list(dict.fromkeys(t for t in texts if t not in self.cache))
        if missing:
            result = subprocess.run(self.spec["embedding_command"], input=json.dumps(missing), text=True,
                                    stdout=subprocess.PIPE, check=True, timeout=300, cwd=Path(__file__).resolve().parents[1])
            vectors = np.asarray(json.loads(result.stdout), dtype=float)
            if vectors.ndim != 2 or len(vectors) != len(missing) or not np.isfinite(vectors).all():
                raise ValueError("Invalid embedding matrix")
            norms = np.linalg.norm(vectors, axis=1, keepdims=True)
            if (norms == 0).any():
                raise ValueError("Empty embedding")
            self.cache.update(zip(missing, vectors / norms))
        scores = np.stack([self.cache[t] for t in texts[1:]]) @ self.cache[texts[0]]
        for i in np.argsort(-scores, kind="stable"):
            if scores[i] >= self.spec["min_similarity"]:
                yield (*candidates[i], float(scores[i]))

    def lookup(self, asset, quality):
        rejected = []
        for item, path, similarity in self.ranked(asset):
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
            return {"source": str(path), "matched_name": item["name"], "similarity": similarity, "excluded_files": rejected}
        return {"rejected": "no compatible library asset", "excluded_files": rejected}
