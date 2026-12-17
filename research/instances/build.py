import json
from pathlib import Path
import sys

import bpy
from pxr import Usd, UsdGeom

base = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(base), str(base.parent / "geometry")]
from tile_fixture import build_tiles
from export_mapped import publish

lab = Path(sys.argv[-1])
bpy.ops.wm.read_factory_settings(use_empty=True)
build_tiles(bpy.context.scene)
groups = {"linked": [], "collection": [], "nodes": []}
prototypes = {k: set() for k in groups}
for item in bpy.context.evaluated_depsgraph_get().object_instances:
    if item.object.type != "MESH" or not item.object.data.polygons:
        continue
    group = "linked" if not item.is_instance else ("nodes" if item.parent.name == "Scatter" else "collection")
    prototypes[group].add(item.object.original.data.name_full)
    x, y, z = item.matrix_world.translation
    groups[group].append([100*x, -100*y, 100*z])
assert list(map(len, groups.values())) == [8, 8, 256]
(lab / "groups.json").write_text(json.dumps(groups))
(lab / "prototypes.json").write_text(json.dumps({k: len(v) for k, v in prototypes.items()}))
publish(lab / "mapped.usdc")
stage = Usd.Stage.Open(str(lab / "mapped.usdc"))
assert sum(p.IsInstance() for p in stage.Traverse()) == 8
pi = UsdGeom.PointInstancer(stage.GetPrimAtPath("/root/Scatter/Grid"))
assert len(pi.GetPositionsAttr().Get()) == 256 and len(pi.GetPrototypesRel().GetTargets()) == 1
for prim in stage.TraverseAll():
    if prim.IsA(UsdGeom.Mesh) and prim.GetAttribute("points").Get():
        mesh = UsdGeom.Mesh(prim)
        assert len(mesh.GetDisplayColorPrimvar().ComputeFlattened()) == 6
        assert abs(mesh.GetDisplayOpacityPrimvar().ComputeFlattened()[-1] - .4) < 1e-5
bpy.ops.wm.usd_export(filepath=str(lab / "flat.usdc"), evaluation_mode="VIEWPORT",
                      use_instancing=False, export_materials=False, export_mesh_colors=True)
stage = Usd.Stage.Open(str(lab / "flat.usdc"))
path = "/root/Scatter/Grid"
grid = UsdGeom.Mesh(stage.GetPrimAtPath(path))
assert grid and not grid.GetPointsAttr().Get() and not grid.GetFaceVertexCountsAttr().Get()
assert stage.RemovePrim(path)
assert stage.GetRootLayer().Export(str(lab / "control.usdc"))
