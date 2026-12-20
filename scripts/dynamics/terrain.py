"""Seeded mountain valley with a longitudinal trail and a meandering river."""
import math
import random


class Valley:
    def __init__(self, size=96, cells=128, seed=7):
        if not 16 <= size <= 4096 or type(cells) is not int or not 32 <= cells <= 512:
            raise ValueError("Expected size 16..4096 m and 32..512 cells")
        self.size, self.cells = size, cells
        rng = random.Random(seed)
        self.phases = [rng.uniform(0, math.tau) for _ in range(10)]
        self.step = size/cells
        self.points = []
        self.faces = []
        self.colors = []
        for j in range(cells+1):
            for i in range(cells+1):
                x, y = i*self.step-size/2, j*self.step-size/2
                self.points.append((x,y,self._height(x,y)))
                if i and j:
                    k = len(self.points)-1
                    a,b,c,d = k-cells-2,k-cells-1,k,k-1
                    self.faces.extend([(a,b,c),(a,c,d)])
                    self.colors.extend([self._color(x-self.step*.5,y-self.step*.5,rng)]*2)

    def river(self, x):
        return self.size*(.17+.023*math.sin(13*x/self.size+self.phases[0]))

    def road(self, x):
        return .23*math.sin(.28*x)+.10*math.sin(.47*x)

    def _height(self, x, y):
        u,v = x/self.size,y/self.size
        wave = sum(math.sin((2**i)*9*u+self.phases[i])*math.cos((2**i)*12*v+self.phases[i+5])
                   / (2**i) for i in range(5))
        flank = max(0, (abs(v)-.19)/.31)**1.45
        ridge = self.size*(flank*(.16+.11*wave)+.012*wave)
        shore = min(1,abs(y-self.river(x))/(self.size*.075))
        ridge = (-.04*self.size)*(1-shore)+ridge*shore
        blend = min(1,max(0,(abs(y)-1.6)/max(1,self.size*.055)))
        return self.road(x)*(1-blend)+ridge*blend

    def _color(self,x,y,rng):
        h = self._height(x,y)/self.size
        base = (.43,.29,.15) if abs(y)<1.5 else (
            (.23,.22,.17) if h>.09 else (.21,.27,.065) if h>.025 else (.15,.23,.055))
        tint = .96+rng.random()*.08
        return tuple(v*tint for v in base)+(1,)

    def sample(self,x,y):
        """Use the actual triangle split, including at the far boundary."""
        u,v = (x+self.size/2)/self.step, (y+self.size/2)/self.step
        if not (0 <= u <= self.cells and 0 <= v <= self.cells):
            raise ValueError(f"Point outside terrain: {x}, {y}")
        i,j = min(int(u),self.cells-1),min(int(v),self.cells-1)
        s,t = u-i,v-j
        k = j*(self.cells+1)+i
        a,b,c,d = (self.points[k+offset][2] for offset in (0,1,self.cells+2,self.cells+1))
        return a+(b-a)*s+(c-b)*t if s>=t else a+(c-d)*s+(d-a)*t

    def build(self):
        import bpy
        mesh = bpy.data.meshes.new("Valley")
        mesh.from_pydata(self.points, [], self.faces)
        mesh.update()
        colors = mesh.color_attributes.new(name="TerrainTint",type="BYTE_COLOR",domain="CORNER")
        for face, color in zip(mesh.polygons,self.colors):
            face.use_smooth = True
            for index in face.loop_indices:
                colors.data[index].color = color
        mat = bpy.data.materials.new("Grass, rock and trail")
        mat.use_nodes = True
        nodes = mat.node_tree.nodes
        vertex_color = nodes.new('ShaderNodeVertexColor')
        vertex_color.layer_name = colors.name
        mat.node_tree.links.new(vertex_color.outputs["Color"], nodes['Principled BSDF'].inputs['Base Color'])
        mesh.materials.append(mat)
        obj = bpy.data.objects.new("Valley",mesh)
        bpy.context.collection.objects.link(obj)
        obj.modifiers.new("Ground contact","COLLISION")
        water = bpy.data.meshes.new("River")
        vertices = []
        for i in range(self.cells+1):
            x = self.step*i-self.size/2
            for sign in (-1,1):
                vertices.append((x,self.river(x)+sign*self.size*.068,-self.size*.021))
        water.from_pydata(vertices,[],[(i,i+2,i+3,i+1) for i in range(0,self.cells*2,2)])
        surface = bpy.data.materials.new("Water")
        surface.use_nodes = True
        shader = surface.node_tree.nodes['Principled BSDF']
        shader.inputs['Base Color'].default_value = (.03,.22,.27,1)
        shader.inputs['Roughness'].default_value = .17
        water.materials.append(surface)
        river = bpy.data.objects.new("River",water)
        bpy.context.collection.objects.link(river)
        return [obj,river]
