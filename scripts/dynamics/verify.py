"""Read back exported FBX files in an isolated Blender process."""
import json
from pathlib import Path
import sys
import bpy


def verify(folder):
    bundle = json.loads((folder/"manifest.json").read_text())
    checks = []
    for texture in bundle["textures"].values():
        if (folder/texture["file"]).stat().st_size == 0:
            raise ValueError("Empty texture")
    for entry in bundle["assets"]:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        scene.render.fps = bundle["fps"]
        bpy.ops.import_scene.fbx(filepath=str(folder/entry["file"]),anim_offset=0)
        meshes = [obj for obj in scene.objects if obj.type=="MESH"]
        if not meshes or any(not obj.data.polygons for obj in meshes):
            raise ValueError("No mesh geometry: "+entry["file"])
        check = {"file":entry["file"], "meshes":len(meshes)}
        images = [img for img in bpy.data.images if img.type=="IMAGE"]
        if any(not img.size[0] for img in images):
            raise ValueError("Missing FBX image")
        check["images"] = len(images)
        if entry["kind"]=="skeletal":
            rig, = [o for o in scene.objects if o.type=="ARMATURE"]
            if len(meshes)!=entry["meshes"] or len(rig.data.bones)!=entry["bones"]:
                raise ValueError("Skeletal mesh count or hierarchy size changed")
            if any(not any(m.type=="ARMATURE" and m.object==rig for m in obj.modifiers) for obj in meshes):
                raise ValueError("Missing skin bindings")
            start,end = rig.animation_data.action.frame_range
            if abs(end-start+1-bundle["frames"]) > .01:
                raise ValueError("Unexpected clip duration")
            positions = []
            for frame in [start,end]:
                scene.frame_set(round(frame))
                positions.append(rig.matrix_world @ rig.pose.bones["root"].head)
            travel = (positions[-1]-positions[0]).length
            if abs(travel-entry["travel_m"])>.001:
                raise ValueError("Root motion changed after export")
            check.update(travel_m=travel, bones=len(rig.data.bones), frames=round(end-start+1))
        checks.append(check)
    (folder/"blender_readback.json").write_text(json.dumps(checks, indent=2))


if __name__ == "__main__":
    verify(Path(sys.argv[-1]))
