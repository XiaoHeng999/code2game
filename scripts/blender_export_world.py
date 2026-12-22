"""Blender worker. Export a static snapshot without modifying the staged blend."""
import json
from pathlib import Path
import sys

import bpy

folder = Path(sys.argv[-1])
bindings = json.loads((folder / "bindings.json").read_text())
scene = bpy.context.scene
bpy.ops.object.select_all(action="DESELECT")
found = set()
for index, obj in enumerate(list(scene.objects)):
    if obj.type not in {"MESH", "CURVE", "SURFACE", "FONT"} or obj.hide_render:
        continue
    tag = bindings.get(obj.name)
    if tag:
        found.add(tag)
        obj.name = f"{tag}_{index}"
    obj.hide_set(False)
    obj.select_set(True)
if found != set(bindings.values()):
    raise ValueError(f"Missing target meshes: {set(bindings.values()) - found}")
# glTF cannot represent Blender noise → color ramp nodes. Preserve their
# authored viewport color instead of the exporter's white default.
for material in bpy.data.materials:
    if not material.use_nodes or material.library:
        continue
    tree = material.node_tree
    for node in tree.nodes:
        if node.type != "BSDF_PRINCIPLED":
            continue
        color = node.inputs["Base Color"]
        if color.is_linked and color.links[0].from_node.type == "VALTORGB":
            tree.links.remove(color.links[0])
            color.default_value = material.diffuse_color

bpy.ops.export_scene.gltf(filepath=str(folder / "world.glb"), use_selection=True,
                           export_format="GLB", export_apply=True, export_animations=False,
                           export_skins=False, export_cameras=False, export_lights=False)
