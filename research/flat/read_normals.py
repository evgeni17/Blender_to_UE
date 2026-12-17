"""Read the actual split triangles from the saved .blend and USDC."""
import json
from pathlib import Path
import sys

import bpy
from pxr import Usd, UsdGeom

root = Path(sys.argv[-1])
mesh = bpy.context.scene.objects["Calibration"].data
blender = []
for face in mesh.polygons:
    if face.loop_total == 3:
        blender.append([dict(point=[v * 100 for v in mesh.vertices[mesh.loops[i].vertex_index].co],
                             normal=list(mesh.corner_normals[i].vector)) for i in face.loop_indices])

stage = Usd.Stage.Open(str(root / "flat.usdc"))
assert UsdGeom.GetStageUpAxis(stage) == "Z"
geom, = [UsdGeom.Mesh(p) for p in stage.Traverse() if p.IsA(UsdGeom.Mesh)]
assert geom.GetNormalsInterpolation() == "faceVarying"
points = geom.GetPointsAttr().Get()
indices = geom.GetFaceVertexIndicesAttr().Get()
normals = geom.GetNormalsAttr().Get()
scale = UsdGeom.GetStageMetersPerUnit(stage) * 100
usd = []
offset = 0
for count in geom.GetFaceVertexCountsAttr().Get():
    if count == 3:
        usd.append([dict(point=[v * scale for v in points[indices[i]]], normal=list(normals[i]))
                    for i in range(offset, offset + count)])
    offset += count
assert len(blender) == len(usd) == 2 and offset == len(normals)
(root / "source_normals.json").write_text(json.dumps(dict(Blender=blender, USD=usd)))
