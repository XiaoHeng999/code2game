"""Small, deterministic static props in Blender XYZ, exported as glTF Y-up."""
import math
import re
from uuid import uuid4

SHAPES = {
    "chest": r"\bchest\b|宝箱",
    "crate": r"\bcrate\b|木箱",
    "coin": r"\bcoin\b|金币",
    "sphere": r"\b(sphere|ball)\b|球体",
    "rock": r"\brock\b|石头",
    "cylinder": r"\bcylinder\b|圆柱",
    "box": r"\b(box|cube)\b|方块|箱子",
}


def match_shape(asset, dimensions):
    if any(value != "simple" for key, value in dimensions.items() if key != "texture"):
        return None
    if dimensions["texture"] == "complex":
        return None
    name = asset["asset_name"].lower().replace("_", " ")
    # A template must name the object itself, not a modifier in "coin purse".
    # Allow numeric instance suffixes such as gold_coin_02 or Rock.001.
    name = re.sub(r"[ .-]+\d+$", "", name.strip())
    for shape, pattern in SHAPES.items():
        if re.search(rf"(?:{pattern})$", name):
            if shape in {"box", "cylinder"} and asset.get("flat_base_policy") != "allow":
                return None
            return shape
    return None


def generate_prop(root, shape, asset):
    import numpy as np
    import trimesh as tm

    size = asset.get("expected_size_meters", [1, .12, 1] if shape == "coin" else [1, 1, 1])
    if not isinstance(size, list) or len(size) != 3 or not all(
            type(n) in (int, float) and math.isfinite(n) and n > 0 for n in size):
        raise ValueError("Expected three positive dimensions in meters")
    parts = []

    def add(mesh, color, position=(0, 0, 0)):
        mesh.apply_translation(position)
        mesh.visual.vertex_colors = [*color, 255]
        parts.append(mesh)

    def block(dim, color, position=(0, 0, 0)):
        add(tm.creation.box(extents=dim), color, position)

    wood, brass, iron = (142, 79, 40), (240, 179, 61), (63, 64, 69)
    if shape in ("chest", "crate"):
        for i in range(5):
            block([.19, .92, .86], (125 + i * 6, 73 + i * 3, 38), ((i-2)*.193, 0, .51))
        for x in (-.37, .37):
            block([.085, .98, .90], iron if shape == "chest" else wood, (x, 0, .51))
            for y in (-.37, .37):
                block([.12, .12, .10], iron, (x, y, .05))
        if shape == "chest":
            block([1, 1, .17], wood, (0, 0, .88))
            block([1, 1, .035], iron, (0, 0, .78))
            block([.16, .055, .24], brass, (0, -.506, .75))
            block([.04, .02, .09], iron, (0, -.535, .74))
        else:
            for z in (.14, .9):
                block([1, 1, .12], wood, (0, 0, z))
    elif shape == "coin":
        for radius, height, color in ((.5, .09, brass), (.435, .105, (177, 104, 21)), (.33, .12, brass)):
            disk = tm.creation.cylinder(radius, height, sections=48)
            disk.apply_transform(tm.transformations.rotation_matrix(math.pi / 2, [1, 0, 0]))
            add(disk, color)
    elif shape in ("rock", "sphere"):
        mesh = tm.creation.icosphere(subdivisions=2 if shape == "rock" else 3)
        if shape == "rock":
            mesh.vertices *= np.random.default_rng(17).uniform(.85, 1.15, (len(mesh.vertices), 1))
        add(mesh, (121, 116, 108) if shape == "rock" else (41, 138, 172))
    elif shape == "cylinder":
        add(tm.creation.cylinder(.5, 1, sections=48), iron)
    elif shape == "box":
        block([1, 1, 1], wood)
    else:
        raise ValueError(f"Unknown prop: {shape}")
    mesh = tm.util.concatenate(parts)
    mesh.apply_translation(-mesh.bounds.mean(axis=0))
    mesh.apply_scale(np.array(size) / mesh.extents)
    mesh.apply_translation([0, 0, size[2] / 2])
    mesh.apply_transform(tm.transformations.rotation_matrix(-math.pi / 2, [1, 0, 0]))
    job = root / uuid4().hex
    job.mkdir(parents=True)
    path = job / "result.glb"
    mesh.export(str(path))
    return path
