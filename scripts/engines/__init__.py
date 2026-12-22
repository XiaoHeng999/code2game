"""Build playable engine projects from the same staged world and Game IR."""
import json
from pathlib import Path
import shutil
import tempfile

from export_scene import export_world
from .mission import compile_mission

HERE = Path(__file__).parent


def build_godot(stage, game, output, blender, spec):
    mission = compile_mission(game, spec)
    entities = {item["id"]: item for item in game["instances"]}
    bindings = {}
    for step in mission["steps"]:
        if not mission["components"][step["target"]][step["component"]]["geometry"]:
            continue
        tag = f"Objective{list(entities).index(step['target'])}"
        step["tag"] = tag
        for name in entities[step["target"]]["instance_objects"]:
            if bindings.setdefault(name, tag) != tag:
                raise ValueError(f"Shared mesh in two mission targets: {name}")
    scene = stage / "staged_scene.blend"
    if not scene.is_file():
        raise FileNotFoundError(scene)
    output = Path(output).resolve()
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        folder = Path(temp)
        (folder / "mission.json").write_text(json.dumps(mission, ensure_ascii=False, indent=2))
        export_world(scene, folder, blender, bindings)
        # Load the GLB at runtime without depending on editor import caches.
        (folder / "world.glb").rename(folder / "world.bin")
        for name in ("project.godot", "main.tscn", "game.gd", "events.gd"):
            shutil.copyfile(HERE / "godot" / name, folder / name)
        folder.rename(output)
    return output


ENGINES = {"godot": build_godot}
