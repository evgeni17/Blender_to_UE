"""Synthetic Blender 5.3 fixture. Run with --background --factory-startup."""
import json
import sys
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector
from pxr import Usd, UsdGeom

out = Path(sys.argv[sys.argv.index("--") + 1])
out.mkdir(parents=True, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.frame_start, scene.frame_end = 101, 112
scene.render.fps, scene.render.fps_base = 24, 1.001
scene.render.resolution_x, scene.render.resolution_y = 1920, 1080
scene.render.resolution_percentage = 100


def add(name, data=None, collection=None):
    obj = bpy.data.objects.new(name, data)
    (collection or scene.collection).objects.link(obj)
    return obj


mesh = bpy.data.meshes.new("Tile")
mesh.from_pydata([(0, 0, 0), (0.7, 0, 0), (0.7, 0, 0.6), (0, 0, 0.6)],
                 [], [(0, 1, 2), (0, 2, 3)])
mesh.update()
for poly in mesh.polygons:
    poly.use_smooth = True
mesh.normals_split_custom_set([(0.6, -0.8, 0)] * 3 + [(0, -0.8, 0.6)] * 3)
for name, domain in [("Paint", "CORNER"), ("Tint", "POINT")]:
    attr = mesh.color_attributes.new(name, "FLOAT_COLOR", domain)
    for i, element in enumerate(attr.data):
        element.color = (1, 0.2, 0, 1) if i < 3 else (0, 0.5, 1, 0.4)
mesh.color_attributes.active_color = mesh.color_attributes["Paint"]
source = add("Original", mesh)
for i in range(1, 8):
    add("Linked", mesh).location.x = i
group = bpy.data.collections.new("Library")
add("Template", mesh, group)
for i in range(8):
    empty = add("Collection")
    empty.instance_type = "COLLECTION"
    empty.instance_collection = group
    empty.location = (i, 1, 0)

points = bpy.data.meshes.new("Grid")
points.from_pydata([(i % 16, 2 + i // 16, 0) for i in range(256)], [], [])
scatter = add("Scatter", points)
nodes = bpy.data.node_groups.new("Scatter", "GeometryNodeTree")
nodes.interface.new_socket(name="Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
nodes.interface.new_socket(name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
info = nodes.nodes.new("GeometryNodeObjectInfo")
info.inputs["Object"].default_value = source
info.inputs["As Instance"].default_value = True
instances = nodes.nodes.new("GeometryNodeInstanceOnPoints")
nodes.links.new(nodes.nodes.new("NodeGroupInput").outputs[0], instances.inputs["Points"])
nodes.links.new(info.outputs["Geometry"], instances.inputs["Instance"])
nodes.links.new(instances.outputs[0], nodes.nodes.new("NodeGroupOutput").inputs[0])
scatter.modifiers.new("Scatter", "NODES").node_group = nodes

coords = []
for item in bpy.context.evaluated_depsgraph_get().object_instances:
    if item.object.type == "MESH" and len(item.object.data.polygons) == 2:
        coords.append(tuple(item.matrix_world.translation))
assert len(set(coords)) == len(coords) == 272, len(coords)


def inspect(path):
    stage = Usd.Stage.Open(str(path))
    prims = list(stage.Traverse())
    meshes = [UsdGeom.Mesh(p) for p in prims if p.IsA(UsdGeom.Mesh)]
    first = next(m for m in meshes if m.GetPointsAttr().Get())
    attributes = {}
    for attr in first.GetPrim().GetAttributes():
        if attr.GetName().startswith(("primvars:", "normals")) and attr.HasAuthoredValue():
            value = attr.Get()
            attributes[attr.GetName()] = [str(attr.GetTypeName()), attr.GetMetadata("interpolation"),
                                          len(value), str(value[0]), str(value[-1])]
    return dict(bytes=path.stat().st_size, prims=len(prims), meshes=len(meshes),
                instances=sum(p.IsInstance() for p in prims),
                references=sum(p.HasAuthoredReferences() for p in prims),
                point_counts=[len(UsdGeom.PointInstancer(p).GetPositionsAttr().Get())
                              for p in prims if p.IsA(UsdGeom.PointInstancer)],
                first_mesh=attributes)


summary = {"placements": len(coords), "usd_version": Usd.GetVersion()}
for enabled in (False, True):
    path = out / ("refs.usdc" if enabled else "flat.usdc")
    bpy.ops.wm.usd_export(filepath=str(path), use_instancing=enabled, export_materials=False,
                          export_normals=True, export_mesh_colors=True, evaluation_mode="VIEWPORT")
    summary[path.name] = inspect(path)

# Isolate appearance mapping from instance regrouping.
patched = Usd.Stage.Open(str(out / "refs.usdc"))
for prim in patched.TraverseAll():
    if not prim.IsA(UsdGeom.Mesh) or prim.IsInstanceProxy():
        continue
    layer = UsdGeom.PrimvarsAPI(prim).GetPrimvar("Paint")
    if layer and layer.HasValue():
        colors = layer.ComputeFlattened()
        geom = UsdGeom.Mesh(prim)
        geom.CreateDisplayColorPrimvar(layer.GetInterpolation()).Set([tuple(c)[:3] for c in colors])
        geom.CreateDisplayOpacityPrimvar(layer.GetInterpolation()).Set([c[3] for c in colors])
patched.GetRootLayer().Export(str(out / "mapped.usdc"))
summary["mapped.usdc"] = inspect(out / "mapped.usdc")

# Controlled authoring. Identity prototype and translation-only instances.
path = out / "packed.usdc"
stage = Usd.Stage.CreateNew(str(path))
UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
UsdGeom.SetStageMetersPerUnit(stage, 1.0)
stage.SetDefaultPrim(UsdGeom.Xform.Define(stage, "/World").GetPrim())
pi = UsdGeom.PointInstancer.Define(stage, "/World/Tiles")
tile = UsdGeom.Mesh.Define(stage, "/World/Tiles/Tile")
tile.CreatePointsAttr([tuple(v.co) for v in mesh.vertices])
tile.CreateFaceVertexCountsAttr([3, 3])
tile.CreateFaceVertexIndicesAttr([loop.vertex_index for loop in mesh.loops])
tile.CreateSubdivisionSchemeAttr("none")
tile.CreateNormalsAttr([tuple(n.vector) for n in mesh.corner_normals])
tile.SetNormalsInterpolation("faceVarying")
paint = [tuple(c.color) for c in mesh.color_attributes["Paint"].data]
tile.CreateDisplayColorPrimvar("faceVarying").Set([c[:3] for c in paint])
tile.CreateDisplayOpacityPrimvar("faceVarying").Set([c[3] for c in paint])
pi.CreatePrototypesRel().SetTargets([tile.GetPath()])
pi.CreateProtoIndicesAttr([0] * len(coords))
pi.CreatePositionsAttr(coords)
pi.CreateIdsAttr(list(range(len(coords))))
stage.GetRootLayer().Save()
summary[path.name] = inspect(path)
(out / "blender.json").write_text(json.dumps(summary, indent=2))

rig = add("Rig")
for frame, x in [(101, 0), (112, 1.3)]:
    rig.location.x = x
    rig.keyframe_insert("location", frame=frame)
cams = []
for name, pos in [("CamA", (1, -8, 3)), ("CamB", (8, -9, 4))]:
    cam = add(name, bpy.data.cameras.new(name))
    cam.parent = rig
    cam.location = pos
    cam.data.sensor_fit = "HORIZONTAL"
    cam.data.sensor_width = 36
    if name == "CamB":
        cam.data.shift_x, cam.data.shift_y = 0.075, -0.035
    target = add("Target")
    target.location = (4, 1, 0.3)
    constraint = cam.constraints.new("TRACK_TO")
    constraint.target = target
    constraint.track_axis = "TRACK_NEGATIVE_Z"
    constraint.up_axis = "UP_Y"
    for frame, lens in [(101, 32), (112, 51)]:
        cam.data.lens = lens
        cam.data.keyframe_insert("lens", frame=frame)
    cams.append(cam)
scene.camera = cams[0]
for frame, camera in [(101, cams[0]), (106, cams[1]), (110, cams[0])]:
    scene.timeline_markers.new(camera.name, frame=frame).camera = camera

# World conversion to match UE's Z-up USD path. Camera basis = forward, right, up.
def ue(v, scale=1):
    return [v.x * scale, -v.y * scale, v.z * scale]


landmarks = [Vector(v) for v in [(2, 0, 0), (4, 1, 0.6), (5, 1, 0), (3, 2, 1), (6, 3, 0.6)]]
data = dict(rate=[24000, 1001], size=[1920, 1080], sensor=36,
            landmarks=[ue(v, 100) for v in landmarks], frames=[], positions=[ue(Vector(v), 100) for v in coords])
for frame in range(scene.frame_start, scene.frame_end + 1):
    scene.frame_set(frame)
    camera = scene.camera.evaluated_get(bpy.context.evaluated_depsgraph_get())
    matrix = camera.matrix_world
    x, y, z = matrix.to_3x3().normalized().col
    pixels = []
    for point in landmarks:
        p = world_to_camera_view(scene, camera, point)
        assert p.z > 0
        pixels.append([p.x * 1920, (1 - p.y) * 1080])
    data["frames"].append(dict(frame=frame, name=scene.camera.name, origin=ue(matrix.translation, 100),
                               shift=[camera.data.shift_x, camera.data.shift_y],
                               forward=ue(-z), right=ue(x), up=ue(y), lens=camera.data.lens, pixels=pixels))
(out / "shots.json").write_text(json.dumps(data, indent=2))
print(summary)
print([f["name"] for f in data["frames"]])
