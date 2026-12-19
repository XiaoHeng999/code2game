"""Headless Blender worker for static game props."""
import json
from pathlib import Path
import sys

import bpy


def activate(obj):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def apply_material(obj, spec):
    if any(k.endswith("_map") for k in spec) and not obj.data.uv_layers:
        activate(obj)
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(island_margin=.02)
        bpy.ops.object.mode_set(mode="OBJECT")
    obj.data.materials.clear()
    for attr in list(obj.data.color_attributes):
        obj.data.color_attributes.remove(attr)
    material = bpy.data.materials.new("Game PBR")
    obj.data.materials.append(material)
    material.use_nodes = True
    tree = material.node_tree
    shader = tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*spec.get("color", [1, 1, 1]), 1)
    shader.inputs["Metallic"].default_value = spec.get("metallic", 0)
    shader.inputs["Roughness"].default_value = spec.get("roughness", .5)
    for key in ("base_color_map", "normal_map"):
        if key not in spec:
            continue
        tex = tree.nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(spec[key])
        if key == "base_color_map":
            tree.links.new(tex.outputs["Color"], shader.inputs["Base Color"])
        else:
            tex.image.colorspace_settings.name = "Non-Color"
            normal = tree.nodes.new("ShaderNodeNormalMap")
            tree.links.new(tex.outputs["Color"], normal.inputs["Color"])
            tree.links.new(normal.outputs["Normal"], shader.inputs["Normal"])


def export(objects, path):
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        obj.select_set(True)
    bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=True,
                              export_animations=False, export_cameras=False, export_lights=False)


def simplify(obj, ratio):
    if ratio < 1:
        activate(obj)
        modifier = obj.modifiers.new("Simplify", "DECIMATE")
        modifier.ratio = ratio
        bpy.ops.object.modifier_apply(modifier=modifier.name)
        if not obj.data.polygons:
            raise ValueError("Decimation removed all faces")


def collider(objects, kind):
    import bmesh
    vertices = [obj.matrix_world @ v.co for obj in objects for v in obj.data.vertices]
    if kind == "box":
        bounds = [(min(axis), max(axis)) for axis in zip(*vertices)]
        bpy.ops.mesh.primitive_cube_add(size=1, location=[(a+b)/2 for a,b in bounds])
        obj = bpy.context.object
        obj.dimensions = [b-a for a,b in bounds]
        bpy.context.view_layer.update()
    else:
        bm = bmesh.new()
        for co in vertices:
            bm.verts.new(co)
        bmesh.ops.convex_hull(bm, input=list(bm.verts), use_existing_faces=False)
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
        mesh = bpy.data.meshes.new("Convex")
        bm.to_mesh(mesh)
        bm.free()
        obj = bpy.data.objects.new("Hull", mesh)
        bpy.context.collection.objects.link(obj)
    obj.name = "Collision"
    return obj


def finish(task):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=task["source"])
    objects = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
    if not objects or bpy.data.armatures or bpy.data.actions or any(o.data.shape_keys for o in objects):
        raise ValueError("Only static mesh props are supported")
    options = task["mesh"]
    directory = Path(task["directory"])
    for obj in objects:
        obj.data = obj.data.copy()
        world = obj.matrix_world.copy()
        obj.parent = None
        obj.matrix_world = world
        if "quad_faces" in options:
            activate(obj)
            status = bpy.ops.object.quadriflow_remesh(use_mesh_symmetry=False, target_faces=options["quad_faces"])
            if "FINISHED" not in status or not any(len(p.vertices) == 4 for p in obj.data.polygons):
                raise ValueError("QuadriFlow could not produce quads")
        simplify(obj, options.get("ratio", 1))
        if task["material"] is not None:
            apply_material(obj, task["material"])
    export(objects, directory / "lod0.glb")
    for level, ratio in enumerate(options.get("lod_ratios", []), 1):
        copies = []
        for obj in objects:
            duplicate = obj.copy()
            duplicate.data = obj.data.copy()
            bpy.context.collection.objects.link(duplicate)
            simplify(duplicate, ratio)
            copies.append(duplicate)
        export(copies, directory / f"lod{level}.glb")
        for obj in copies:
            bpy.data.objects.remove(obj, do_unlink=True)
    if options.get("collision"):
        export([collider(objects, options["collision"])], directory / "collision.glb")


if __name__ == "__main__":
    for task in json.loads(Path(sys.argv[-1]).read_text()):
        finish(task)
