"""Prepare independent static asset derivatives without changing source meshes."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
from uuid import uuid4

from backend_registry import check_keys
from backend_adapters import make_backend


def material_spec(spec, directory, job, asset, args=None):
    check_keys(spec, ("color", "metallic", "roughness", "base_color_map", "normal_map", "texture_command", "texture_provider", "texture_prompt"), "material")
    result = dict(spec)
    color = result.get("color", [1, 1, 1])
    if not isinstance(color, list) or len(color) != 3:
        raise ValueError("color must contain three linear RGB values")
    for value in [*color, result.get("metallic", 0), result.get("roughness", .5)]:
        if type(value) not in (float, int) or not 0 <= value <= 1:
            raise ValueError("PBR values must be between 0 and 1")
    if sum(key in spec for key in ("texture_provider", "texture_command", "base_color_map")) > 1:
        raise ValueError("Choose a single source for the base color texture")
    if "texture_prompt" in spec and "texture_provider" not in spec:
        raise ValueError("texture_prompt requires texture_provider")
    if "texture_provider" in result:
        name = result.pop("texture_provider")
        args.router.registry.validate("image", name)
        details = result.pop("texture_prompt", None) or asset["generation_prompt_en"]
        prompt = ("Generate one square, seamless tileable PBR base color texture. Flat orthographic "
                  "surface scan, no lighting, shadows, borders, perspective, labels or objects. "
                  "Material description: " + details)
        provider = make_backend(args.router, {"provider": name}, job / "textures",
                                args.image_timeout, args.codex, args.codex_model)
        target = job / "base_color.png"
        record = provider.generate_image(prompt, target)
        (job / "texture_record.json").write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
        result["base_color_map"] = str(target)
    if "texture_command" in result:
        command = result.pop("texture_command")
        if not isinstance(command, list) or not command or not all(isinstance(v, str) and v for v in command):
            raise ValueError("texture_command must be a command array")
        path = job / "base_color.png"
        request = {"asset": asset, "output": str(path)}
        subprocess.run(command, input=json.dumps(request), text=True, timeout=900, check=True)
        result["base_color_map"] = str(path)
    for key in ("base_color_map", "normal_map"):
        if key in result:
            path = (directory / result[key]).resolve(strict=True)
            if not path.is_file():
                raise ValueError(f"Missing texture: {path}")
            result[key] = str(path)
    return result


def mesh_options(options):
    check_keys(options, ("ratio", "lod_ratios", "collision", "quad_faces"), "mesh processing")
    ratio = options.get("ratio", 1)
    lods = options.get("lod_ratios", [])
    if not isinstance(lods, list) or any(type(v) not in (int, float) or not 0 < v <= 1 for v in [ratio, *lods]):
        raise ValueError("Mesh ratios must be in (0, 1]")
    if any(a <= b for a, b in zip([1, *lods], lods)):
        raise ValueError("LOD ratios must decrease strictly from 1")
    if options.get("collision") not in (None, "convex", "box"):
        raise ValueError("collision must be convex or box")
    if "quad_faces" in options and (type(options["quad_faces"]) is not int or options["quad_faces"] < 4):
        raise ValueError("quad_faces must be an integer >= 4")
    return options


def finish_assets(args, module):
    from mesh_quality import inspect_glb_flat_base

    plan = deepcopy(module.load_json(args.asset_plan or module.DEFAULT_ASSET_PLAN))
    assets = module.load_assets(plan)
    config = args.router.finishing
    check_keys(config, ("materials", "assignments", "mesh"), "finishing")
    materials = config.get("materials", {})
    assignments = config.get("assignments", {})
    if not isinstance(assignments, dict) or not isinstance(materials, dict):
        raise ValueError("Expected material and assignment dictionaries")
    mesh = config.get("mesh", {})
    if not isinstance(mesh, dict):
        raise ValueError("Expected mesh settings per asset")
    root = module.OUTPUT_DIR / "finished"
    batch = root / uuid4().hex
    tasks = []
    for index, asset in enumerate(assets):
        source = module.resolve_project_path(asset["expected_glb_path"]).resolve(strict=True)
        job = batch / str(index)
        job.mkdir(parents=True)
        key = assignments.get(asset["asset_id"], assignments.get("*"))
        material = None
        if key is not None:
            if key not in materials:
                raise ValueError(f"Unknown material: {key}")
            material = material_spec(materials[key], args.router.config_dir, job, asset, args)
        options = mesh_options(mesh.get(asset["asset_id"], mesh.get("*", {})))
        if "quad_faces" in options and material is None:
            raise ValueError("QuadriFlow needs a replacement material because it discards UVs")
        tasks.append(dict(source=str(source), directory=str(job), material=material, mesh=options))
        asset["mesh_options"] = options
        asset["expected_glb_path"] = str(job / "lod0.glb")
        asset["source_glb"] = str(source)
        asset["material_profile"] = key
    if not tasks:
        raise ValueError("Cannot finish an empty plan")
    request = batch / "jobs.json"
    request.write_text(json.dumps(tasks), encoding="utf-8")
    subprocess.run([args.blender, "-b", "--factory-startup", "--python-exit-code", "1", "--python",
                    str(Path(__file__).with_name("blender_finish.py")), "--", str(request)], check=True)
    for asset in assets:
        path = Path(asset["expected_glb_path"])
        result = inspect_glb_flat_base(path, asset, y_up=True, limits=args.router.quality)
        if not result["quality"]["passed"]:
            raise ValueError(f"Rejected derivative {path}: {result['quality']['issues']}")
        asset["finished_faces"] = result["face_count"]
        options = asset["mesh_options"]
        asset["lods"] = []
        for i, ratio in enumerate(options.get("lod_ratios", []), 1):
            lod = path.with_name(f"lod{i}.glb")
            check = inspect_glb_flat_base(lod, asset, y_up=True)
            if not check["quality"]["passed"]:
                raise ValueError(f"Invalid LOD {lod}: {check['quality']['issues']}")
            asset["lods"].append({"ratio": ratio, "path": str(lod), "faces": check["face_count"]})
        if options.get("collision"):
            collision = path.with_name("collision.glb")
            check = inspect_glb_flat_base(collision, {"flat_base_policy": "allow"}, y_up=True)
            asset["collision"] = {"kind": options["collision"], "path": str(collision), "faces": check["face_count"]}
    output = root / "asset_plan.json"
    tmp = batch / "asset_plan.json"
    tmp.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(output)
    print(f"Finished asset plan: {output}")
    return output
