"""Run only in a disposable Blender process with the extension installed."""
import json
from pathlib import Path
import sys

import bpy


def rejected(operation, reason):
    try:
        operation()
    except RuntimeError as error:
        assert reason in str(error), error
    else:
        raise AssertionError(f"Expected rejection for {reason}")


lab = Path(sys.argv[-1])
source = lab / "test.blend"
output = lab / "out" / "cameras.json"
scene = bpy.context.scene
a = scene.camera
b = a.copy()
b.name = "Second"
scene.collection.objects.link(b)
b.location.x += 2
scene.timeline_markers.new("A", frame=1).camera = a
scene.timeline_markers.new("B", frame=8).camera = b
scene.frame_end = 12
scene.frame_set(2, subframe=0.5)
bpy.ops.object.select_all(action="DESELECT")
a.select_set(True)
assert bpy.ops.b2ue.publish_cameras.get_rna_type().name == "Опубликовать камеры"
assert bpy.ops.b2ue.check_scene.get_rna_type().name == "Проверить сцену"
settings = scene.b2ue
settings.directory = "//out/"
settings.custom = True
settings.first, settings.last = 4, 10
settings.scope = "SELECTED"
check = bpy.ops.b2ue.check_scene
publish = bpy.ops.b2ue.publish_cameras
rejected(check, "Second")
settings.last = 7
assert check() == {'FINISHED'}
settings.last = 3
rejected(check, "Начальный кадр")
settings.last = 10
settings.scope = "ALL"
bpy.ops.wm.save_as_mainfile(filepath=str(source))
before = source.read_bytes()
assert check() == {'FINISHED'}
rejected(lambda: publish(save_ids=False), "Сохранить новые ID")
assert source.read_bytes() == before and not output.exists()
assert "b2ue_scene_id" not in scene and "b2ue_camera_id" not in a
assert publish(save_ids=True) == {'FINISHED'}
assert (scene.frame_start, scene.frame_end, scene.frame_current, scene.frame_subframe) == (1, 12, 2, 0.5)
assert scene.camera == a and bpy.context.selected_objects == [a]
data = json.loads(output.read_text())
assert [(s["start_frame"], s["end_frame_exclusive"]) for s in data["shots"]] == [(4, 8), (8, 11)]
assert len(data["cameras"]) == 2
bpy.ops.wm.open_mainfile(filepath=str(source))
before = source.read_bytes()
output.unlink()
assert publish() == {'FINISHED'}
assert json.loads(output.read_text()) == data and source.read_bytes() == before
print("PASS installed extension, selection, range, consent, restore, reopen, stable IDs")

# Exercise the installed modules, including scene changes from a frame handler.
from bl_ext.user_default.b2ue_cameras.diagnostics import inventory
from bl_ext.user_default.b2ue_cameras.export_blender import build_publication

scene = bpy.context.scene
a, b = scene.camera, scene.objects["Second"]
layer = bpy.context.view_layer
layer.objects.active = a
b.data = b.data.copy()


def disturb_selection(current, depsgraph):
    if current.frame_current >= 8:
        a.select_set(False)
        b.select_set(True)
        layer.objects.active = b


def restored():
    assert (scene.frame_current, scene.frame_subframe, scene.camera) == (2, 0.5, a)
    assert layer.objects.active == a and bpy.context.selected_objects == [a]


bpy.app.handlers.frame_change_post.append(disturb_selection)
try:
    b.data.type = 'ORTHO'
    rejected(publish, "проекция ORTHO на кадре 8")
    restored()
    assert json.loads(output.read_text()) == data
    b.data.type = 'PERSP'
    assert publish() == {'FINISHED'}
    restored()
finally:
    bpy.app.handlers.frame_change_post.remove(disturb_selection)

settings = scene.b2ue
settings.directory = "//bundle/"
settings.motion = False
bundle = lab / "bundle"
cube = scene.objects["Cube"]
cube.location.x = 2
assert publish(include_geometry=True) == {'FINISHED'}
restored()
files = [bundle / name for name in ("cameras.json", "geometry.usdc")]
initial = [p.read_bytes() for p in files]
assert json.loads(initial[0])["scene_id"] == data["scene_id"]
cube.hide_set(True)
rejected(lambda: publish(include_geometry=True), "No polygon meshes")
cube.hide_set(False)
assert initial == [p.read_bytes() for p in files]
settings.directory = "//edit/"
scene.timeline_markers["B"].frame = 9
assert publish(accept_changes=True, save_ids=True) == {'FINISHED'}
edited = json.loads((lab / "edit/cameras.json").read_text())
assert edited["shots"][0]["id"] == data["shots"][0]["id"]
assert edited["shots"][1]["id"] != data["shots"][1]["id"]
assert [c["id"] for c in edited["cameras"]] == [c["id"] for c in data["cameras"]]
assert not (lab / "edit/geometry.usdc").exists()
print("PASS scene publication, failed export rollback and camera-only edit")

other = bpy.data.scenes.new("Inactive")
try:
    build_publication(other)
except ValueError as error:
    assert "Activate" in str(error)
else:
    raise AssertionError("Inactive scene accepted")

scene.unit_settings.system = 'METRIC'
scene.unit_settings.scale_length = 0.01
scene.render.fps, scene.render.fps_base = 24, 1.001
cube = scene.objects["Cube"]
cube.modifiers.new("Different", 'SUBSURF').show_render = False
cube.modifiers.new("Empty", 'NODES')
cube.data.color_attributes.new("Tint", 'BYTE_COLOR', 'CORNER')
collection = bpy.data.collections.new("Source")
collection.objects.link(cube)
instance = bpy.data.objects.new("Instance", None)
scene.collection.objects.link(instance)
instance.instance_type = 'COLLECTION'
instance.instance_collection = collection
missing = bpy.data.images.new("Lost texture", 1, 1)
missing.source = 'FILE'
missing.filepath = "//missing.png"
library = lab / "linked.blend"
bpy.data.libraries.write(str(library), {other})
with bpy.data.libraries.load(str(library), link=True) as (src, dst):
    dst.scenes = src.scenes
layer.update()
lines = list(inventory(scene))
report = "\n".join(line for level, line in lines)
print(report)
for expected in ("1 см/ед.", "24/1.001", "маркеров с камерой — 2/2", "Different", "группа узлов не задана",
                 "Tint (CORNER, BYTE_COLOR)", "тип экземпляров COLLECTION", "экземпляров на кадре 2 — 1",
                 "missing.png", "— библиотека"):
    assert expected in report, expected
library.rename(lab / "moved.blend")
assert any(level == 'WARNING' and 'linked.blend' in line for level, line in inventory(scene))
assert check() == {'FINISHED'}
strip = scene.sequence_editor_create().strips.new_effect("Overlay", "COLOR", 1, 4, length=3)
rejected(check, "Overlay")
print("PASS scene diagnostics and state restoration on success and failure")
