"""Freeze linked meshes in a disposable scene, with independent corner references."""
from collections import Counter
import json
from pathlib import Path
import resource
import sys
import time

import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from pxr import Usd, UsdGeom

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from camera.export_blender import build_publication
from geometry.display_color import read_colors
from geometry.export_mapped import publish as mapped
from geometry.export_packed import publish as packed, identity

lab = Path(sys.argv[-1])
mode = sys.argv[-2]
scene = bpy.context.scene
heavy = max((c for c in bpy.data.collections if not c.children),
            key=lambda c: sum(len(o.data.polygons) for o in c.objects if o.type == "MESH"))
objects = [o for o in heavy.objects if o.type == "MESH"]
counts = Counter(o.data for o in objects)
sources = sorted((o for o in objects if counts[o.data] > 1), key=lambda o: o.name_full)
assert len(objects) == 173 and len(sources) == 59
assert all(not o.modifiers and not o.data.shape_keys and o.visible_get() for o in sources)
first, last = 2049, 2057


def write(filename, data):
    (lab / filename).write_text(json.dumps(data, allow_nan=False, sort_keys=True) + "\n")


def motion():
    # Pick a moving bone whose tip projects inside the camera throughout the interval.
    tracks = {}
    rigs = [o for o in bpy.context.view_layer.objects if o.type == "ARMATURE" and o.visible_get()]
    for frame in range(first, last+1):
        scene.frame_set(frame)
        deps = bpy.context.evaluated_depsgraph_get()
        camera = scene.camera.evaluated_get(deps)
        for obj in rigs:
            rig = obj.evaluated_get(deps)
            for bone in rig.pose.bones:
                if not bone.bone.use_deform:
                    continue
                point = rig.matrix_world @ bone.tail
                x, y, z = world_to_camera_view(scene, camera, point)
                if z > .1 and .05 < x < .95 and .05 < y < .95:
                    tracks.setdefault((obj.name, bone.name), []).append(
                        dict(frame=frame, xyz=[100*point.x,-100*point.y,100*point.z], uv=[x,1-y]))
    def span(track):
        return max(np.linalg.norm(np.array(row["xyz"])-track[0]["xyz"]) for row in track)
    key, track = max(((k,v) for k,v in tracks.items() if len(v)==last-first+1),
                     key=lambda item:span(item[1]))
    assert span(track) > .1
    write("motion.json", dict(source=key, samples=track, displacement_cm=float(span(track))))


if mode == "packed":
    motion()
    package, changes = build_publication(scene, frame_range=(first, last))
    for owner, key, value in changes:
        owner[key] = value
    write("edit/cameras.json", package)
    # A reversible edit with the same scene, camera and shot IDs.
    for camera in package["cameras"]:
        for sample in camera["samples"]:
            sample["focal_length_mm"] += 1
    write("packed/cameras.json", package)

scene.frame_set(2053)
snapshot = bpy.data.scenes.new("Slice")
if mode == "packed":
    snapshot["b2ue_scene_id"] = package["scene_id"]
meshes, expected = {}, {}
for index, source in enumerate(sources):
    label = f"Placement{index:03d}"
    matrix = source.matrix_world.copy()
    mesh = source.data
    rgba, domain, kind = read_colors(source, fallback="MATERIAL")
    colors = rgba if domain == "faceVarying" else np.repeat(rgba, len(mesh.loops), axis=0)
    assert len(colors) == len(mesh.loops)
    if mesh not in meshes:
        copy = mesh.copy()
        layer = copy.color_attributes.new(name="PilotRGB", type="FLOAT_COLOR", domain="CORNER")
        layer.data.foreach_set("color", colors.ravel())
        meshes[mesh] = copy, colors
    copy, stored = meshes[mesh]
    assert np.array_equal(colors, stored)
    obj = bpy.data.objects.new(label, copy)
    obj.rotation_mode = "QUATERNION"
    snapshot.collection.objects.link(obj)
    obj.matrix_world = matrix
    normal = matrix.to_3x3().inverted().transposed()
    corners = []
    for i in np.linspace(0, len(mesh.loops)-1, min(96, len(mesh.loops)), dtype=int):
        i = int(i)
        p = matrix @ mesh.vertices[mesh.loops[i].vertex_index].co
        n = (normal @ mesh.corner_normals[i].vector).normalized()
        corners.append([[100*p.x,-100*p.y,100*p.z], [n.x,-n.y,n.z], colors[i,:3].tolist()])
    expected[label] = dict(corners=corners, faces=len(mesh.polygons), color=kind)

bpy.context.window.scene = snapshot
bpy.context.view_layer.update()
path = lab / mode / "geometry.usdc"
ids = {identity(i):i.object.original.name for i in bpy.context.evaluated_depsgraph_get().object_instances}
assert len(ids) == len(expected)
write(mode + "_reference.json", expected)
start = time.perf_counter()
if mode == "mapped":
    authored = len(mapped(path, "PilotRGB"))
else:
    authored, placements = packed(path, "PilotRGB")
    assert placements == len(expected)
elapsed = time.perf_counter()-start
stage = Usd.Stage.Open(str(path))
mapping = {}
for prim in stage.Traverse():
    if prim.IsA(UsdGeom.PointInstancer):
        mapping[str(prim.GetPath())] = [ids[i] for i in UsdGeom.PointInstancer(prim).GetIdsAttr().Get()]
write(mode + "_paths.json", mapping)
write(mode + "_build.json", dict(export_s=round(elapsed,3), bytes=path.stat().st_size,
      blender_peak_mib=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1048576,1),
      meshes=len(meshes), authored=authored, usd_prototypes=len(stage.GetPrototypes()),
      instances=sum(p.IsInstance() for p in stage.Traverse()), placements=len(expected),
      faces=sum(r["faces"] for r in expected.values()), color_sources=dict(Counter(r["color"] for r in expected.values()))))
