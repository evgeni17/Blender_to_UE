"""Use the installed settings and operator with independent animated and still scenes."""
import json
from pathlib import Path
import re
import sys
import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from skin.fixture import build

lab = Path(sys.argv[-1])
scene = bpy.context.scene
scene.name = "Сцена"
scene.frame_start, scene.frame_end = 3, 9
scene.camera.name = "Камера Ёж"
scene.timeline_markers.new("План Щука", frame=3).camera = scene.camera
rig, obj, root, tip, array = build(scene)
obj.name, array.name = "Сетка", "Копии"
rig.name = "Скелет"
mat = bpy.data.materials.new("Жёлтый")
obj.data.materials.append(mat)
array.data.materials.append(mat)
static = bpy.data.scenes.new("Stsena")
static.frame_end = 1
static.render.fps = 30
static.collection.objects.link(scene.objects["Cube"])
static.collection.objects.link(scene.camera)
static.camera = None
empty = bpy.data.scenes.new("Только камера")
empty.frame_end = 2
cam = bpy.data.objects.new("Объектив", bpy.data.cameras.new("Линза"))
empty.collection.objects.link(cam)
empty.camera = cam
unused = bpy.data.scenes.new("Без камеры")
settings = scene.b2ue
assert settings.all_scenes and settings.motion and settings.world_bake
settings.directory = str(lab / "multi")
bpy.ops.wm.save_as_mainfile(filepath=str(lab / "scenes.blend"))
publish = bpy.ops.b2ue.publish_cameras
assert bpy.ops.b2ue.check_scene() == {'FINISHED'}
assert publish(include_geometry=True) == {'FINISHED'}
assert bpy.context.scene == scene and static.camera is None
assert (obj.name, array.name, mat.name, rig.name) == ("Сетка", "Копии", "Жёлтый", "Скелет")
assert "b2ue_scene_id" not in unused
index = json.loads((lab / "multi/scenes.json").read_text())
assert len(index["scenes"]) == 3
keys = {s["scene_id"]: s["folder"] for s in index["scenes"]}
assert len(set(keys.values())) == 3
assert {k.lower() for k in keys.values()} == {"stsena", "stsena_2", "tolko_kamera"}
for src in (scene, static, empty):
    folder = lab / "multi" / keys[src["b2ue_scene_id"]]
    data = json.loads((folder / "cameras.json").read_text())
    assert data["timeline"]["end_frame_exclusive"] == src.frame_end+1
    assert (folder / "geometry.usdc").is_file()
    assert (folder / "Motion").exists() == (src == scene)
    assert not re.search("[А-Яа-яЁё]", str(data))
    if src == scene:
        assert data["cameras"][0]["name"] == "Kamera Yozh"
        assert data["shots"][0]["name"] == "Plan Shchuka"
        motion = json.loads((folder / "Motion/motion.json").read_text())
        assert "Zhyoltyy" in motion["colors"], motion["colors"]
settings.directory = str(lab / "multi_edit")
scene.camera.location.x += 1
assert publish() == {'FINISHED'}
assert json.loads((lab / "multi_edit/scenes.json").read_text()) == index
settings.directory = str(lab / "active")
settings.all_scenes = False
assert publish() == {'FINISHED'}
assert (lab / "active/cameras.json").exists() and not (lab / "active/scenes.json").exists()
print("PASS scene selection, static, no meshes, shared camera, collision and transliteration")

# The regular FBX path keeps the rig hierarchy and transliterates bone names.
settings.world_bake = False
settings.directory = str(lab / "native")
rig.data.bones["Root"].name = "Корень"
assert publish(include_geometry=True) == {'FINISHED'}
assert "Корень" in rig.data.bones and "Корень" in obj.vertex_groups
assert (obj.name, array.name, mat.name, rig.name) == ("Сетка", "Копии", "Жёлтый", "Скелет")
fbx = (lab / "native/Motion/Skin_000.fbx").read_bytes()
abc = (lab / "native/Motion/Deform.abc").read_bytes()
assert b"Koren" in fbx and b"Skelet" in fbx and b"Setka" in fbx
assert b"Kopii" in abc and b"Zhyoltyy" in abc
for name in ("Корень", "Скелет", "Сетка", "Копии", "Жёлтый"):
    assert name.encode() not in fbx and name.encode() not in abc

# No selected scene with a camera, then a late failure in a batch.
bpy.context.window.scene = unused
unused.b2ue.all_scenes = False
unused.b2ue.directory = str(lab / "none")
try:
    publish(include_geometry=True)
except RuntimeError as error:
    assert "нет камер" in str(error)
else:
    raise AssertionError("Camera-less active scene accepted")
assert not (lab / "none").exists()
bpy.context.window.scene = scene
settings.all_scenes = True
settings.directory = str(lab / "failed")
cam.data.type = 'ORTHO'
try:
    publish()
except RuntimeError as error:
    assert "ORTHO" in str(error)
else:
    raise AssertionError("Invalid camera accepted")
assert bpy.context.scene == scene and not list((lab / "failed").iterdir())
print("PASS native FBX and ABC names, active without camera, batch rollback")
