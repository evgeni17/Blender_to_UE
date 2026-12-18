"""Compare camera data independently of regenerated IDs and static meshes independently of prim order."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
from pxr import Usd, UsdGeom


def cameras(folder):
    data = json.loads((folder / "cameras.json").read_text())
    indices = {camera["id"]: i for i, camera in enumerate(data["cameras"])}
    for shot in data["shots"]:
        shot.pop("id")
        shot["camera_id"] = indices[shot["camera_id"]]
    for camera in data["cameras"]:
        camera.pop("id")
    data.pop("scene_id")
    return data


def geometry(path):
    stage = Usd.Stage.Open(str(path))
    shape, colored = Counter(), Counter()
    triangles = 0
    for prim in stage.Traverse():
        if not prim.IsA(UsdGeom.Mesh):
            continue
        mesh = UsdGeom.Mesh(prim)
        matrix = UsdGeom.Xformable(prim).GetLocalTransformation()
        digest = hashlib.sha256(np.asarray(matrix).tobytes())
        digest.update(mesh.GetOrientationAttr().Get().encode())
        for attr in (mesh.GetPointsAttr(), mesh.GetFaceVertexCountsAttr(),
                     mesh.GetFaceVertexIndicesAttr(), mesh.GetNormalsAttr()):
            digest.update(np.asarray(attr.Get()).tobytes())
        shape[digest.digest()] += 1
        digest.update(np.asarray(mesh.GetDisplayColorPrimvar().Get()).tobytes())
        colored[digest.digest()] += 1
        triangles += len(mesh.GetFaceVertexIndicesAttr().Get()) - 2 * len(mesh.GetFaceVertexCountsAttr().Get())
    return shape, colored, triangles


lab, reference = map(Path, sys.argv[-2:])
assert cameras(lab / "publication") == cameras(reference)
shape, colors, count = geometry(lab / "publication/geometry.usdc")
original, palette, expected = geometry(reference / "usd/World.usda")
assert shape == original and count == expected
result = dict(meshes=sum(shape.values()), triangles=count, changed_colors=sum((colors - palette).values()))
(lab / "comparison.json").write_text(json.dumps(result))
print(result)
