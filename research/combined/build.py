"""Camera cut rig and five metre-long triangles in the same Blender scene."""
import json
from pathlib import Path
import sys

import bpy
from pxr import Usd, UsdGeom

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from research.camera_import_fixture import new_scene, write_case
from research.camera_fixture import LANDMARKS, build_camera_rig
from camera.export_blender import build_publication
from geometry.export_packed import publish, identity

root = Path(sys.argv[-1])
bundle = root / "publication"
bundle.mkdir()
scene = new_scene(24, 1.001, (1920, 1080))
build_camera_rig(scene, (101, 106, 110))
mesh = bpy.data.meshes.new("Metre")
mesh.from_pydata([(0, 0, 0), (1, 0, 0), (0, 0, .125)], [], [(0, 1, 2)])
mesh.update()
for i, point in enumerate(LANDMARKS):
    obj = bpy.data.objects.new(f"Marker{i}", mesh)
    scene.collection.objects.link(obj)
    obj.location = point
    obj["b2ue_id"] = f"stable-{i}"
initial, changes = build_publication(scene)
for owner, key, value in changes:
    owner[key] = value
lookup = {identity(item): item.matrix_world.copy()
          for item in bpy.context.evaluated_depsgraph_get().object_instances if item.object.type == "MESH"}
path = bundle / "geometry.usdc"
assert publish(path) == (1, 5)
stage = Usd.Stage.Open(str(path))
pi = UsdGeom.PointInstancer(stage.GetPrimAtPath("/World/Group_0"))
ids = list(pi.GetIdsAttr().Get())
assert set(ids) == lookup.keys()
points = [tuple(lookup[uid] @ v.co) for uid in ids for v in mesh.vertices]
(bundle / "cameras.json").write_text(json.dumps(initial))
edit = root / "edit"
edit.mkdir()
next(m for m in scene.timeline_markers if m.frame == 106).frame = 107
edited, changes = build_publication(scene, accept_changes=True)
for owner, key, value in changes:
    owner[key] = value
write_case(root, "reference", scene, points)
case = json.loads((root / "reference.json").read_text())
assert edited == case["package"] and edited["shots"][1]["id"] != initial["shots"][1]["id"]
(edit / "cameras.json").write_text(json.dumps(case["package"]))
obj.name = "Renamed"
obj.location.x += .25
assert publish(root / "move" / "geometry.usdc") == (1, 5)

# Keep the three identity tests independent of the motion test.
obj.location.x -= .25
assert publish(root / "rename" / "geometry.usdc") == (1, 5)


def instances():
    return {identity(item): item.object.original
            for item in bpy.context.evaluated_depsgraph_get().object_instances
            if item.object.type == "MESH"}


renamed = instances()
assert renamed.keys() == lookup.keys()
kept = next(uid for uid, item in renamed.items() if item == obj)
removed = min(uid for uid in ids if uid != kept)
bpy.data.objects.remove(renamed[removed], do_unlink=True)
assert publish(root / "delete" / "geometry.usdc") == (1, 4)
obj.data = mesh.copy()
obj.data.vertices[1].co.x = 1.5
obj.data.update()
assert publish(root / "replace" / "geometry.usdc") == (2, 4)
assert instances().keys() == lookup.keys() - {removed}
(root / "changes.json").write_text(json.dumps(dict(
    renamed=str(kept), removed=str(removed),
    locations={str(uid): [100*m.translation.x, -100*m.translation.y, 100*m.translation.z]
               for uid, m in lookup.items()})))
