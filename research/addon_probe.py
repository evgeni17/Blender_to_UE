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
rejected(check, "Start frame")
settings.last = 10
settings.scope = "ALL"
bpy.ops.wm.save_as_mainfile(filepath=str(source))
before = source.read_bytes()
assert check() == {'FINISHED'}
rejected(publish, "Save new IDs")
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
