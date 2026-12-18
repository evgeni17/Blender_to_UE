import json
from pathlib import Path
import sys
import bpy


sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from geometry.export_skin import export_skin
from research.skin.fixture import build

lab = Path(sys.argv[-1])
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.frame_start, scene.frame_end = 1, 9
scene.render.fps = 24


def ue(v):
    return [v.x*100, -v.y*100, v.z*100]


rig, obj, root, tip, array = build(scene)
scene.frame_set(1)
bpy.ops.wm.save_as_mainfile(filepath=str(lab / "skin.blend"))
export_skin(lab / "Strip.fbx", rig, [obj])
assert rig.name == "Armature" and scene.frame_end == 9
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
