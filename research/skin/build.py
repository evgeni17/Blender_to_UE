import json
from pathlib import Path
import sys
import bpy


sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from geometry.export_skin import export_skin

lab = Path(sys.argv[-1])
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.frame_start, scene.frame_end = 1, 9
scene.render.fps = 24


def add(name, data):
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    return obj


def ue(v):
    return [v.x*100, -v.y*100, v.z*100]


rig = add("Armature", bpy.data.armatures.new("Bones"))
bpy.context.view_layer.objects.active = rig
bpy.ops.object.mode_set(mode="EDIT")
for i, name in enumerate(("Root", "Tip")):
    bone = rig.data.edit_bones.new(name)
    bone.head, bone.tail = (0, 0, i), (0, 0, i+1)
    if i:
        bone.parent = rig.data.edit_bones["Root"]
        bone.use_connect = True
bpy.ops.object.mode_set(mode="OBJECT")
mesh = bpy.data.meshes.new("Strip")
mesh.from_pydata([(x, .1, z) for z in (0, 1, 2) for x in (-.2, .2)], [],
                 [(0, 1, 3, 2), (2, 3, 5, 4)])
mesh.update()
uv = mesh.uv_layers.new(name="UVMap")
for loop in mesh.loops:
    v = mesh.vertices[loop.vertex_index].co
    uv.data[loop.index].uv = (v.x+.5,v.z*.5)
obj = add("Strip", mesh)
obj.parent = rig
obj.modifiers.new("Skin", "ARMATURE").object = rig
for i, name in enumerate(("Root", "Tip")):
    group = obj.vertex_groups.new(name=name)
    group.add([i*4, i*4+1], 1, "REPLACE")
    group.add([2, 3], .5, "REPLACE")
root, tip = rig.pose.bones["Root"], rig.pose.bones["Tip"]
tip.rotation_mode = "XYZ"
for f, angle in [(1, 0), (5, 1.1), (9, -.45)]:
    root.location.x = .025*(f-1)
    root.keyframe_insert("location", frame=f)
    tip.rotation_euler.z = angle
    tip.keyframe_insert("rotation_euler", frame=f)
scene.frame_set(1)
bpy.ops.wm.save_as_mainfile(filepath=str(lab / "skin.blend"))
export_skin(lab / "Strip.fbx", rig, [obj])
assert rig.name == "Armature" and scene.frame_end == 9
array = add("Copies", mesh.copy())
mod = array.modifiers.new("Copies", "ARRAY")
mod.use_relative_offset = False
mod.use_constant_offset = True
mod.constant_offset_displace = (1, 0, 0)
for f, count in [(1, 1), (4, 1), (5, 2), (9, 2)]:
    mod.count = count
    mod.keyframe_insert("count", frame=f)
expected = []
for f in range(1, 10):
    scene.frame_set(f)
    deps = bpy.context.evaluated_depsgraph_get()
    expected.append(dict(points=[ue(v.co) for v in obj.evaluated_get(deps).data.vertices],
                         bones=[ue(b.head) for b in (root, tip)], end=ue(tip.tail),
                         topology=[ue(v.co) for v in array.evaluated_get(deps).data.vertices]))
(lab / "reference.json").write_text(json.dumps(expected))
for name, target in [("Bend", obj), ("Copies", array)]:
    bpy.ops.object.select_all(action="DESELECT")
    target.select_set(True)
    assert bpy.ops.wm.alembic_export(filepath=str(lab / (name+".abc")), selected=True,
        start=1, end=9, triangulate=True, global_scale=100) == {"FINISHED"}


try:
    export_skin(lab / "invalid.fbx", rig, [array])
except ValueError as exc:
    assert "Geometry Cache" in str(exc) and not (lab / "invalid.fbx").exists()
else:
    raise AssertionError("Animated array accepted for linear skinning")
