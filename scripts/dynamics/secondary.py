"""Position-based cloth and reins baked to mesh shape keys in world space."""
import math
import bpy
from mathutils import Vector


class Sheet:
    def __init__(self, name, rows, columns, coords, color, pins):
        self.p = coords
        self.old = [p.copy() for p in coords]
        self.pins = pins
        self.links = []
        faces = []
        for j in range(rows):
            for i in range(columns):
                k = j*columns+i
                if j and i:
                    faces.append((k-columns-1,k-columns,k,k-1))
                for dx,dy,stiffness in [(1,0,1),(0,1,1),(1,1,.8),(-1,1,.8),(2,0,.22),(0,2,.22)]:
                    if 0 <= i+dx < columns and j+dy < rows:
                        other = k+dx+dy*columns
                        self.links.append((k,other,(coords[k]-coords[other]).length,stiffness))
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(coords,[],faces)
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        mat.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (*color,1)
        mesh.materials.append(mat)
        self.obj = bpy.data.objects.new(name,mesh)
        bpy.context.collection.objects.link(self.obj)
        self.obj.shape_key_add(name="Basis")
        self.obj.modifiers.new("Thickness","SOLIDIFY").thickness = .006

    def step(self, dt, acceleration, ground, project):
        targets = self.pins()
        for i, point in enumerate(self.p):
            self.old[i], self.p[i] = point, point+(point-self.old[i])*.967+acceleration*dt**2
        for _ in range(9):
            for i, target in targets.items():
                self.p[i] = target.copy()
            for a,b,rest,strength in self.links:
                delta = self.p[b]-self.p[a]
                factor = 1 if a in targets or b in targets else .5
                shift = delta*(strength*factor*(1-rest/max(delta.length,1e-8)))
                if a not in targets:
                    self.p[a] += shift
                if b not in targets:
                    self.p[b] -= shift
            for i,p in enumerate(self.p):
                if i not in targets:
                    project(p)
                    p.z = max(p.z,ground(p.x,p.y)+.012)

    def bake(self, frame):
        shape = self.obj.shape_key_add(name=f"Frame{frame}",from_mix=False)
        for v, point in zip(shape.data,self.p):
            v.co = point
        for offset in (-1,0,1):
            shape.value = float(offset==0)
            shape.keyframe_insert("value", frame=frame+offset)


def simulate(rig, scene, ground, height, effects):
    scale = height/2.05
    def joint(name):
        return rig.matrix_world @ rig.pose.bones[name].tail

    def rein_pins(side, sign):
        hand = joint("human_hand_"+side)
        bridle = joint("head")+Vector((0,sign*.16,-.055))*scale
        return {0:hand, 1:hand+Vector((0,0,.017))*scale,
                24:bridle, 25:bridle+Vector((0,0,.017))*scale}

    def shoulders():
        return {i:joint('human_spine')+Vector((-.155,(i-3)*.068,0))*scale for i in range(7)}

    sheets = []
    scene.frame_set(1)
    if "reins" in effects:
        for side, sign in [('L',1),('R',-1)]:
            def pins(side=side, sign=sign):
                return rein_pins(side,sign)
            ends = pins()
            coords = [ends[k].lerp(ends[k+24],i/12)-Vector((0,0,.12*math.sin(math.pi*i/12)))*scale
                      for i in range(13) for k in (0,1)]
            sheets.append(Sheet("Rein_"+side,13,2,coords,(.08,.03,.01),pins))
    if "cape" in effects:
        row = shoulders()
        coords = [row[i]+Vector((-.064*j,.005*j*(i-3),-.055*j))*scale for j in range(10) for i in range(7)]
        sheets.append(Sheet("Cape",10,7,coords,(.32,.028,.016),shoulders))
    for frame in range(1,scene.frame_end+1):
        scene.frame_set(frame)
        center = rig.matrix_world @ rig.pose.bones['body'].head
        radii = Vector((.75,.38,.40))*scale
        def project(point):
            local = Vector([d/r for d,r in zip(point-center,radii)])
            if 1e-7 < local.length < 1:
                point.xyz = center+local.normalized()*radii
        for sheet in sheets:
            wind = -6 if sheet.obj.name.startswith("Cape") else 0
            sheet.step(1/scene.render.fps,Vector((wind,.6*math.sin(frame*.2),-9.81)),ground,project)
            sheet.bake(frame)
    return [sheet.obj for sheet in sheets]
