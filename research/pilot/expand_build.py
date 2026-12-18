"""Private pilot. Stream static chunks, then sample cameras and animation."""
from pathlib import Path
import json
import resource
import sys
import time

import bpy
import numpy as np
from pxr import Usd, UsdGeom, Vt, Gf

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from camera.export_blender import build_publication
from geometry.display_color import _values, read_colors

root = Path(sys.argv[-1])
scene = bpy.context.scene
scene.frame_set(2053)
layer = bpy.context.view_layer
deps = bpy.context.evaluated_depsgraph_get()
objects = sorted([o for o in layer.objects if o.type == "MESH" and o.visible_get()], key=lambda o:o.name)
heavy = max((c for c in bpy.data.collections if not c.children),
            key=lambda c:sum(len(o.data.polygons) for o in c.objects if o.type=="MESH"))
start = time.perf_counter()


def moving(o):
    return any(m.type == "ARMATURE" for m in o.modifiers) or any(
        p.type == "ARMATURE" and len(p.data.bones) == 218 and p.parent is None
        and any(m.type == "ARMATURE" and m.object == p for x in objects for m in x.modifiers)
        for p in (o.parent, o.parent.parent if o.parent else None) if p)


def save(key, data):
    (root / (key+".json")).write_text(json.dumps(data, allow_nan=False, indent=2)+"\n")


def vec(values):
    return Vt.Vec3fArray.FromNumpy(np.ascontiguousarray(values, dtype=np.float32))


def author(stage, key, obj):
    ev = obj.evaluated_get(deps)
    mesh = ev.data
    if not mesh.polygons:
        return 0
    matrix = np.array(ev.matrix_world, dtype=np.float64)
    linear = matrix[:3,:3]
    # Local vertex coordinates can span billions of units at a scale of 1e-8.
    # Check conditioning independently of the unit scale.
    assert np.linalg.cond(linear) < 1e8, obj.name
    geom = UsdGeom.Mesh.Define(stage, "/World/" + key)
    geom.AddTranslateOp().Set(Gf.Vec3d(*matrix[:3,3]))
    geom.CreateSubdivisionSchemeAttr("none")
    geom.CreateDoubleSidedAttr(True)
    pos = _values(mesh.vertices, "co", 3, np.float32)
    geom.CreatePointsAttr(vec(pos @ linear.T))
    counts = _values(mesh.polygons, "loop_total", 1, np.int32)
    indices = _values(mesh.loops, "vertex_index", 1, np.int32)
    if np.linalg.det(linear) < 0:
        geom.CreateOrientationAttr("leftHanded")
    geom.CreateFaceVertexCountsAttr(Vt.IntArray.FromNumpy(counts))
    geom.CreateFaceVertexIndicesAttr(Vt.IntArray.FromNumpy(indices))
    normals = _values(mesh.corner_normals, "vector", 3, np.float32) @ np.linalg.inv(linear)
    normals /= np.maximum(1e-20, np.linalg.norm(normals, axis=1, keepdims=True))
    geom.CreateNormalsAttr(vec(normals))
    geom.SetNormalsInterpolation("faceVarying")
    colors, domain, _ = read_colors(ev, source="MATERIAL")
    if domain == "uniform":
        colors = np.repeat(colors, counts, axis=0)
        domain = "faceVarying"
    geom.CreateDisplayColorPrimvar(domain).Set(vec(colors[:,:3]))
    return int(counts.sum()-2*len(counts))


def build():
    assert len(objects) == 866
    dynamic = [o for o in objects if moving(o)]
    print("Animated",len(dynamic),flush=True)
    save("dynamic",[o.name for o in dynamic])
    static = [o for o in objects if o not in dynamic]
    out = root / "usd"
    out.mkdir()
    chunks, skipped = [], []
    def flush(batch, group):
        n = len(chunks)
        path = f"Part{n:02d}.usdc"
        stage = Usd.Stage.CreateNew(str(out / path))
        triangles = {}
        for obj in batch:
            key = f"Item{objects.index(obj):04d}"
            count = author(stage, key, obj)
            if count:
                triangles[key] = count
            else:
                skipped.append(obj.name)
        stage.GetRootLayer().Save()
        chunks.append(dict(file=path, group=group, meshes=len(triangles), triangles=sum(triangles.values())))
        print(chunks[-1],flush=True)

    for group in ("selected","other"):
        batch, size = [], 0
        selected = [o for o in static if (o.name in heavy.objects) == (group=="selected")]
        for obj in sorted(selected,key=lambda o:len(o.data.polygons)):
            count = len(obj.data.polygons)
            if batch and (size + count > 450000 or len(batch)>=128):
                flush(batch,group)
                batch, size = [], 0
            batch.append(obj)
            size += count
        if batch:
            flush(batch,group)
    stage = Usd.Stage.CreateNew(str(out / "World.usda"))
    UsdGeom.SetStageUpAxis(stage,UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage,1)
    stage.SetDefaultPrim(UsdGeom.Xform.Define(stage,"/World").GetPrim())
    stage.GetRootLayer().subLayerPaths = [x["file"] for x in chunks]
    stage.GetRootLayer().Save()
    assert sum(1 for p in stage.Traverse() if p.IsA(UsdGeom.Mesh)) == len(static)-len(skipped)
    assert not skipped
    assert sum(x["meshes"] for x in chunks if x["group"] == "selected") == 173
    save("skipped",skipped)
    report = dict(chunks=chunks, elapsed_s=time.perf_counter()-start, dynamic=len(dynamic),
                  skipped=len(skipped), size_bytes=sum(p.stat().st_size for p in out.iterdir()),
                  peak_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1048576)
    save("static",report)
    baseline = {o:o.matrix_world.copy() for o in static}
    for f in range(scene.frame_start, scene.frame_end+1):
        scene.frame_set(f)
        assert all(o.matrix_world == mat for o,mat in baseline.items()), f
    package, _ = build_publication(scene)
    save("cameras",package)
    print("Cameras",len(package["shots"]),flush=True)


if __name__ == "__main__":
    build()
