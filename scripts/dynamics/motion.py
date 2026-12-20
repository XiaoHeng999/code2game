"""Procedural locomotion and rotation retargeting for Blender armatures."""
import math
import bpy
from mathutils import Vector, Matrix, Quaternion

# Cycle duration in seconds, travel in body heights, lift, stance fraction.
GAITS = {"idle": (2, 0, 0, 1), "walk": (1.35, .64, .046, .62),
         "trot": (.82, .97, .073, .44), "gallop": (.64, 1.34, .11, .29)}
PHASES = {"idle": (0,0,0,0), "walk": (0,.5,.75,.25),
          "trot": (0,.5,.5,0), "gallop": (0,.12,.5,.62)}


def solve(a, goal, length1, length2, pole):
    direction = (goal-a).normalized()
    distance = max(abs(length1-length2)+1e-6, min((goal-a).length, length1+length2-1e-6))
    along = (length1**2-length2**2+distance**2)/(2*distance)
    bend = (pole-direction*pole.dot(direction)).normalized()
    joint = a + direction*along + bend*math.sqrt(max(0, length1**2-along**2))
    return joint, a+direction*distance


def place(pose, a, b):
    rest = pose.bone
    rotation = (rest.tail_local-rest.head_local).rotation_difference(b-a)
    pose.matrix = Matrix.Translation(a) @ rotation.to_matrix().to_4x4() @ rest.matrix_local.to_quaternion().to_matrix().to_4x4()
    bpy.context.view_layer.update()


def keys(rig, frame, previous):
    for p in rig.pose.bones:
        if p.name in previous and previous[p.name].dot(p.rotation_quaternion) < 0:
            p.rotation_quaternion.negate()
        previous[p.name] = p.rotation_quaternion.copy()
        for key in ("location", "rotation_quaternion"):
            p.keyframe_insert(key, frame=frame, group=p.name)


def start_action(rig, name):
    action = bpy.data.actions.new(name)
    action.use_fake_user = True
    rig.animation_data_create()
    rig.animation_data.action = action
    for p in rig.pose.bones:
        p.rotation_mode = 'QUATERNION'
        p.matrix_basis = Matrix.Identity(4)
    return action


def gait(rig, spec, scene, ground=lambda x,y: 0):
    gait_name = spec.get("gait", "walk")
    period, travel, lift, stance = GAITS[gait_name]
    mounted = "quadruped" in spec
    height = spec["quadruped" if mounted else "human"]["height"]
    cycle = round(period*scene.render.fps)
    distance = travel*height
    origin = Vector(spec.get("position", [0,0,0]))
    pose = rig.pose.bones
    action = start_action(rig, rig.name+"_"+gait_name)
    if mounted:
        chains = [(leg+"_upper",leg+"_lower",leg+"_hoof",1 if leg.startswith("fore") else -1)
                  for leg in ("fore_L","fore_R","hind_L","hind_R")]
    else:
        chains = [("human_thigh_"+s,"human_shin_"+s,"human_foot_"+s,1) for s in "LR"]
    previous = {}
    max_error = 0
    for frame in range(1, scene.frame_end+1):
        scene.frame_set(frame)
        phase = (frame-1)/cycle
        theta = math.tau*phase
        x = origin.x + phase*distance
        base = ground(x, origin.y)
        # The root stays in rig space. Move the armature object along the route.
        rig.location = (x, origin.y, base+origin.z)
        rig.keyframe_insert("location",frame=frame)
        for p in pose:
            p.matrix_basis = Matrix.Identity(4)
        bob = (.002 if not distance else .009) * height * (math.sin(2*theta)-1)
        pose["body" if mounted else "human_pelvis"].location = Vector((0,0,bob)) if mounted else Vector((0,bob,0))
        if mounted:
            pose["neck"].rotation_quaternion = Quaternion((1,0,0), .038*math.sin(2*theta))
            pose["tail"].rotation_quaternion = Quaternion((0,0,1), .13*math.sin(theta))
            if "human_spine" in pose:
                pose["human_spine"].rotation_quaternion = Quaternion((0,0,1), .055*math.sin(2*theta+.4))
        else:
            for s,sign in zip("LR", (1,-1)):
                pose["human_arm_"+s].rotation_quaternion = Quaternion((0,0,1), .33*math.cos(theta)*sign if distance else 0)
        bpy.context.view_layer.update()
        targets = []
        drop = 0
        for i,(upper,lower,end,sign) in enumerate(chains):
            t = (phase+PHASES[gait_name][i]) % 1
            swing = max(0,t-stance)/max(1-stance,1e-6)
            foot = pose[end].bone.head_local.copy()
            # During stance the root's forward displacement cancels leg travel.
            foot.x += distance*(stance/2-t+swing*swing*(3-2*swing))
            foot.z += height*lift*math.sin(math.pi*swing)**2
            foot.z += ground(x+foot.x,origin.y+foot.y)-base
            hip = pose[upper].head.copy()
            delta = hip-foot
            reach = pose[upper].bone.length+pose[lower].bone.length-.001
            drop = max(drop, delta.z-math.sqrt(max(0,reach**2-delta.x**2-delta.y**2)))
            targets.append(foot)
        if drop > 0:
            torso = pose["body" if mounted else "human_pelvis"]
            torso.matrix = Matrix.Translation((0,0,-drop)) @ torso.matrix
            bpy.context.view_layer.update()
        for (upper,lower,end,sign),foot in zip(chains,targets):
            hip = pose[upper].head.copy()
            knee, ankle = solve(hip,foot,pose[upper].bone.length,pose[lower].bone.length,Vector((sign,0,0)))
            max_error = max(max_error, (ankle-foot).length)
            place(pose[upper],hip,knee)
            place(pose[lower],knee,ankle)
            place(pose[end],ankle,ankle+pose[end].bone.tail_local-pose[end].bone.head_local)
        keys(rig,frame,previous)
    return {"action":action.name,"cycle_frames":cycle,"travel_m":distance*(scene.frame_end-1)/cycle,
            "max_ik_target_error_m":max_error}


def retarget(rig, source, mapping, scene):
    """Transfer local rotation deltas between named bones in aligned rest frames."""
    before = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=str(source), use_anim=True)
    imported = set(bpy.data.objects)-before
    src, = [o for o in imported if o.type=='ARMATURE']
    if not src.animation_data or not src.animation_data.action:
        raise ValueError("No FBX action")
    pairs = []
    for target, name in mapping.items():
        a, b = src.pose.bones[name], rig.pose.bones[target]
        basis = b.bone.matrix_local.to_quaternion().inverted() @ a.bone.matrix_local.to_quaternion()
        pairs.append((a,b,basis))
    if not pairs:
        raise ValueError("Retargeting needs a target-to-source bone map")
    start,end = src.animation_data.action.frame_range
    action = start_action(rig,rig.name+"_"+source.stem)
    previous = {}
    for frame in range(1,scene.frame_end+1):
        sample = start + (frame-1) % max(end-start,1)
        scene.frame_set(int(sample),subframe=sample-int(sample))
        for a,b,basis in pairs:
            b.rotation_quaternion = basis @ a.matrix_basis.to_quaternion() @ basis.inverted()
        keys(rig,frame,previous)
    for obj in imported:
        bpy.data.objects.remove(obj,do_unlink=True)
    return {"action":action.name, "mapped_bones":len(pairs)}
