"""Execute inside UE5 Editor with Python and Editor Scripting Utilities enabled.
The destination must be unused. Imported actors are placed in the open level.
The level is not saved by this script. Use an empty level for the first import.
"""
import json
from pathlib import Path
import unreal

DEST = "/Game/Code2GamesDynamic"
ROOT = Path(__file__).resolve().parent


def import_mesh(entry):
    skeletal = entry["kind"] == "skeletal"
    options = unreal.FbxImportUI()
    options.set_editor_property("automated_import_should_detect_type", False)
    options.set_editor_property("import_mesh", True)
    options.set_editor_property("import_as_skeletal", skeletal)
    options.set_editor_property("import_animations", skeletal)
    options.set_editor_property("import_textures", True)
    options.set_editor_property("import_materials", True)
    options.set_editor_property("mesh_type_to_import", unreal.FBXImportType.FBXIT_SKELETAL_MESH
                                if skeletal else unreal.FBXImportType.FBXIT_STATIC_MESH)
    data = options.get_editor_property("skeletal_mesh_import_data" if skeletal else "static_mesh_import_data")
    data.set_editor_property("convert_scene", True)
    data.set_editor_property("convert_scene_unit", True)
    if not skeletal:
        data.set_editor_property("combine_meshes", True)
        data.set_editor_property("transform_vertex_to_absolute", True)
        data.set_editor_property("auto_generate_collision", False)
    task = unreal.AssetImportTask()
    for key,value in dict(filename=str(ROOT/entry["file"]), destination_path=DEST+"/"+Path(entry["file"]).stem,
                          automated=True, replace_existing=False, save=True, options=options,
                          factory=unreal.FbxFactory()).items():
        task.set_editor_property(key,value)
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    assets = [unreal.load_asset(p) for p in task.get_editor_property("imported_object_paths")]
    cls = unreal.SkeletalMesh if skeletal else unreal.StaticMesh
    mesh, = [a for a in assets if isinstance(a,cls)]
    if entry.get("collision"):
        setup = mesh.get_editor_property("body_setup")
        setup.set_editor_property("collision_trace_flag",unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE)
        unreal.EditorAssetLibrary.save_loaded_asset(mesh)
    actor = unreal.get_editor_subsystem(unreal.EditorActorSubsystem).spawn_actor_from_object(mesh,unreal.Vector(0,0,0))
    if not actor:
        raise RuntimeError("Cannot spawn "+entry["file"])
    if skeletal:
        clip, = [a for a in assets if isinstance(a,unreal.AnimSequence)]
        component = actor.get_component_by_class(unreal.SkeletalMeshComponent)
        component.set_animation_mode(unreal.AnimationMode.ANIMATION_SINGLE_NODE)
        component.set_animation(clip)
        component.play(True)


def main():
    if unreal.EditorAssetLibrary.does_directory_exist(DEST):
        raise RuntimeError("Choose an unused DEST before importing")
    for entry in json.loads((ROOT/"manifest.json").read_text())["assets"]:
        import_mesh(entry)


if __name__ == "__main__":
    main()
