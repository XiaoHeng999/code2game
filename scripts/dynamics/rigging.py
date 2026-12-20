"""Rest-pose templates in meters, +X forward, +Y left. Requires Blender."""
import math
import bpy
import numpy as np


def load_static(path, height, yaw):
    bpy.ops.object.select_all(action='DESELECT')
    bpy.ops.import_scene.gltf(filepath=str(path))
    imported = list(bpy.context.selected_objects)
    meshes = [o for o in imported if o.type == 'MESH']
    if not meshes or any(o.type == 'ARMATURE' for o in imported):
        raise ValueError("Rigging requires an unskinned GLB")
    for obj in imported:
        obj.select_set(obj in meshes)
        if obj in meshes:
            world = obj.matrix_world.copy()
            obj.parent = None
            obj.matrix_world = world
            obj.data = obj.data.copy()
    for obj in imported:
        if obj not in meshes:
            bpy.data.objects.remove(obj, do_unlink=True)
    bpy.context.view_layer.objects.active = meshes[0]
    if len(meshes) > 1:
        bpy.ops.object.join()
    obj = bpy.context.object
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    xyz = np.array([v.co[:] for v in obj.data.vertices])
    lo, hi = xyz.min(axis=0), xyz.max(axis=0)
    if not 0 < height < 100 or hi[2] <= lo[2]:
        raise ValueError("Invalid character height")
    xyz -= [(lo[0]+hi[0])/2, (lo[1]+hi[1])/2, lo[2]]
    xyz *= height / (hi[2]-lo[2])
    c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    xyz[:, :2] = xyz[:, :2] @ np.array([[c, s], [-s, c]])
    return obj, xyz


def quadruped(points, height):
    size = height / 2.05
    feet = points[points[:, 2] < .15 * size] / size
    back = points[(abs(points[:, 0] / size + .12) < .13) & (abs(points[:, 1]) < .10 * size)]
    seat = float(np.quantile(back[:, 2], .9)) / size if len(back) else 1.36
    bones = {
        'body': ((-.5,0,1.25),(.5,0,1.25),'root'),
        'neck': ((.45,0,1.30),(.80,0,1.80),'body'),
        'head': ((.80,0,1.80),(1.17,0,1.65),'neck'),
        'tail': ((-.85,0,1.35),(-1.12,0,.55),'body'),
        'saddle': ((-.12,0,seat),(-.12,0,seat+.15),'body')}
    for front, prefix in [(1,'fore'),(-1,'hind')]:
        for side, label in [(1,'L'),(-1,'R')]:
            region = feet[(feet[:, 0]*front > 0) & (feet[:, 1]*side > 0)]
            if len(region) < 3:
                raise ValueError("Need four distinct hoof regions. Check forward axis and pose")
            foot = np.median(region, axis=0)
            foot[2] = .10
            hip = foot + [-.03 if front == 1 else .08, 0, 1.12 if front == 1 else 1.17]
            knee = (hip + foot)/2 + [.13 if front == 1 else -.18, 0, 0]
            key = prefix + '_' + label
            bones[key+'_upper'] = (hip, knee, 'body')
            bones[key+'_lower'] = (knee, foot, key+'_upper')
            bones[key+'_hoof'] = (foot, foot + [.12,0,-.07], key+'_lower')
    return {k:(np.array(a)*size, np.array(b)*size, parent) for k,(a,b,parent) in bones.items()}


def humanoid(height, seat=None):
    riding = seat is not None
    size = height / (1.55 if riding else 1.8)
    offset = np.array(seat) - [0, 0, .72*size] if riding else np.zeros(3)
    z = .72 if riding else .94
    bones = {
        'pelvis': ((0,0,z),(0,0,z+.14),'saddle' if riding else 'root'),
        'spine': ((0,0,z+.14),(0,0,z+.51),'pelvis'),
        'head': ((0,0,z+.51),(0,0,z+.81),'spine')}
    for sign, side in [(1,'L'),(-1,'R')]:
        hip = (0, .13*sign, z)
        knee = (.36,.28*sign,.51) if riding else (.06,.13*sign,.51)
        ankle = (.41,.32*sign,.08) if riding else (0,.14*sign,.08)
        shoulder = (0,.2*sign,z+.44)
        elbow = (.12,.24*sign,z+.20) if riding else (0,.46*sign,z+.30)
        wrist = (.285,.15*sign,z+.13) if riding else (0,.72*sign,z+.16)
        bones['arm_'+side] = (shoulder, elbow, 'spine')
        bones['hand_'+side] = (elbow, wrist, 'arm_'+side)
        bones['thigh_'+side] = (hip, knee, 'pelvis')
        bones['shin_'+side] = (knee, ankle, 'thigh_'+side)
        bones['foot_'+side] = (ankle, np.array(ankle)+[.14,0,-.06], 'shin_'+side)
    return {'human_'+key:(np.array(a)*size+offset, np.array(b)*size+offset,
                          parent if parent in ('root','saddle') else 'human_'+parent)
            for key,(a,b,parent) in bones.items()}, offset


def bind(obj, xyz, rig, bones, height):
    obj.data.vertices.foreach_set("co", xyz.astype('f').ravel())
    obj.data.update()
    names = [k for k in bones if k != "saddle"]
    groups = [obj.vertex_groups.new(name=name) for name in names]
    for start in range(0, len(xyz), 8192):
        points = xyz[start:start+8192]
        distances = []
        for name in names:
            a, b, _ = bones[name]
            d = b-a
            t = np.clip(((points-a)*d).sum(1) / (d@d), 0, 1)
            distance = np.linalg.norm(points-a-t[:,None]*d, axis=1)
            if 'L' in name.split('_'):
                distance += 8*np.maximum(0, -points[:,1])
            if 'R' in name.split('_'):
                distance += 8*np.maximum(0, points[:,1])
            if name.startswith(('fore_', 'hind_')):
                distance += 5*np.maximum(0, points[:,2]-.56*height)
            distances.append(distance)
        table = np.stack(distances, axis=1)
        indices = table.argsort(axis=1)[:, :3]
        selected = np.take_along_axis(table, indices, axis=1)
        weights = np.exp(-(selected-selected[:, :1]) / (.031*height))
        weights[weights < .005] = 0
        weights /= weights.sum(axis=1, keepdims=True)
        for i, row in enumerate(indices):
            for k, weight in zip(row, weights[i]):
                if weight:
                    groups[k].add([start+i], float(weight), 'REPLACE')
    obj.modifiers.new("Skin", "ARMATURE").object = rig
    obj.parent = rig


def build(spec, paths):
    components = []
    bones = {"root": ((0,0,0),(0,0,.2),None)}
    for key in ('quadruped', 'human'):
        if key not in spec:
            continue
        part = spec[key]
        height = part["height"]
        obj, xyz = load_static(paths[part["asset"]], height, part.get("yaw", 0))
        if key == 'quadruped':
            subset = quadruped(xyz, height)
        else:
            subset, shift = humanoid(height, bones.get("saddle", [None])[0])
            xyz += shift
        bones.update(subset)
        components.append((obj, xyz, subset, height))
    if not components:
        raise ValueError("Missing character template")
    data = bpy.data.armatures.new('Skeleton')
    rig = bpy.data.objects.new(spec["id"], data)
    bpy.context.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    for name, (a,b,parent) in bones.items():
        bone = data.edit_bones.new(name)
        bone.head, bone.tail = a, b
        if parent:
            bone.parent = data.edit_bones[parent]
    bpy.ops.object.mode_set(mode='OBJECT')
    for obj, xyz, subset, height in components:
        bind(obj, xyz, rig, subset, height)
        if any(abs(sum(g.weight for g in v.groups)-1) > 1e-5 for v in obj.data.vertices):
            raise ValueError("Skin weights are not normalized")
    return rig
