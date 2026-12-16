# Mock reconstruction: a 4.0 x 3.0 m bedroom, 2.7 m high (matches mock_room.geometry.json).
# Units: metres, Z up, plan x -> +X, plan y -> -Y. The host saves .blend and exports GLB.
import bpy

for obj in list(bpy.data.objects):
    bpy.data.objects.remove(obj, do_unlink=True)

H, T = 2.7, 0.12


def box(name, cx, cy, w, d, h, z0=0.0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=(cx, cy, z0 + h / 2))
    ob = bpy.context.active_object
    ob.name = name
    ob.scale = (w, d, h)
    return ob


box("Floor_bedroom", 2.0, -1.5, 4.0, 3.0, 0.02, -0.02)
box("Wall_N", 2.0, 0.0, 4.0 + T, T, H)
box("Wall_E", 4.0, -1.5, T, 3.0 + T, H)
box("Wall_S", 2.0, -3.0, 4.0 + T, T, H)
box("Wall_W", 0.0, -1.5, T, 3.0 + T, H)
box("Window_W1", 2.0, 0.0, 1.6, T * 0.5, 1.4, 0.9)
box("Door_D1", 0.85, -3.0, 0.9, T * 0.5, 2.1)
