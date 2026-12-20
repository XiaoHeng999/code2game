"""Game IR consumer. Builds a new scene without mutating source assets."""
import json
from pathlib import Path
import sys
import bpy
from mathutils import Matrix, Vector

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dynamics import rigging, motion, secondary
from dynamics.terrain import Valley, vegetation


def place(item, asset, path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(path))
    imported = set(bpy.data.objects)-before
    meshes = [o for o in imported if o.type == "MESH"]
    if not meshes or any(o.type == "ARMATURE" for o in imported):
        raise ValueError("Static instances require static meshes")
    corners = [o.matrix_world @ Vector(p) for o in meshes for p in o.bound_box]
    lo = Vector([min(axis) for axis in zip(*corners)])
    hi = Vector([max(axis) for axis in zip(*corners)])
    if item.get("root_matrix") and item.get("pivot_m"):
        transform = Matrix(item["root_matrix"]) @ Matrix.Translation(-Vector(item["pivot_m"]))
    else:
        size = asset.get("size_m") or list(hi-lo)
        scale = item.get("scale") or [v/max(1e-7,span) for v,span in zip(size,hi-lo)]
        pivot = (lo+hi)*.5
        pivot.z = lo.z
        transform = Matrix.Translation(item["position_m"]) @ Matrix.Diagonal((*scale,1)) @ Matrix.Translation(-pivot)
    for o in meshes:
        world = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = transform @ world
        o["placement_id"] = item["id"]
    for o in imported:
        if o not in meshes:
            bpy.data.objects.remove(o,do_unlink=True)
    return meshes


def setup_view(scene, rig, focus):
    scene.world = bpy.data.worlds.new("Sky")
    scene.world.use_nodes = True
    tree = scene.world.node_tree
    sky = tree.nodes.new("ShaderNodeTexSky")
    sky.sun_elevation = .48
    sky.sun_rotation = 2.2
    tree.links.new(sky.outputs[0],tree.nodes['Background'].inputs[0])
    tree.nodes["Background"].inputs["Strength"].default_value = .048
    bpy.ops.object.light_add(type='SUN', rotation=(.45,-.55,-.3))
    bpy.context.object.data.energy = 2
    bpy.ops.object.camera_add()
    cam = scene.camera = bpy.context.object
    offset = Vector((2.5,-6.6,.45))
    cam.rotation_euler = (-offset).to_track_quat('-Z','Y').to_euler()
    cam.data.lens = 45
    if rig:
        cam.parent = rig
    cam.location = focus+offset
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 10
    scene.cycles.use_denoising = True
    scene.render.resolution_x,scene.render.resolution_y = 960,540
    scene.render.resolution_percentage = 100


def main(job):
    request = json.loads(job.read_text())
    out, source = job.parent, Path(request["ir"])
    game = json.loads(source.read_text())
    profile = request["profile"]
    assets = {a["id"]:a for a in game["assets"]}
    paths = {key:(source.parent/a["mesh"]).resolve() for key,a in assets.items()}
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = profile.get("fps",30)
    scene.frame_start,scene.frame_end = 1,profile.get("frames",91)
    report = {"actors":[], "placements":[], "terrain":None, "source_ir":str(source)}
    static, rigs = [], []
    ground = lambda x,y: 0
    if "terrain" in profile:
        terrain_config = dict(profile["terrain"])
        scatter = terrain_config.pop("vegetation", False)
        valley = Valley(**terrain_config)
        static.extend(valley.build())
        if scatter:
            static.append(vegetation(valley, terrain_config.get("seed", 7)))
        ground = valley.sample
        report["terrain"] = {"triangles":len(valley.faces), **profile["terrain"]}
    visible = [i for i in game["instances"] if i.get("asset_id")]
    for item in visible:
        key = item["asset_id"]
        static.extend(place(item,assets[key],paths[key]))
        report["placements"].append(item["id"])
    for actor in profile.get("actors",[]):
        scene.frame_set(1)
        rig = rigging.build(actor,paths)
        rigs.append(rig)
        if "retarget" in actor:
            clip = actor["retarget"]
            rig.location = actor.get("position",[0,0,0])
            animation = motion.retarget(rig,Path(request["base"])/clip["file"],clip["mapping"],scene)
        else:
            animation = motion.gait(rig,actor,scene,ground)
        effects = []
        if actor.get("effects"):
            effects = secondary.simulate(rig,scene,ground,actor["quadruped"]["height"],actor["effects"])
        report["actors"].append({"id":actor["id"],"bones":len(rig.data.bones),
                                 "effects":[o.name for o in effects],**animation})
    scene.frame_set(1)
    focus = Vector((0,0,1.23)) if rigs or not visible else Vector(visible[0]["position_m"])
    setup_view(scene, rigs[0] if rigs else None, focus)
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(out/"world.blend"))
    if request["preview"]:
        scene.frame_set(max(1,scene.frame_end//2))
        scene.render.filepath = str(out/"preview.png")
        bpy.ops.render.render(write_still=True)
    if request["video"]:
        scene.render.filepath = str(out/"motion.mp4")
        scene.render.image_settings.file_format = "FFMPEG"
        scene.render.ffmpeg.format = "MPEG4"
        scene.render.ffmpeg.codec = "H264"
        scene.render.ffmpeg.constant_rate_factor = "HIGH"
        scene.cycles.samples = 4
        scene.render.use_persistent_data = True
        bpy.ops.render.render(animation=True)
        if not (out/"motion.mp4").is_file():
            raise RuntimeError("No preview video was written")
    if request["ue5"]:
        from dynamics.package import export
        report["ue5"] = export(out/"UE5",scene,static,rigs)
    (out/"report.json").write_text(json.dumps(report,indent=2,allow_nan=False))


if __name__ == "__main__":
    main(Path(sys.argv[-1]))
