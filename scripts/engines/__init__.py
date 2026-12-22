"""Build playable engine projects from the same staged world and Game IR."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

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
        (folder / "bindings.json").write_text(json.dumps(bindings))
        (folder / "mission.json").write_text(json.dumps(mission, ensure_ascii=False, indent=2))
        subprocess.run([blender, "-b", "--factory-startup", "--disable-autoexec", str(scene),
                        "--python-exit-code", "1", "-P", str(HERE / "export_world.py"),
                        "--", str(folder)], check=True)
        (folder / "bindings.json").unlink()
        # Load the GLB at runtime without depending on editor import caches.
        (folder / "world.glb").rename(folder / "world.bin")
        for name in ("project.godot", "main.tscn", "game.gd", "events.gd"):
            shutil.copyfile(HERE / "godot" / name, folder / name)
        folder.rename(output)
    return output


ENGINES = {"godot": build_godot}
