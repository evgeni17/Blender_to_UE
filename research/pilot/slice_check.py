"""Measure stage import, then match Blender corner samples to UE Render Data."""
from collections import defaultdict
from itertools import product
import json
import math
import os
from pathlib import Path
import re
import subprocess
import time

import unreal as u

root = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir()))
mode = root.name
lab = root.parent
reference = json.loads((lab / f"{mode}_reference.json").read_text())
paths = json.loads((lab / f"{mode}_paths.json").read_text())
world = u.get_editor_subsystem(u.UnrealEditorSubsystem).get_editor_world()
stage = u.get_editor_subsystem(u.EditorActorSubsystem).spawn_actor_from_class(
    u.UsdStageActor, u.Vector(), transient=True)
stage.set_use_prim_kinds_for_collapsing(False)


def rss():
    return int(subprocess.check_output(["/bin/ps", "-o", "rss=", "-p", str(os.getpid())])) / 1024


def read(asset):
    mesh = u.DynamicMesh()
    result = u.GeometryScript_AssetUtils.copy_mesh_from_static_mesh(
        asset, mesh, u.GeometryScriptCopyMeshFromAssetOptions(),
        u.GeometryScriptMeshReadLOD(lod_type=u.GeometryScriptLODType.RENDER_DATA))
    assert result[-1] == u.GeometryScriptOutcomePins.SUCCESS
    query = u.GeometryScript_MeshQueries
    corners = []
    for i in range(mesh.get_triangle_count()):
        valid, *points = query.get_triangle_positions(mesh, i)
        _, *normals, ok = query.get_triangle_normals(mesh, i)
        _, *colors, painted = query.get_triangle_vertex_colors(mesh, i)
        assert valid and ok and painted, (asset, i, valid, ok, painted)
        corners.extend(zip(points, normals, colors))
    return corners


def linear(value):
    # UE USD imports sRGB bytes. Geometry Script returns the normalized bytes.
    return value / 12.92 if value <= .04045 else ((value + .055)/1.055)**2.4


def compare(corners, transform, row):
    samples = row["corners"]
    cells = defaultdict(list)
    for i, (p, _, _) in enumerate(samples):
        for cell in product(*(range(math.floor(x)-1, math.floor(x)+2) for x in p)):
            cells[cell].append(i)
    best = [None]*len(samples)
    scale = transform.scale3d
    sx, sy, sz = scale.x, scale.y, scale.z
    for vertex, normal, color in corners:
        p = u.MathLibrary.transform_location(transform, vertex)
        candidates = cells.get((math.floor(p.x), math.floor(p.y), math.floor(p.z)))
        if not candidates:
            continue
        n = u.MathLibrary.transform_direction(transform, u.Vector(normal.x/sx, normal.y/sy, normal.z/sz))
        for i in candidates:
            point, direction, rgb = samples[i]
            distance = math.dist(point, (p.x,p.y,p.z))
            cosine = n.dot(u.Vector(*direction)) / (n.length()*math.hypot(*direction))
            angle = math.degrees(math.acos(max(-1, min(1, cosine))))
            delta = max(abs(a-linear(b)) for a,b in zip(rgb, (color.r,color.g,color.b)))
            # At a split vertex choose the normal/color pair on the matching side.
            error = (round(distance, 5), angle + delta, distance, angle, delta)
            if best[i] is None or error < best[i]:
                best[i] = error
    assert all(best), (row["faces"], best.count(None), str(transform))
    return [v[2:] for v in best]


baseline = rss()
start = time.perf_counter()
stage.set_root_layer(str(root / "geometry.usdc"))
elapsed = time.perf_counter() - start
loaded = rss()
components = [c for a in u.GameplayStatics.get_all_actors_of_class(world, u.Actor)
              for c in a.get_components_by_class(u.StaticMeshComponent)]
meshes, checked = {}, {}
for component in components:
    asset = component.static_mesh
    assert asset
    if asset not in meshes:
        meshes[asset] = read(asset)
    if isinstance(component, u.InstancedStaticMeshComponent):
        path = stage.get_source_prim_path(component.get_attach_parent())
        assert len(paths[path]) == component.get_instance_count()
        items = [(key, component.get_instance_transform(i, True)) for i, key in enumerate(paths[path])]
    else:
        path = stage.get_source_prim_path(component)
        key = re.search("Placement[0-9]+", path)
        assert key, path
        items = [(key[0], component.get_world_transform())]
    for label, transform in items:
        assert label not in checked
        row = reference[label]
        corners = meshes[asset]
        checked[label] = dict(triangles=len(corners)//3, faces=row["faces"],
                              errors=compare(corners, transform, row))
assert checked.keys() == reference.keys()
(root / "details.json").write_text(json.dumps(checked))
errors = [e for row in checked.values() for e in row["errors"]]
report = dict(open_ms=round(elapsed*1000,2), rss_delta_mib=round(loaded-baseline,2),
              components=len(components), assets=len(meshes), placements=len(checked),
              triangles=sum(r["triangles"] for r in checked.values()), samples=len(errors),
              maxima=dict(zip(("cm", "degrees", "linear_rgb"), (round(max(v),7) for v in zip(*errors)))),
              outside=[sum(v > limit for v in values) for values,limit in zip(zip(*errors),(.1,1,3/255))])
(root / "results.json").write_text(json.dumps(report,indent=2)+"\n")
