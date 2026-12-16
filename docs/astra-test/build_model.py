"""Blender 5.x: blender -b -P build_model.py. All construction distances in mm.
The main scene and GLB have full-height walls. The two illustrations use temporary
section cuts, including a measured plan cut through all four windows.
"""
import bpy
import json
import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
plan = json.loads((ROOT / "astra_model.json").read_text(encoding="utf8"))
X, Y = (plan["overall_mm"][k] for k in ("width", "depth"))
Z = plan["wall_height_mm"]
walls = {w["id"]: w for w in plan["walls"]}
holes = {k: sorted((o for o in plan["openings"] if o["wall"] == k),
                   key=lambda o: o["offset_mm"]) for k in walls}
dims = plan["dimension_strings_mm"]
assert X == sum(dims["top"]) == sum(dims["bottom"]) == dims["top_total"]
assert Y == sum(dims["left"]) == dims["left_total"]
assert sum(r["width_mm"]*r["depth_mm"] for r in plan["rooms"]) == X*Y
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.name = "Astra | 兩房兩廳"
sc.unit_settings.system = 'METRIC'
sc.unit_settings.length_unit = 'MILLIMETERS'
sc.unit_settings.scale_length = 1
bpy.context.preferences.filepaths.save_version = 0
sc["source"] = plan["source"]
sc["axes_mm"] = "9600 x 8400"
bpy.data.texts.load(str(ROOT/"astra_model.json")).use_module = False

def collection(name):
    c = bpy.data.collections.new(name)
    sc.collection.children.link(c)
    return c

slabs = collection("01  Floor slabs")
surfaces = collection("02  Planks and tile")
shell = collection("03  Exterior walls")
inner = collection("04  Partitions")
trim = collection("05  Skirtings")
doors = collection("06  Swing doors")
sash = collection("07  Windows and sliders")
labels = collection("08  Room names")
rig = collection("09  Lighting and cameras")
drawing = collection("10  Plan annotations")
rng = random.Random(143)

def material(name, hexc, rough=.66, metal=0, alpha=1, factor=1):
    rgb = [min(1, (int(hexc[i:i+2],16)/255)**2.2*factor) for i in (0,2,4)]
    m = bpy.data.materials.new(name)
    m.diffuse_color = (*rgb,alpha)
    if not m.node_tree: m.use_nodes = True
    p = m.node_tree.nodes.get('Principled BSDF')
    for k,v in [('Base Color',(*rgb,1)),('Roughness',rough),('Metallic',metal),('Alpha',alpha)]:
        p.inputs[k].default_value = v
    if alpha<1:
        m.surface_render_method='BLENDED'
        m.use_transparency_overlap=False
    return m

plaster = material("Chalk plaster","F5F2E9")
facade = material("Warm ivory render","EAE7DC")
cap = material("Graphite | wall heads","37474D")
plinth = material("Basalt | slab edge","3E5057")
casing = material("Door linings | maple","B9926F")
oak = material("Door leaf | walnut","AD7450")
panel = material("Door panel | smoked oak","BC8762")
brass = material("Satin brass","D1A05B",.28,.68)
metal = material("Anodized aluminium","375359",.35,.38)
track = material("Brushed nickel","95A5A5",.32,.5)
glass = material("Glass | pale blue","83C7D1",.18,0,.29)
frost = material("Glass | obscured","BADADC",.37,0,.76)
ink = material("Lettering | midnight","152E35",.92)
paper = material("Studio | pearl","F8F9F8")
backdrop = paper.node_tree.nodes.get('Principled BSDF')
backdrop.inputs['Emission Color'].default_value=(.95,.98,1,1)
backdrop.inputs['Emission Strength'].default_value=.68
line = material("Dimension lines","52676C")
# Each batch is one editable mesh, with independent closed solids for its parts.
# Coordinates run along a wall and perpendicular to it (south or east).
batches = []
faces = [(0,3,2,1),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)]

class Parts:
    def __init__(self,group,name,wall=None,bevel=0):
        self.name,self.group,self.wall,self.bevel=name,group,wall,bevel
        self.origin = (0,0)
        self.vert = False
        if wall:
            w=walls[wall]
            self.origin=w['start_mm']
            self.vert=w['end_mm'][0]==self.origin[0]
        self.boxes=[]
        self.obj=None
        batches.append(self)

    def add(self,a,b,c,d,z,h,mat,head=None):
        assert a<b and c<d and z<h, (self.name,a,b,c,d,z,h)
        self.boxes.append((a,b,c,d,z,h,mat,head))

    def mesh(self,cut):
        verts,polys,mats,ids=[],[],[],[]
        for a,b,c,d,z,h,mat,head in self.boxes:
            h=min(h,cut)
            if h<=z: continue
            if self.vert: a,b,c,d=c,d,a,b
            # Local y is reversed, keeping bottom corners counterclockwise from above.
            i=len(verts)
            verts.extend((u*.001,-v*.001,t*.001) for t in (z,h)
                         for u,v in ((a,d),(b,d),(b,c),(a,c)))
            for j,face in enumerate(faces):
                polys.append(tuple(i+q for q in face))
                m=head if head and j==1 and h==cut else mat
                if m not in mats: mats.append(m)
                ids.append(mats.index(m))
        if not verts: return None
        me=bpy.data.meshes.new(self.name)
        me.from_pydata(verts,[],polys)
        for m in mats: me.materials.append(m)
        me.polygons.foreach_set('material_index',ids)
        me.update()
        return me

    def build(self):
        me=self.mesh(Z)
        if me is None: return
        self.obj=o=bpy.data.objects.new(self.name,me)
        self.group.objects.link(o)
        o.location=(self.origin[0]/1000,(Y-self.origin[1])/1000,0)
        if self.wall: o['wall_id']=self.wall
        if self.bevel:
            mod=o.modifiers.new("Edge radius",'BEVEL')
            mod.width=self.bevel/1000
            mod.segments=2
            mod.harden_normals=True
            o.modifiers.new("Face normals",'WEIGHTED_NORMAL')

# Structural substrate and separate 40 mm room assemblies. The top 8 mm are
# modular finishes. A tinted bedding layer shows through narrow recessed joints.
Parts(slabs,"Foundation",bevel=3).add(-100,X+100,-100,Y+100,-180,-40,plinth)
finishes=[
    ("D8B386",180,1450),("90B8B5",300,300),("E4C598",180,1450),
    ("BCA990",600,600),("E1C399",180,1650),("ECD1AA",180,1650),
    ("C2CEC9",600,600),("9AAFB5",300,600)]
for r,(color,pitch,length) in zip(plan['rooms'],finishes):
    x,y=r["polygon_mm"][0]
    x1,y1=r["polygon_mm"][2]
    assert (x1-x,y1-y)==(r["width_mm"],r["depth_mm"])
    title=r["name"]+" | "+r["finish"]
    wood=pitch==180
    bed=material(title+" bedding",color,factor=.66 if wood else .56)
    Parts(slabs,title+" slab").add(x,x1,y,y1,-40,-8,bed)
    tile=Parts(surfaces,title)
    colors=[material(title+" %02d"%i,color,.6,0,1,f) for i,f in enumerate(
        [.919,.96,1,1.035,1.078] if wood else [.959,.978,1,1.02,1.04])]
    gap=.65 if wood else 1.6
    for row,v in enumerate(range(y,y1,pitch)):
        start=x-(row%3)*(length//3) if wood else x
        for u in range(start,x1,length):
            a,b=max(x,u),min(x1,u+length)
            if b-a>2*gap:
                tile.add(a+gap,b-gap,v+gap,min(y1,v+pitch)-gap,-8,0,rng.choice(colors))

# Stop at adjoining faces. Continuous horizontal exterior walls own the corners.
bounds={"N":(-100,X+100),"S":(-100,X+100),"E":(100,Y-100),"W":(100,Y-100),
        "B":(100,X-100),"H":(100,X-100),"P1":(100,3540),"P2":(100,3540),
        "K":(60,3500),"F1":(100,1860),"F2":(60,1740)}
# Interrupt the skirting at T junctions and omit outward faces.
stops={("N",1):[(3540,3660),(5340,5460)], ("H",-1):[(3540,3660),(5340,5460)],
       ("H",1):[(1740,1860),(7140,7260)], ("B",-1):[(7140,7260)],
       ("W",1):[(3540,3660),(5340,5460),(7100,7300)],("E",-1):[(3540,3660),(7100,7300)]}
for k,w in walls.items():
    t=w["thickness_mm"]/2
    side=facade if t==100 else plaster
    body=Parts(shell if t==100 else inner,k+" | "+w['type'],k)
    base=Parts(trim,k+" | skirting",k,1)
    def pier(a,b):
        if b<=a: return
        body.add(a,b,-t,t,0,Z,side,cap)
        for sign in {"N":[1],"W":[1],"S":[-1],"E":[-1]}.get(k,[-1,1]):
            p=a
            for l,r in stops.get((k,sign),[])+[(b,b)]:
                if min(l,b)>p:
                    base.add(p,min(l,b),*sorted((sign*t,sign*(t+13))),0,78,plaster)
                p=max(p,r)
    cursor,last=bounds[k]
    for op in holes[k]:
        a=op["offset_mm"]
        b=a+op["width_mm"]
        sill=op["sill_mm"]
        head=sill+op["height_mm"]
        assert cursor<=a<b<=last and 0<=sill<head<=Z
        pier(cursor,a)
        if sill:
            body.add(a,b,-t,t,0,sill,side,cap)
            base.add(a,b,t,t+13,0,78,plaster)
            if k=="B": base.add(a,b,-t-13,-t,0,78,plaster)
        if head<Z: body.add(a,b,-t,t,head,Z,side,cap)
        cursor=b
    pier(cursor,last)

def surround(parts,a,b,z,h,depth,bar,m,bottom=True):
    parts.add(a,a+bar,-depth,depth,z,h,m)
    parts.add(b-bar,b,-depth,depth,z,h,m)
    parts.add(a+bar,b-bar,-depth,depth,h-bar,h,m)
    if bottom: parts.add(a+bar,b-bar,-depth,depth,z,z+bar,m)

for op in plan["openings"]:
    k=op["wall"]
    title=op["id"]+" | "+op["room"]
    kind=op["type"]
    a=op["offset_mm"]
    b=a+op["width_mm"]
    t=walls[k]["thickness_mm"]/2
    z=op["sill_mm"]
    h=z+op["height_mm"]
    if kind=="passage": continue
    if kind=="door":
        jamb=Parts(doors,title+" lining",k,1.5)
        surround(jamb,a,b,0,h,t+6,35,casing,False)
        # Door open 90 degrees, at the indicated jamb, on the room side.
        s=1 if op["swing"]=="+x" else -1
        hinge=a+56 if op["hinge"]=="start" else b-56
        reach=t+b-a-82
        leaf=Parts(doors,title+" open leaf",k,2)
        def leaf_box(u,v,l,r,lo,hi,m):
            leaf.add(hinge+u,hinge+v,*sorted((l*s,r*s)),lo,hi,m)
        leaf_box(-19,19,t,reach,8,h-42,oak)
        for sign in [-1,1]:
            leaf_box(*sorted((19*sign,23*sign)),t+80,reach-80,125,h-145,panel)
            leaf_box(*sorted((23*sign,36*sign)),reach-126,reach-74,966,1034,brass)
            leaf_box(*sorted((36*sign,82*sign)),reach-109,reach-91,991,1009,brass)
            leaf_box(*sorted((70*sign,86*sign)),reach-220,reach-91,989,1011,brass)
        continue
    slide=kind=="sliding_door"
    frame=Parts(sash,title+" casing",k,1)
    surround(frame,a,b,z,h,55 if slide else 48,34,metal,not slide)
    if slide: frame.add(a+34,b-34,-55,55,0,12,track)
    else: frame.add(a-28,b+28,-t-26,t+26,z-21,z,track)
    panels=Parts(sash,title+" profiles",k,1.2)
    panes=Parts(sash,title+" glazing",k)
    n=1 if b-a<900 else 2
    for i in range(n):
        u=a+34+(b-a-68)*i/n
        v=a+34+(b-a-68)*(i+1)/n
        if slide:
            if i==0: v+=18
            else: u-=18
        off=(i*2-1)*23 if slide else 0
        low=z+(12 if slide else 34)
        high=h-34
        bar=40 if slide else 23
        for l,r in [(u,u+bar),(v-bar,v)]:
            panels.add(l,r,off-19,off+19,low,high,metal)
        for bot,top in [(low,low+bar),(high-bar,high)]:
            panels.add(u+bar,v-bar,off-19,off+19,bot,top,metal)
        panes.add(u+bar,v-bar,off-4,off+4,low+bar,high-bar,frost if op['id']=='W2' else glass)
        if slide:
            mid=u+bar/2 if i==0 else v-bar/2
            side=-1 if i==0 else 1
            panels.add(mid-8,mid+8,*sorted((off+side*19,off+side*48)),880,1160,brass)

for g in batches: g.build()

# Use a Traditional Chinese face, embedded in the .blend for offline editing.
candidates=[ROOT/'NotoSansTC-Regular.ttf', Path('/System/Library/Fonts/STHeiti Medium.ttc'),
            Path('/System/Library/Fonts/STHeiti Light.ttc'),Path('C:/Windows/Fonts/msjh.ttc'),
            Path('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc')]
font=bpy.data.fonts.load(str(next(f for f in candidates if f.exists())))
font.pack()

def text_at(group,body,x,y,z,size,m,angle=0):
    data=bpy.data.curves.new(body,"FONT")
    data.body=body
    data.font=font
    data.align_x='CENTER'
    data.align_y='CENTER'
    data.size=size/1000
    data.space_character=1.06
    data.resolution_u=6
    data.materials.append(m)
    obj=bpy.data.objects.new(body,data)
    group.objects.link(obj)
    obj.location=(x/1000,(Y-y)/1000,z/1000)
    obj.rotation_euler.z=angle
    obj.visible_shadow=False
    return obj

for r in plan["rooms"]:
    obj=text_at(labels,r["name"],*r['label_mm'],3,350,ink)
    obj.data.extrude=.0004
    obj["nominal_mm"]="%d × %d"%(r["width_mm"],r["depth_mm"])
bpy.context.view_layer.update()
assert all(o.dimensions.x>.2 for o in labels.objects)

def camera(name,x,y,z,scale,az=0,elevation=90):
    ca=bpy.data.cameras.new(name)
    ca.type='ORTHO'
    ca.ortho_scale=scale
    cam=bpy.data.objects.new(name,ca)
    rig.objects.link(cam)
    a,e=map(math.radians,(az,elevation))
    cam.rotation_euler=(math.pi/2-e,0,a)
    cam.location=(x+25*math.cos(e)*math.sin(a),y-25*math.cos(e)*math.cos(a),z+25*math.sin(e))
    return cam

overview=camera("01 | Overview",4.8,4.2,1.22,19.9,23,60)
top=camera("02 | Plan",4.38,4.54,0,11.96)
sc.camera=overview

def light(name,kind,loc,energy,size,color):
    data=bpy.data.lights.new(name,kind)
    data.energy=energy
    data.color=color
    if kind=='AREA':
        data.shape='DISK'
        data.size=size
    else: data.angle=math.radians(size)
    ob=bpy.data.objects.new(name,data)
    rig.objects.link(ob)
    ob.location=loc
    return ob

sun=light('December sun','SUN',(0,0,10),1.55,14,(1,.922,.83))
sun.rotation_euler=(math.radians(16),math.radians(-23),0)
light('Skylight','AREA',(4,5,9),950,8,(.92,.955,1))
sc.world=bpy.data.worlds.new('Porcelain')
sc.world.color=(.72,.77,.81)
sc.render.engine='BLENDER_EEVEE'
sc.eevee.taa_render_samples=64
sc.eevee.use_raytracing=True
sc.eevee.use_fast_gi=True
sc.eevee.fast_gi_method='AMBIENT_OCCLUSION_ONLY'
sc.eevee.fast_gi_distance=1.2
sc.render.resolution_percentage=100
sc.render.resolution_x=1600
sc.render.resolution_y=1000
sc.render.image_settings.file_format='PNG'
sc.render.image_settings.color_mode='RGB'
sc.render.filepath="//overview.png"
sc.view_settings.view_transform='AgX'
sc.view_settings.look='AgX - Medium High Contrast'

# Keep the default workspace immediately navigable in solid material colours.
for screen in bpy.data.screens:
    for area in screen.areas:
        if area.type=='VIEW_3D':
            sp=area.spaces.active
            sp.overlay.show_overlays=False
            sp.shading.color_type='MATERIAL'
            sp.shading.show_cavity=True
            sp.shading.cavity_type='BOTH'
            sp.region_3d.view_location=(4.8,4.2,1.2)
            sp.region_3d.view_distance=14
            sp.region_3d.view_rotation=overview.rotation_euler.to_quaternion()
            sp.region_3d.view_perspective='ORTHO'

# Make temporary mesh copies of editable fonts for a portable GLB.
bpy.context.view_layer.update()
deps=bpy.context.evaluated_depsgraph_get()
copies=[]
for ob in list(labels.objects):
    mesh=bpy.data.meshes.new_from_object(ob.evaluated_get(deps))
    dup=bpy.data.objects.new("Label | "+ob.name,mesh)
    labels.objects.link(dup)
    dup.matrix_world=ob.matrix_world
    copies.append(dup)
for o in sc.objects: o.select_set(o.type=='MESH')
assert 'FINISHED' in bpy.ops.export_scene.gltf(filepath=str(ROOT/'astra_model.glb'),
    export_format='GLB',use_selection=True,export_animations=False,
    export_extras=True,export_apply=True)
for dup in copies:
    me=dup.data
    bpy.data.objects.remove(dup,do_unlink=True)
    bpy.data.meshes.remove(me)
bpy.ops.object.select_all(action='DESELECT')
assert 'FINISHED' in bpy.ops.wm.save_as_mainfile(filepath=str(ROOT/'astra_model.blend'))

# Metal initialization aborts Blender outright on headless Macs without a device.
# Check before rendering. This does not change the saved file's Eevee settings.
if sys.platform=='darwin':
    import ctypes
    gpu=ctypes.CDLL('/System/Library/Frameworks/Metal.framework/Metal').MTLCreateSystemDefaultDevice
    gpu.restype=ctypes.c_void_p
    if not gpu():
        print("No Metal device. Using Cycles CPU for PNGs.",flush=True)
        sc.render.engine='CYCLES'
        sc.cycles.device='CPU'
        sc.cycles.samples=32
        sc.cycles.use_denoising=True
        sc.cycles.max_bounces=4
        sc.cycles.adaptive_threshold=.035

# A studio surface and dimension marks belong to the illustrations only.
studio=Parts(drawing,"Paper")
studio.add(-18000,28000,-18000,28000,-205,-181,paper)
studio.build()
def rule(x,y,u,v,w=9,z=-178,m=line):
    length=math.hypot(u-x,v-y)
    dx=(v-y)*w/(2*length)
    dy=(x-u)*w/(2*length)
    me=bpy.data.meshes.new("Rule")
    me.from_pydata([(a/1000,(Y-b)/1000,z/1000) for a,b in
                    [(x-dx,y-dy),(x+dx,y+dy),(u+dx,v+dy),(u-dx,v-dy)]],[],[(0,1,2,3)])
    me.materials.append(m)
    ob=bpy.data.objects.new("Rule",me)
    drawing.objects.link(ob)
    ob.visible_shadow=False

def dimensions(seq,offset,vertical=False):
    def pt(a,b): return (b,a) if vertical else (a,b)
    rule(*pt(-50,offset),*pt(sum(seq)+50,offset))
    a=0
    for number in seq:
        text_at(drawing,format(number,','),*pt(a+number/2,offset-120),-175,170,ink,
                math.pi/2 if vertical else 0)
        a+=number
    a=0
    for number in [0]+seq:
        a+=number
        rule(*pt(a,offset-70),*pt(a,offset+100),6)
        rule(*pt(a-41,offset+41),*pt(a+41,offset-41),15,-177,ink)

def annotate():
    dimensions(dims['top'],-398)
    dimensions([X],-775)
    dimensions(dims['bottom'],Y+545)
    dimensions(dims['left'],-423,True)
    dimensions([Y],-800,True)
    text_at(drawing,"mm",-440,Y+415,-175,165,ink)
    # Door swing arcs anchored to the same axes as the source symbols.
    for op in plan["openings"]:
        if op["type"]!="door": continue
        radius=op["width_mm"]
        if op["wall"]=="W":
            cx,cy=0,op["offset_mm"]
            start=0
        else:
            cx,cy=op["offset_mm"],3600
            start=-math.pi/2
            if op["hinge"]=="end":
                cx+=radius
                start=-math.pi
        def arcpoint(i):
            a=start+i*math.pi/96
            return cx+radius*math.cos(a),cy+radius*math.sin(a)
        for i in range(48):
            rule(*arcpoint(i),*arcpoint(i+1),8,1,line)

def render_view(cam,filename,height,cuts):
    old=[]
    for g in batches:
        if g.wall not in cuts or not g.obj: continue
        temp=g.mesh(cuts[g.wall])
        old.append((g.obj,g.obj.data,temp))
        if temp: g.obj.data=temp
        else: g.obj.hide_render=True
    sc.camera=cam
    sc.render.resolution_y=height
    sc.render.filepath=str(ROOT/filename)
    assert 'FINISHED' in bpy.ops.render.render(write_still=True)
    for ob,mesh,temp in old:
        ob.hide_render=False
        ob.data=mesh
        if temp: bpy.data.meshes.remove(temp)

render_view(overview,"overview.png",1000,{"S":650,"E":1200,"B":1520,"F1":560,"F2":560})
annotate()
sun.data.energy=.65
sun.rotation_euler=(0,0,0)
render_view(top,"topdown.png",1440,{k:1650 for k in walls})
print("Astra | build and both renders complete",flush=True)
