"""Geometry inspection shared by asset retrieval, cache checks and generation."""


def inspect_glb_flat_base(path, asset, y_up=False):
    """Detect one continuous unintended floor/base near the mesh minimum Z.

    Aggregate bottom area alone is not sufficient: four separated tire contact
    patches can cover a large part of a vehicle footprint without forming a
    floor.  Evaluate connected bottom-face components so distributed supports
    remain valid while a single broad slab is still rejected.
    """
    try:
        import trimesh
    except Exception as exc:
        raise RuntimeError(f"trimesh is required for GLB base inspection: {exc}") from exc

    loaded = trimesh.load(str(path), force="scene", process=False)
    if isinstance(loaded, trimesh.Scene):
        if not loaded.geometry:
            raise RuntimeError(f"GLB base inspection found no mesh geometry: {path}")
        mesh = loaded.to_mesh() if hasattr(loaded, "to_mesh") else loaded.dump(concatenate=True)
    else:
        mesh = loaded
    if mesh is None or len(mesh.vertices) < 3 or len(mesh.faces) < 1:
        raise RuntimeError(f"GLB base inspection found an empty mesh: {path}")

    if y_up:
        mesh.apply_transform(trimesh.transformations.rotation_matrix(1.5707963267948966, [1, 0, 0]))
    bounds = mesh.bounds
    extents = bounds[1] - bounds[0]
    width = float(extents[0])
    depth = float(extents[1])
    height = float(extents[2])
    footprint_area = max(width * depth, 1e-12)
    if height <= 1e-8:
        raise RuntimeError(f"GLB base inspection found degenerate height: {path}")

    bottom_band_height = max(height * 0.06, 1e-6)
    bottom_limit = float(bounds[0][2]) + bottom_band_height
    triangles = mesh.triangles
    face_normals = mesh.face_normals
    face_areas = mesh.area_faces
    bottom_faces = triangles[:, :, 2].max(axis=1) <= bottom_limit
    horizontal_faces = abs(face_normals[:, 2]) >= 0.94
    selected_faces = bottom_faces & horizontal_faces
    projected_bottom_area = float(
        (face_areas[selected_faces] * abs(face_normals[selected_faces, 2])).sum()
    )
    projected_area_ratio = projected_bottom_area / footprint_area

    bottom_vertices = mesh.vertices[mesh.vertices[:, 2] <= bottom_limit]
    if len(bottom_vertices):
        bottom_span = bottom_vertices.max(axis=0) - bottom_vertices.min(axis=0)
        bottom_span_ratio = float(bottom_span[0] * bottom_span[1]) / footprint_area
    else:
        bottom_span_ratio = 0.0

    selected_indices = set(int(index) for index in selected_faces.nonzero()[0])
    adjacency = {index: [] for index in selected_indices}
    if selected_indices:
        for first, second in mesh.face_adjacency:
            first = int(first)
            second = int(second)
            if first in selected_indices and second in selected_indices:
                adjacency[first].append(second)
                adjacency[second].append(first)

    components = []
    unseen = set(selected_indices)
    while unseen:
        seed = unseen.pop()
        component = [seed]
        stack = [seed]
        while stack:
            current = stack.pop()
            for neighbor in adjacency[current]:
                if neighbor in unseen:
                    unseen.remove(neighbor)
                    component.append(neighbor)
                    stack.append(neighbor)
        components.append(component)

    component_metrics = []
    for component in components:
        component_area = float(
            (face_areas[component] * abs(face_normals[component, 2])).sum()
        )
        component_triangles = triangles[component].reshape((-1, 3))
        component_span = component_triangles.max(axis=0) - component_triangles.min(axis=0)
        component_metrics.append({
            "projected_area_ratio": component_area / footprint_area,
            "span_ratio": float(component_span[0] * component_span[1]) / footprint_area,
        })

    continuous_base_components = [
        item for item in component_metrics
        if item["projected_area_ratio"] >= 0.30 and item["span_ratio"] >= 0.55
    ]
    detected = bool(continuous_base_components)
    largest_component_area_ratio = max(
        (item["projected_area_ratio"] for item in component_metrics),
        default=0.0,
    )
    largest_component_span_ratio = max(
        (item["span_ratio"] for item in component_metrics),
        default=0.0,
    )
    policy = str(asset.get("flat_base_policy") or "reject")
    if policy not in {"allow", "reject"}:
        raise ValueError("flat_base_policy must be allow or reject for %s" % asset.get("asset_id"))
    rejected = bool(detected and policy == "reject")
    return {
        "checked": True,
        "policy": policy,
        "policy_reason": str(asset.get("flat_base_reason") or "legacy default: reject unintended flat base"),
        "detected": bool(detected),
        "rejected": rejected,
        "projected_bottom_area_ratio": round(projected_area_ratio, 6),
        "bottom_span_ratio": round(bottom_span_ratio, 6),
        "bottom_component_count": len(component_metrics),
        "continuous_base_component_count": len(continuous_base_components),
        "largest_component_projected_area_ratio": round(largest_component_area_ratio, 6),
        "largest_component_span_ratio": round(largest_component_span_ratio, 6),
        "bottom_band_height_ratio": 0.06,
        "horizontal_normal_threshold": 0.94,
        "projected_area_threshold": 0.30,
        "bottom_span_threshold": 0.55,
        "mesh_extents": [round(width, 6), round(depth, 6), round(height, 6)],
        "vertex_count": int(len(mesh.vertices)),
        "face_count": int(len(mesh.faces)),
    }
