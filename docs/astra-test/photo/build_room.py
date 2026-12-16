"""Run /opt/homebrew/bin/blender -b -P build_room.py from this folder.
Optional: append -- --views to render all five fitted perspective cameras.
"""
import bpy
from pathlib import Path
from math import radians, cos, sin
from mathutils import Vector
import json, sys

ROOT = Path(__file__).resolve().parent
data = json.loads((ROOT / 'reconstruction.json').read_text())
W,D,H = [data['room'][k+'_mm'] for k in ('width','depth','height')]
detail = data['details']
walls = {w['id']: w for w in data['walls']}
op = {o['wall']: o for o in data['openings']}
left,right,front,back = [walls[n+'_wall']['thickness_mm'] for n in ('left','right','door','window')]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.preferences.filepaths.save_version = 0
bpy.context.preferences.filepaths.file_preview_type = "NONE"
full = bpy.context.scene
full.name = '01 Bedroom | complete'
cut = bpy.data.scenes.new('02 Cutaway | preview')
def configure(scene, world_strength, color):
    scene.unit_settings.system = 'METRIC'
    scene.unit_settings.length_unit = 'MILLIMETERS'
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 32
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 6
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.world = bpy.data.worlds.new(scene.name)
    scene.world.use_nodes = True
    bg = scene.world.node_tree.nodes.get('Background')
    bg.inputs['Color'].default_value = (*color,1)
    bg.inputs['Strength'].default_value = world_strength
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - Medium High Contrast'
    scene['coordinates'] = data['coordinates']['blender']
configure(full,1.15,(.74,.81,.89))
configure(cut,.72,(.88,.93,1))
def collection(label, *scenes):
    c = bpy.data.collections.new(label)
    for scene in scenes:
        scene.collection.children.link(c)
    return c
base = collection('A | Floor, window and right wall',full,cut)
near = collection('B | Door and left wall',full)
lid = collection('C | Ceiling',full)
furn = collection('D | Furniture',full,cut)
rig = collection('E | Reference views and lights',full)
curb = collection('F | Sectioned walls',cut)
studio = collection('G | Studio',cut)
def material(name, rgb):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    m.diffuse_color = (*rgb,1)
    bs = m.node_tree.nodes.get('Principled BSDF')
    bs.inputs['Base Color'].default_value = m.diffuse_color
    bs.inputs['Roughness'].default_value = .78
    return m
white = material('Plaster',(.88,.855,.80))
floor = material('Pale oak',(.66,.49,.345))
oak = material('Natural ash',(.72,.57,.43))
bed = material('Mist blue',(.49,.63,.73))
porcelain = material('Chalk',(.98,.975,.95))
section = material('Section faces',(.27,.355,.395))
def xyz(v):
    return Vector((v[0]*.001,-v[1]*.001,v[2]*.001))
def block(group,name,lo,hi,mat,bevel=1):
    a,b = xyz(lo),xyz(hi)
    assert all(q>p for p,q in zip(lo,hi)), (name,lo,hi)
    x,y,z = [abs(l)/2 for l in b-a]
    verts = [(i*x,j*y,k*z) for k in (-1,1) for i,j in ((-1,-1),(1,-1),(1,1),(-1,1))]
    faces = [(3,2,1,0),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts,[],faces)
    mesh.update()
    obj = bpy.data.objects.new(name,mesh)
    group.objects.link(obj)
    obj.location = (a+b)/2
    obj['min_xyz_mm'],obj['max_xyz_mm'] = list(lo),list(hi)
    mesh.materials.append(mat)
    if bevel:
        m = obj.modifiers.new('Edge radius','BEVEL')
        m.width = bevel*.001
        m.segments = 3
        m.harden_normals = True
    return obj
block(base,'Floor',(-left,-front,-detail['floor_slab_mm']),(W+right,D+back,0),floor)
block(lid,'Ceiling',(-left,-front,H),(W+right,D+back,H+detail['ceiling_slab_mm']),white)
block(near,'Left wall',(-left,0,0),(0,D,H),white,0)
block(base,'Right wall',(W,0,0),(W+right,D,H),white,0)
block(curb,'Left section',(-left,0,0),(0,D,110),section)
# Solid piers, lintels and spandrels leave the entire clear aperture empty.
for wall,group,y0,y1 in [('door_wall',near,-front,0),('window_wall',base,D,D+back)]:
    opening = op[wall]
    x = opening['offset_mm']
    end = x+opening['width_mm']
    sill = opening['sill_mm']
    top = sill+opening['height_mm']
    tag = opening['id']+' | '
    for title,xa,xb in [('Left pier',-left,x),('Right pier',end,W+right)]:
        block(group,tag+title,(xa,y0,0),(xb,y1,H),white,0)
        if group==near:
            block(curb,tag+title+' section',(xa,y0,0),(xb,y1,110),section)
    block(group,tag+'Lintel',(x,y0,top),(end,y1,H),white,0)
    if sill:
        block(group,tag+'Spandrel',(x,y0,0),(end,y1,sill),white,0)
        block(group,tag+'Ledge',(x,y0-detail['window_ledge_projection_mm'],sill-detail['window_ledge_thickness_mm']),(end,y0,sill),porcelain)
for item in data['furniture']:
    x,y,z = item['position_mm']
    dx,dy = item['width_mm'],item['depth_mm']
    if item['width_axis']=='y':
        dx,dy = dy,dx
    code = item['id']
    block(furn,code+' | '+item['type'],(x,y,z),(x+dx,y+dy,z+item['height_mm']),
          dict(B1=bed,H1=oak,C1=oak,T1=porcelain)[code], 7 if code=='B1' else 2)
def aimed(group,dat,location,direction):
    obj = bpy.data.objects.new(dat.name,dat)
    group.objects.link(obj)
    obj.location = location
    obj.rotation_euler = Vector(direction).to_track_quat('-Z','Y').to_euler()
    return obj
def light(group,name,pos,target,power,size,color):
    lamp = bpy.data.lights.new(name,'AREA')
    lamp.energy, lamp.shape, lamp.size, lamp.color = power,'DISK',size,color
    return aimed(group,lamp,pos,Vector(target)-Vector(pos))
ref = data['cameras']
full.render.resolution_x,full.render.resolution_y = ref['image_px']
cams = []
for v in ref['views']:
    a,b = radians(v['heading_deg']), radians(ref['downward_pitch_deg'])
    cam = bpy.data.cameras.new('Photo %02d'%v['photo'])
    cam.sensor_fit = 'HORIZONTAL'
    cam.angle = radians(ref['horizontal_fov_deg'])
    cam.clip_start = .01
    cam.display_size = .15
    cams.append(aimed(rig,cam,xyz(v['position_mm']),(cos(a)*cos(b),-sin(a)*cos(b),-sin(b))))
full.camera = cams[0]
light(rig,'Ceiling bounce',(1.9,-1.6,2.66),(1.9,-1.6,0),165,2.7,(1,.95,.90))
light(rig,'Daylight',(1.9,-3.55,1.7),(1.9,-1,1),80,1.45,(.88,.94,1))
# Export each scene without photographic equipment or backdrop.
def export(scene,filename):
    bpy.context.window.scene = scene
    bpy.ops.object.select_all(action='DESELECT')
    for obj in scene.objects:
        if obj.type=='MESH':
            obj.select_set(True)
    result = bpy.ops.export_scene.gltf(filepath=str(ROOT/filename),export_format='GLB',
        use_selection=True,use_active_scene=True,export_apply=True,export_extras=True)
    assert 'FINISHED' in result
    bpy.ops.object.select_all(action='DESELECT')
export(full,'reconstruction.glb')
export(cut,'cutaway.glb')
studio_mat = material('Backdrop',(.78,.815,.84))
block(studio,'Studio ground',(-40000,-40000,-210),(40000,40000,-detail['floor_slab_mm']-1),studio_mat,0)
center = xyz((W/2,D/2,H*.42))
camera = bpy.data.cameras.new('Axonometric')
camera.type = 'ORTHO'
eye = Vector((-5.2,8.0,8.0))
cut.camera = aimed(studio,camera,center+eye,-eye)
cut.render.resolution_x,cut.render.resolution_y = 1560,1320
bpy.context.view_layer.update()
inv = cut.camera.matrix_world.inverted()
points = [inv @ obj.matrix_world @ Vector(v) for obj in cut.objects if obj.type=='MESH' and obj.name!='Studio ground' for v in obj.bound_box]
xs,ys = [[v[i] for v in points] for i in range(2)]
camera.ortho_scale = max(max(xs)-min(xs),(max(ys)-min(ys))*1560/1320)*1.16
cut.camera.location += cut.camera.rotation_euler.to_matrix() @ Vector(((max(xs)+min(xs))/2,(max(ys)+min(ys))/2,0))
light(studio,'Key',(-2.4,1.4,7),center,640,5,(1,.915,.81))
light(studio,'Sky',(3,-5,5),center,420,3.5,(.84,.91,1))
light(studio,'Fill',(5,2,5),center,270,4,(1,.965,.94))
cut.render.filepath = '//preview.png'
full.render.filepath = '//reference.png'
for area in bpy.context.screen.areas:
    if area.type=='VIEW_3D':
        sp = area.spaces.active
        sp.overlay.show_overlays=False
        sp.shading.color_type='MATERIAL'
        sp.shading.show_cavity=True
        sp.region_3d.view_distance=6
        sp.region_3d.view_location=center
        sp.region_3d.view_rotation=cut.camera.rotation_euler.to_quaternion()
        sp.region_3d.view_perspective='ORTHO'
# Keep the complete room even if opened with a different active scene.
full.use_fake_user = cut.use_fake_user = True
bpy.ops.wm.save_as_mainfile(filepath=str(ROOT/'reconstruction.blend'))
bpy.ops.render.render(write_still=True,scene=cut.name)
if '--views' in sys.argv:
    bpy.context.window.scene = full
    full.cycles.samples=8
    for idx,cam in enumerate(cams,1):
        full.camera=cam
        full.render.filepath=str(ROOT/'views'/('view_%i.png'%idx))
        bpy.ops.render.render(write_still=True)
print('Room reconstruction complete')
