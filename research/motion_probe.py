"""Publish animated and static objects with the installed extension."""
import json
from pathlib import Path
import sys
import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from skin.fixture import build

lab = Path(sys.argv[-1])
scene = bpy.context.scene
scene.frame_start, scene.frame_end = 1, 12
scene.render.fps = 24
rig, obj, root, tip, array = build(scene)
mat = bpy.data.materials.new("Coral")
mat.diffuse_color = (.8, .15, .12, 1)
for item in (obj, array):
    item.data.materials.append(mat)
scene.timeline_markers.new("Start", frame=1).camera = scene.camera
scene.timeline_markers.new("Cut", frame=6).camera = scene.camera
settings = scene.b2ue
settings.directory = "//animated/"
settings.motion = settings.custom = True
settings.world_bake = False
settings.first, settings.last = 3, 9
poses = []
vertices = []
for i in range(3, 10):
    scene.frame_set(i)
    deps = bpy.context.evaluated_depsgraph_get()
    vertices.append([[[v.co.x*100, -v.co.y*100, v.co.z*100]
                      for v in item.evaluated_get(deps).data.vertices] for item in (obj, array)])
    poses.append([[v.x*100, -v.y*100, v.z*100] for v in (root.head, tip.head)])
(lab / "vertices.json").write_text(json.dumps(vertices))
(lab / "bones.json").write_text(json.dumps(poses))
scene.frame_set(5, subframe=.5)
selected = set(bpy.context.selected_objects)
bpy.ops.wm.save_as_mainfile(filepath=str(lab / "animated.blend"))
publish = bpy.ops.b2ue.publish_cameras
assert publish(save_ids=True, include_geometry=True) == {'FINISHED'}
assert (scene.frame_start, scene.frame_end, scene.frame_current, scene.frame_subframe) == (1, 12, 5, .5)
assert rig.name == "Armature" and selected == set(bpy.context.selected_objects)
settings.directory = "//animated_edit/"
scene.timeline_markers["Cut"].frame = 7
assert publish(save_ids=True, accept_changes=True) == {'FINISHED'}

# A keyed but stationary mesh with very small scale must stay in USD.
settings.directory = "//world/"
settings.world_bake = True
cube = scene.objects["Cube"]
cube.scale = (1e-8,) * 3
for vertex in cube.data.vertices:
    vertex.co *= 1e8
cube.keyframe_insert("location", frame=3)
before = [len(items) for items in (bpy.data.scenes, bpy.data.armatures, bpy.data.actions, bpy.data.objects)]
assert publish(include_geometry=True) == {'FINISHED'}
assert before == [len(items) for items in (bpy.data.scenes, bpy.data.armatures, bpy.data.actions, bpy.data.objects)]
assert bpy.context.scene == scene and set(bpy.context.selected_objects) == selected
