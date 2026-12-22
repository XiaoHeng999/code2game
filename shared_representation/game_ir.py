"""Game IR v1. Paths are relative to the IR file, transforms are in world meters."""
import json
import math
import os
from pathlib import Path


def read_optional(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def validate_ir(game):
    if game.get("version") != "code2games/1":
        raise ValueError("Unsupported Game IR version")

    def ids(items):
        result = {item["id"] for item in items}
        if len(result) != len(items) or any(not isinstance(k, str) or not k.strip() for k in result):
            raise ValueError("Missing or duplicate IR identifier")
        return result

    def vector(values, positive=False):
        if not isinstance(values, list) or len(values) != 3 or not all(
            type(n) in (float, int) and math.isfinite(n) and (not positive or n > 0) for n in values
        ):
            raise ValueError(f"Invalid IR vector: {values}")

    assets = ids(game["assets"])
    instances = ids(game["instances"])
    for item in game["assets"]:
        if item.get("size_m") is not None:
            vector(item["size_m"], True)
    for item in game["instances"]:
        vector(item["position_m"])
        if item.get("asset_id") is not None and item["asset_id"] not in assets:
            raise ValueError(f"Unknown asset for {item['id']}")
    for actor in game["characters"]:
        vector(actor["position_m"])
    for track in ("beats", "camera_track", "event_track"):
        for event in game["timeline"].get(track, []):
            if event.get("placement_id") and event["placement_id"] not in instances:
                raise ValueError(f"Dangling placement in {track}")
            if event.get("asset_id") and event["asset_id"] not in assets:
                raise ValueError(f"Dangling asset in {track}")
    json.dumps(game, allow_nan=False)


def build_ir(stage, root, plan, assets_only=False):
    def relative(source, required=True):
        path = (root / source).resolve()
        if required and (not path.is_file() or not path.stat().st_size):
            raise FileNotFoundError(path)
        return Path(os.path.relpath(path, stage)).as_posix()

    def load(name):
        return {} if assets_only else read_optional(stage / name)

    assets, bindings = [], {}
    for item in plan["assets"]:
        record = {"id": item["asset_id"], "name": item["asset_name"], "role": item.get("asset_role"),
                  "size_m": item.get("expected_size_meters"), "mesh": relative(item["expected_glb_path"]),
                  "material": item.get("material_profile"), "lods": [], "collision": None}
        for lod in item.get("lods", []):
            record["lods"].append({**lod, "path": relative(lod["path"])})
        if item.get("collision"):
            collider = item["collision"]
            record["collision"] = {**collider, "path": relative(collider["path"])}
        assets.append(record)
        for key in item.get("placement_ids", []):
            if key in bindings:
                raise ValueError(f"Duplicate binding for {key}")
            bindings[key] = record["id"]

    packet = "default_camera_packet/"
    metadata = load(packet + "default_camera_metadata.json")
    scene = metadata.get("source", {}).get("blend")
    placement = load(packet + "gameplay_placement_plan.json").get("placement_plan", {})
    report = load("asset_placement/asset_placement_report.json")
    if report and not report.get("ok"):
        raise ValueError("Cannot export a failed placement report")
    elements = report.get("placements", placement.get("elements", []))
    authored = {item["placement_id"]: item for item in placement.get("elements", [])}
    instances = []
    for element in elements:
        key = element["placement_id"]
        asset_id = bindings.get(key)
        source = authored.get(key, element)
        if element.get("asset_id") and element["asset_id"] != asset_id:
            raise ValueError(f"Asset plan and placement report disagree for {key}")
        instances.append({**{k: source[k] for k in ("components", "gameplay_purpose", "source_requirement_index")
                             if k in source}, "id": key, "type": element["element_type"], "asset_id": asset_id,
                          "instance_objects": element.get("instance_objects", []),
                          "position_m": element["world_xyz"], "scale": element.get("scale_xyz"),
                          "root_matrix": element.get("root_matrix"), "pivot_m": element.get("pivot_m"),
                          "spin_revolutions": element.get("spin_revolutions", 0)})
    if not assets_only and set(bindings) - {i["id"] for i in instances}:
        raise ValueError("Unresolved placement references in asset plan")

    npc = load("npc_staging/npc_staging_report.json")
    characters = []
    if npc.get("ok"):
        characters.append({"id": "player", "source": relative(npc["npc_fbx"], required=False),
                           "height_m": npc["npc_height_m"], "position_m": npc["spawn_position"],
                           "yaw_degrees": npc.get("yaw_degrees")})
    path = load("gameplay_path/gameplay_path.json")
    timeline = {k: path[k] for k in ("fps", "frame_start", "frame_end", "actor_kind", "camera_system",
                                      "camera_track", "event_track", "beats") if k in path}
    game = {"version": "code2games/1", "coordinates": {"unit": "meter", "up": "Z",
            "handedness": "right", "mesh_up": "Y", "matrix_layout": "row-major"},
            "scene": {"source": relative(scene, required=False) if scene else None,
                      "camera": metadata.get("camera")},
            "assets": assets, "instances": instances, "characters": characters,
            "rules": load(packet + "game_rule_plan.json").get("game_rule_plan", {}),
            "timeline": timeline}
    validate_ir(game)
    return game
