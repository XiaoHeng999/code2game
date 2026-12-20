"""Export world-space static geometry and animated skeletal FBX assets."""
import json
from pathlib import Path
import shutil

import bpy


def fbx(path, objects, animated=False):
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]
    result = bpy.ops.export_scene.fbx(
        filepath=str(path),use_selection=True,object_types={'ARMATURE','MESH'},
        axis_forward='-Y',axis_up='Z',apply_unit_scale=True,apply_scale_options='FBX_SCALE_UNITS',
        add_leaf_bones=False,use_armature_deform_only=True,armature_nodetype='NULL',
        bake_anim=animated,bake_anim_use_nla_strips=False,bake_anim_use_all_actions=False,
        bake_anim_force_startend_keying=True,bake_anim_step=1,bake_anim_simplify_factor=0,
        path_mode='COPY',embed_textures=True)
    if 'FINISHED' not in result or path.stat().st_size < 1024:
        raise RuntimeError(f"FBX export failed: {path}")


def export(directory, scene, static, rigs):
    directory.mkdir()
    # GLB images can have identical empty source paths. The FBX exporter
    # deduplicates by path, so assign unique files before embedding.
    textures = {}
    for material in bpy.data.materials:
        if not material.use_nodes:
            continue
        for node in material.node_tree.nodes:
            if node.type != "TEX_IMAGE" or not node.image:
                continue
            image = node.image
            if image.name not in textures:
                texture = directory/f"T_{len(textures):03d}.png"
                image.filepath_raw = str(texture)
                image.file_format = "PNG"
                image.save()
                textures[image.name] = {"file":texture.name, "space":image.colorspace_settings.name,
                                        "materials":[]}
            textures[image.name]["materials"].append(material.name)
    records = []
    for name,group in [("SM_World",[o for o in static if o.name not in ("River","Groves")]),
                       ("SM_River",[o for o in static if o.name=="River"]),
                       ("SM_Groves",[o for o in static if o.name=="Groves"])]:
        if group:
            fbx(directory/(name+".fbx"),group)
            records.append({"kind":"static","file":name+".fbx","collision":name=="SM_World"})
    for index,rig in enumerate(rigs):
        # Run only after saving the Blender scene. Transfer object motion to the
        # skeleton root so the FBX actor can be spawned at the world origin.
        frames = range(scene.frame_start,scene.frame_end+1)
        locations = []
        for frame in frames:
            scene.frame_set(frame)
            locations.append(rig.location.copy())
        action = rig.animation_data.action
        for curve in list(action.fcurves):
            if curve.data_path == "location":
                action.fcurves.remove(curve)
        rig.location = (0,0,0)
        root = rig.pose.bones["root"]
        inverse = root.bone.matrix_local.to_3x3().inverted()
        for frame,location in zip(frames,locations):
            scene.frame_set(frame)
            root.location += inverse @ location
            root.keyframe_insert("location",frame=frame,group="root")
        scene.frame_set(1)
        name = f"SK_Actor_{index:03d}.fbx"
        meshes = [o for o in rig.children if o.type=='MESH']
        fbx(directory/name,[rig,*meshes],True)
        records.append({"kind":"skeletal","file":name,"id":rig.name,
                        "bones":len(rig.data.bones),"meshes":len(meshes),
                        "travel_m":(locations[-1]-locations[0]).length})
    if not records:
        raise ValueError("No meshes to export")
    bundle = {"fps":scene.render.fps,"frames":scene.frame_end,"assets":records,"textures":textures,
              "omitted":["shape-key secondary motion","camera","lighting","gameplay logic"]}
    (directory/"manifest.json").write_text(json.dumps(bundle,indent=2))
    shutil.copyfile(Path(__file__).with_name("ue5_import.py"),directory/"ue5_import.py")
    return bundle
