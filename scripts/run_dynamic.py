"""Build an isolated Blender scene and optional UE5 package from a Game IR file."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'shared_representation'))
from game_ir import validate_ir


def validate(game, profile):
    validate_ir(game)
    coordinates = game["coordinates"]
    if any(coordinates.get(k) != v for k,v in dict(unit="meter", up="Z", handedness="right", mesh_up="Y").items()):
        raise ValueError("Expected right-handed, Z-up Game IR in meters and Y-up GLBs")
    if not isinstance(profile, dict) or set(profile)-{"actors","terrain","frames","fps"}:
        raise ValueError("Unknown scene profile options")
    ids = {a["id"] for a in game["assets"]}
    names = set()
    for actor in profile.get("actors", []):
        if set(actor)-{"id","human","quadruped","position","effects","gait","retarget"}:
            raise ValueError("Unknown actor options")
        if not actor.get("id") or actor["id"] in names:
            raise ValueError("Actor IDs must be unique and nonempty")
        names.add(actor["id"])
        parts = {"human","quadruped"} & actor.keys()
        if not parts or any(actor[k]["asset"] not in ids for k in parts):
            raise ValueError("Missing rig asset")
        if actor.get("effects") and (len(parts)!=2 or set(actor["effects"])-{"reins","cape"}):
            raise ValueError("Only mounted actors support reins and cape")
        if "gait" in actor and "retarget" in actor:
            raise ValueError("Choose a gait or a retargeted clip")
        if actor.get("gait","walk") not in ("idle","walk","trot","gallop"):
            raise ValueError("Unknown gait")
    for key, limit in (("frames", 5000), ("fps", 240)):
        value = profile.get(key,30)
        if type(value) is not int or not 1 <= value <= limit:
            raise ValueError(f"Invalid {key}")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ir", type=Path, required=True)
    p.add_argument("--profile", type=Path)
    p.add_argument("--output", type=Path, required=True, help="New output directory")
    p.add_argument("--blender",default=os.environ.get("BLENDER_BIN","blender"))
    p.add_argument("--video",action="store_true")
    p.add_argument("--ue5",action="store_true")
    p.add_argument("--preview",action="store_true")
    args = p.parse_args()
    game = json.loads(args.ir.read_text())
    profile = json.loads(args.profile.read_text()) if args.profile else {}
    validate(game,profile)
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    request = {"ir":str(args.ir.resolve()), "profile":profile,
               "base":str(args.profile.resolve().parent if args.profile else args.ir.resolve().parent),
               "video":args.video, "ue5":args.ue5, "preview":args.preview}
    job = out/"job.json"
    job.write_text(json.dumps(request, indent=2))
    with (out/"build.log").open("w") as log:
        result = subprocess.run([args.blender,"-b","--factory-startup","--disable-autoexec",
                                 "--python-exit-code","1","-P",str(ROOT/"scripts/dynamics/build.py"),"--",str(job)],
                                stdout=log,stderr=subprocess.STDOUT)
    if result.returncode or not (out/"report.json").is_file():
        raise RuntimeError(f"Scene build failed. Inspect {out/'build.log'}")
    if args.ue5:
        with (out/"readback.log").open("w") as log:
            subprocess.run([args.blender,"-b","--factory-startup","--disable-autoexec",
                            "--python-exit-code","1","-P",str(ROOT/"scripts/dynamics/verify.py"),
                            "--",str(out/"UE5")], stdout=log,stderr=subprocess.STDOUT,check=True)
    print(out/"world.blend")


if __name__ == "__main__":
    main()
