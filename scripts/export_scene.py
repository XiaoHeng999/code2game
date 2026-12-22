"""Export a portable static scene from Blender or a stage-9 directory. No gameplay required."""
import argparse
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import tempfile


def mesh_nodes(path):
    """Read only the GLB JSON chunk; geometry and texture buffers may be large."""
    with path.open("rb") as stream:
        header = stream.read(20)
        if len(header) != 20:
            raise ValueError("Truncated GLB")
        magic, version, size, length, kind = struct.unpack("<4sIII4s", header)
        if (magic != b"glTF" or version != 2 or size != path.stat().st_size
                or kind != b"JSON" or length > size - 20):
            raise ValueError("Invalid GLB header")
        doc = json.loads(stream.read(length))
    if not doc.get("meshes"):
        raise ValueError("Scene contains no exported meshes")
    if any("uri" in entry for key in ("buffers", "images") for entry in doc.get(key, [])):
        raise ValueError("Expected embedded resources")
    return [(i, node.get("name", "")) for i, node in enumerate(doc["nodes"]) if "mesh" in node]


def export_world(scene, folder, blender, bindings):
    """Shared geometry worker. Caller controls node bindings and packaging."""
    if not scene.is_file():
        raise FileNotFoundError(scene)
    request = folder / "bindings.json"
    request.write_text(json.dumps(bindings))
    subprocess.run([blender, "-b", "--factory-startup", "--disable-autoexec", str(scene.resolve()),
                    "--python-exit-code", "1", "-P", str(Path(__file__).with_name("blender_export_world.py")),
                    "--", str(folder)], check=True)
    request.unlink()
    return mesh_nodes(folder / "world.glb")


def layout(report):
    if report.get("ok") is not True or not isinstance(report.get("placements"), list):
        raise ValueError("Expected a successful placement report")
    instances, bindings = {}, {}
    for item in report["placements"]:
        key = item["placement_id"]
        if not isinstance(key, str) or not key.strip() or key in instances:
            raise ValueError(f"Invalid or duplicate instance: {key}")
        pos = item["world_xyz"]
        if not isinstance(pos, list) or len(pos) != 3 or not all(
                type(n) in (int, float) and math.isfinite(n) for n in pos):
            raise ValueError(f"Invalid world coordinates for {key}")
        objects = item.get("instance_objects") or []
        if not isinstance(objects, list) or not all(isinstance(n, str) and n for n in objects):
            raise ValueError(f"Invalid object names for {key}")
        for name in objects:
            if bindings.setdefault(name, key) != key:
                raise ValueError(f"Mesh bound to multiple instances: {name}")
        # Store coordinates in glTF space. World transforms are already baked into the scene.
        x, y, z = pos
        instances[key] = dict(id=key, type=item["element_type"], asset_id=item.get("asset_id"),
                              position_m=[x, z, -y], nodes=[])
    return instances, bindings


def export_scene(output, blender, *, scene=None, stage=None):
    if (scene is None) == (stage is None):
        raise ValueError("Choose one source: scene or stage")
    output = Path(output).absolute()
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    instances, bindings = {}, {}
    if stage is not None:
        stage = Path(stage)
        scene = stage / "staged_scene.blend"
        report = stage / "asset_placement/asset_placement_report.json"
        instances, bindings = layout(json.loads(report.read_text()))
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        folder = Path(temp)
        # Keep original scene names. Map actual glTF node indices, never Blender object indices.
        nodes = export_world(Path(scene), folder, blender, {})
        for index, name in nodes:
            if name in bindings:
                instances[bindings[name]]["nodes"].append(index)
        for key in set(bindings.values()):
            if not instances[key]["nodes"]:
                raise ValueError(f"No exported mesh nodes for {key}")
        manifest = dict(version="code2games.scene/1", world="world.glb",
                        coordinates=dict(up="Y", unit="meter", handedness="right"),
                        mesh_node_count=len(nodes), instances=list(instances.values()))
        (folder / "scene.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False))
        folder.rename(output)
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--scene", type=Path, help="Standalone Blender scene")
    source.add_argument("--stage", type=Path, help="Stage-9 directory with placement report")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--blender", default=os.environ.get("BLENDER_BIN", "blender"))
    args = parser.parse_args()
    print(export_scene(args.output, args.blender, scene=args.scene, stage=args.stage))
