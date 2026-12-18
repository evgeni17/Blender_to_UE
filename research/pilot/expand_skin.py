"""Bake the active layer's weighted joints into one flat, world-space pilot rig."""
import json
from pathlib import Path
import sys
import time

import bpy
import numpy as np
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from geometry.export_skin import export_skin

start = time.perf_counter()
root = Path(sys.argv[-1])
scene = bpy.context.scene
first, last = scene.frame_start, scene.frame_end
scene.frame_set(2053)
objects = [bpy.data.objects[n] for n in json.loads((root / "dynamic.json").read_text())]
assert len(objects) == 42
# Multi-segment bendy bones and animated shear need evaluated geometry.
cached = [o for o in objects if not any(m.type == "ARMATURE" and
          all(b.bbone_segments == 1 for b in m.object.data.bones) for m in o.modifiers)]
objects = [o for o in objects if o not in cached]
assert len(objects) == 13 and len(cached) == 29
bind = {}
channels = {}
parts = []
refs = {}
rigs = set()
out = bpy.data.scenes.new("Motion")
out.frame_start, out.frame_end = first, last
out.render.fps = 24


def joint(obj, bone):
    key = obj, bone
    if key not in channels:
        channels[key] = "J%03d" % len(channels)
        pose = obj.matrix_world.copy()
        if bone:
            pose = pose @ obj.data.bones[bone].matrix_local
        bind[key] = pose
    return channels[key]


for i, obj in enumerate(objects):
    mod = next((m for m in obj.modifiers if m.type == "ARMATURE"), None)
    if mod:
        assert not mod.use_deform_preserve_volume and len(obj.modifiers) == 1
        rigs.add(mod.object)
    mesh = obj.data.copy()
    mesh.transform(obj.matrix_world)
    item = bpy.data.objects.new(f"Part{i:03d}",mesh)
    out.collection.objects.link(item)
    # Copy weight assignments before replacing the object's vertex groups.
    groups = {}
    for vertex in obj.data.vertices:
        weights = []
        if mod:
            for g in vertex.groups:
                bone = obj.vertex_groups[g.group].name
                if g.weight > 0 and bone in mod.object.data.bones and mod.object.data.bones[bone].use_deform:
                    weights.append((joint(mod.object, bone),g.weight))
        if not weights:
            weights = [(joint(obj, None),1.)]
        for label, weight in weights:
            groups.setdefault(label,[]).append((vertex.index,weight))
    item.vertex_groups.clear()
    for label, values in groups.items():
        group = item.vertex_groups.new(name=label)
        for index, weight in values:
            group.add([index],weight,"REPLACE")
    parts.append(item)

frames = range(first,last+2)
data = np.empty((len(channels),len(frames),10),dtype=np.float32)
offsets = {k:mat.inverted() @ Matrix.Translation(mat.translation) for k,mat in bind.items()}
samples = {first,2053,2087,2088,2232,2328,2370,2376,last}
for index, frame in enumerate(frames):
    scene.frame_set(frame)
    for j,key in enumerate(channels):
        obj,bone = key
        current = obj.matrix_world
        if bone:
            current = current @ obj.pose.bones[bone].matrix
        pos, q, scale = (current @ offsets[key]).decompose()
        if index and np.dot(data[j,index-1,3:7],tuple(q)) < 0:
            q.negate()
        data[j,index] = (*tuple(pos-bind[key].translation), *tuple(q), *tuple(scale))
    if frame in samples:
        deps = bpy.context.evaluated_depsgraph_get()
        points = []
        for obj in objects:
            ev = obj.evaluated_get(deps)
            mesh = ev.data
            for vi in np.linspace(0,len(mesh.vertices)-1,10,dtype=int):
                p = ev.matrix_world @ mesh.vertices[int(vi)].co
                points.append([p.x*100,-p.y*100,p.z*100])
        refs[frame] = points
    if index%100 == 0:
        print("sample",frame,flush=True)

bpy.context.window.scene = out
rig = bpy.data.objects.new("PilotRig",bpy.data.armatures.new("Pilot"))
out.collection.objects.link(rig)
bpy.context.view_layer.objects.active = rig
bpy.ops.object.mode_set(mode="EDIT")
bones = rig.data.edit_bones
parent = bones.new("Base")
parent.tail = (0,1,0)
for k,label in channels.items():
    bone = bones.new(label)
    bone.parent = parent
    bone.head = bind[k].translation
    bone.tail = bone.head + Vector((0,1,0))
bpy.ops.object.mode_set(mode="OBJECT")
action = bpy.data.actions.new("Playback")
rig.animation_data_create().action = action
for j,label in enumerate(channels.values()):
    for field, a, b in (("location",0,3),("rotation_quaternion",3,7),("scale",7,10)):
        for i in range(a,b):
            curve = action.fcurve_ensure_for_datablock(rig,f'pose.bones["{label}"].{field}',index=i-a)
            curve.keyframe_points.add(len(frames))
            curve.keyframe_points.foreach_set("co",np.column_stack((frames,data[j,:,i])).astype("f").ravel())
            curve.update()
for item in parts:
    item.parent = rig
    mod = item.modifiers.new("Skin","ARMATURE")
    mod.object = rig
out.frame_set(first)
errors = {}
for frame in refs:
    out.frame_set(frame)
    deps = bpy.context.evaluated_depsgraph_get()
    actual = []
    for item in parts:
        mesh = item.evaluated_get(deps).data
        for vi in np.linspace(0,len(mesh.vertices)-1,10,dtype=int):
            p = mesh.vertices[int(vi)].co
            actual.append([p.x*100,-p.y*100,p.z*100])
    errors[frame] = np.linalg.norm(np.array(refs[frame])-actual,axis=1).tolist()
(root / "skin_reference.json").write_text(json.dumps(refs))
(root / "skin_errors.json").write_text(json.dumps(errors))
print("joints",len(channels),"max",max(map(max,errors.values())),flush=True)
assert max(map(max,errors.values())) < .1
export_skin(root / "Pilot.fbx",rig,parts)
(root / "skin.json").write_text(json.dumps(dict(rigs=len(rigs), parts=len(parts), joints=len(channels),
       seconds=time.perf_counter()-start, max_bake_cm=max(map(max,errors.values())))))

bpy.context.window.scene = scene
scene.frame_set(first)
bpy.ops.object.select_all(action="DESELECT")
for obj in cached:
    obj.hide_select = False
    obj.select_set(True)
assert set(bpy.context.selected_objects) == set(cached)
colors = {mat.name:list(mat.diffuse_color) for mat in bpy.data.materials}
(root / "palette.json").write_text(json.dumps(colors))
begin = time.perf_counter()
assert bpy.ops.wm.alembic_export(filepath=str(root / "Complex.abc"), selected=True,
    start=first, end=last+1, triangulate=True, global_scale=100, flatten=True,
    face_sets=True, uvs=False, vcolors=False, normals=True, use_instancing=False) == {"FINISHED"}
print("Cache", time.perf_counter()-begin,flush=True)
