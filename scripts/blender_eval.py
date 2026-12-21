"""Measure evaluated Blender geometry in a background process without saving scenes."""
import json
import math
from pathlib import Path
import sys
from collections import Counter

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

scene = bpy.context.scene


def bridge(root, job):
    report = json.loads((root / "asset_placement/asset_placement_report.json").read_text())
    chest, = [p for p in report["placements"] if p["element_type"] == "objective_object"]
    lo, hi = Vector(chest["bbox_min"]), Vector(chest["bbox_max"])
    graph = bpy.context.evaluated_depsgraph_get()
    result = {}
    for variant in ("baseline", "explicit"):
        path = json.loads((job / (variant + ".json")).read_text())
        points = [Vector(b["character_position"]) for b in path["beats"]]
        samples = [points[0]]
        for a, b in zip(points, points[1:]):
            n = max(1, math.ceil((a-b).length/.1))
            samples.extend(a.lerp(b, i/n) for i in range(1,n+1))
        hits = Counter()
        for point in samples:
            hit, xyz, normal, _, obj, _ = scene.ray_cast(graph, point + Vector((0,0,1)), (0,0,-1), distance=2)
            if not hit:
                hits["no_hit"] += 1
            elif obj.name.startswith(("Terrain / continuous river valley", "Bridge_Bluestone_Paving")) and normal.z > .7:
                hits["ground"] += 1
            else:
                hits[obj.name] += 1
        p = points[-1]
        gap = math.hypot(*(max(lo[i]-p[i], p[i]-hi[i], 0) for i in (0,1)))
        eye = p + Vector((0,0,1.55))
        delta = (lo+hi)*.5-eye
        hit, _, _, _, obj, _ = scene.ray_cast(graph, eye, delta.normalized(), distance=delta.length)
        event = path["event_track"][-1]
        checks = path["route_validation"]
        result[variant] = {
            "event":event["event_type"], "target":event["placement_id"],
            "seconds":path["target_duration_seconds"], "samples":len(samples),
            "first_hits":dict(hits), "gap_to_box_xy_m":round(gap,4),
            "inside_box_xy":all(lo[i] <= p[i] <= hi[i] for i in (0,1)),
            "eye_ray_first_hit":obj.name if hit else None,
            "eye_ray_hits_chest":bool(hit and obj.name in chest["instance_objects"]),
            "timing_ok":checks["strictly_increasing_frames"] and checks["speed_budget_respected"]
                        and checks["turn_rate_budget_respected"] and checks["fixed_anchor_mutation_count"] == 0,
            "interaction_planned":event["placement_id"] == chest["placement_id"] and event["event_type"] == "interact"
        }
    return result


def ride(root, job):
    report = json.loads((root / "report.json").read_text())
    actor, = report["actors"]
    rig = bpy.data.objects[actor["id"]]
    horse, = [o for o in rig.children if o.type == "MESH" and o.vertex_groups.get("fore_L_hoof")]
    graph = bpy.context.evaluated_depsgraph_get()
    terrain = BVHTree.FromObject(bpy.data.objects["Valley"], graph)
    names = ("fore_L", "fore_R", "hind_L", "hind_R")
    # Fixed clusters of sole vertices in the rest pose, independent of bone positions.
    rest = np.array([v.co[:] for v in horse.data.vertices])
    subsets = []
    for name in names:
        select = ((rest[:,0]>0) == name.startswith("fore")) & ((rest[:,1]>0) == name.endswith("L"))
        subsets.append(np.where(select & (rest[:,2] <= rest[select,2].min()+.03))[0])
    offsets = [0,.5,.5,0]
    data = np.empty(rest.shape, dtype="f")
    previous = {}
    contact, swing, drift = [], [], []
    for frame in range(scene.frame_start,scene.frame_end+1):
        scene.frame_set(frame)
        obj = horse.evaluated_get(graph)
        obj.data.vertices.foreach_get("co",data.ravel())
        world = np.array(obj.matrix_world)
        for i, indices in enumerate(subsets):
            pts = data[indices] @ world[:3,:3].T + world[:3,3]
            x,y,z = pts[pts[:,2].argmin()]
            ground, _, _, _ = terrain.ray_cast((x,y,z+3),(0,0,-1),6)
            clearance = z-ground.z
            phase = ((frame-1)/actor["cycle_frames"] + offsets[i]) % 1
            if phase < .44:  # trot stance fraction in motion.GAITS
                contact.append(clearance)
                center = pts[:,:2].mean(0)
                if i in previous:
                    drift.append(float(np.linalg.norm(center-previous[i])))
                previous[i] = center
            else:
                swing.append(clearance)
                previous.pop(i,None)
    return {"frames":scene.frame_end, "sole_cluster_sizes":[len(s) for s in subsets],
            "stance_samples":len(contact), "swing_samples":len(swing),
            "stance_gap_cm_p05_p50_p95":(np.percentile(contact,[5,50,95])*100).round(3).tolist(),
            "stance_within_3cm":int((np.abs(contact)<=.03).sum()),
            "stance_xy_drift_cm_per_frame_p95":round(float(np.percentile(drift,95))*100,3),
            "worst_penetration_cm":round(max(0,-min(contact+swing))*100,3),
            "swing_peak_cm":round(max(swing)*100,3), "ik_target_error_m":actor["max_ik_target_error_m"]}


if __name__ == "__main__":
    mode, root, job = sys.argv[-3:]
    metrics = {"bridge":bridge,"ride":ride}[mode](Path(root),Path(job))
    (Path(job)/"geometry.json").write_text(json.dumps(metrics,indent=2,allow_nan=False))
