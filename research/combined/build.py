"""Camera cut rig and five metre-long triangles in the same Blender scene."""
import json
from pathlib import Path
import sys

import bpy
from pxr import Usd, UsdGeom

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from research.camera_import_fixture import new_scene, write_case
from research.camera_fixture import LANDMARKS, build_camera_rig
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
lookup = {identity(item): item.matrix_world.copy()
          for item in bpy.context.evaluated_depsgraph_get().object_instances if item.object.type == "MESH"}
path = bundle / "geometry.usdc"
assert publish(path) == (1, 5)
stage = Usd.Stage.Open(str(path))
pi = UsdGeom.PointInstancer(stage.GetPrimAtPath("/World/Group_0"))
ids = list(pi.GetIdsAttr().Get())
assert set(ids) == lookup.keys()
points = [tuple(lookup[uid] @ v.co) for uid in ids for v in mesh.vertices]
write_case(root, "reference", scene, points)
case = json.loads((root / "reference.json").read_text())
(bundle / "cameras.json").write_text(json.dumps(case["package"]))
