import json
from pathlib import Path
import sys

import bpy
from pxr import Usd, UsdGeom

base = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(base), str(base.parent / "geometry")]
from export_packed import identity, publish, split_transform
from mathutils import Matrix, Quaternion
from tile_fixture import build_tiles

lab = Path(sys.argv[-1])

# Normalization hides the scale error of this half-precision rotation.
q = Quaternion((.939453125, 0, 0, .34228515625)).normalized()
matrix = q.to_matrix().to_4x4() @ Matrix.Scale(.01, 4)
bake, _, _ = split_transform(matrix, 1800)
assert bake == matrix.to_3x3()


def axes(v, scale):
    return [v.x*scale, -v.y*scale, v.z*scale]


def measure(name, cell=0):
    expected = {}
    for item in bpy.context.evaluated_depsgraph_get().object_instances:
        if item.object.type != "MESH" or not item.object.data.polygons:
            continue
        mesh = item.object.data
        matrix = item.matrix_world
        normal = matrix.to_3x3().inverted().transposed()
        corners = []
        for loop in mesh.loops:
            point = matrix @ mesh.vertices[loop.vertex_index].co
            n = (normal @ mesh.corner_normals[loop.index].vector).normalized()
            corners.append([axes(point, 100), axes(n, 1)])
        uid = identity(item)
        assert uid not in expected
        expected[uid] = dict(name=item.object.name, corners=corners)
    path = lab / (name + ".usdc")
    count, total = publish(path, "Paint", cell)
    stage = Usd.Stage.Open(str(path))
    groups = {str(p.GetPath()): list(UsdGeom.PointInstancer(p).GetIdsAttr().Get())
              for p in stage.Traverse() if p.IsA(UsdGeom.PointInstancer)}
    ids = [i for group in groups.values() for i in group]
    assert len(groups) == count and len(ids) == total == len(expected) and set(ids) == expected.keys()
    (lab / (name + ".json")).write_text(json.dumps(dict(expected=expected, groups=groups)))
    print(name, count, total)
    return expected, count


bpy.ops.wm.read_factory_settings(use_empty=True)
mesh = build_tiles(bpy.context.scene)
expected, count = measure("tiles")
assert count == 1 and len(expected) == 272
bpy.data.objects["Linked"].location.z += .5
again, _ = measure("moved")
assert expected.keys() == again.keys() and sum(expected[k] != again[k] for k in expected) == 1

# Reuse the split normals from the baseline in a separate scene.
scene = bpy.data.scenes.new("Transforms")
bpy.context.window.scene = scene


def add(name, x, data=mesh, parent=None):
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    obj.parent = parent
    obj.location.x = x
    return obj


add("Rotated", 1).rotation_euler = (.18, -.35, .57)
add("Scaled", 3).scale = (2, .8, 1.4)
mirror = add("Mirror", 5)
mirror.scale = (-1, 1, 1)
mirror.rotation_euler.z = .3
parent = add("Parent", 8, None)
parent.rotation_euler.z = .42
parent.scale = (2, 1, .6)
add("Shear", 1, parent=parent).rotation_euler.y = .8
add("Nested", 3, parent=parent)
mesh.materials.append(bpy.data.materials.new("Base"))
slot = add("Override", 17).material_slots[0]
slot.link = "OBJECT"
slot.material = bpy.data.materials.new("Other")
add("Far", 24)
color = add("Green", 12, mesh.copy())
for value in color.data.color_attributes["Paint"].data:
    value.color = (0, 1, 0, 1)
uv = add("UV", 13, mesh.copy()).data.uv_layers.new(name="UVMap")
for loop in uv.data:
    loop.uv = (.25, .75)
variants, groups = measure("variants", 20)
assert len(variants) == 9 and groups == 7, groups


# Reject singular transforms and conflicting source keys before writing the file.
def reject(reason):
    target = lab / "invalid.usdc"
    try:
        publish(target, "Paint")
    except ValueError as exc:
        assert reason in str(exc) and not target.exists(), exc
    else:
        raise AssertionError(reason)


color.scale.z = 0
reject("Singular")
color.scale.z = 1
color["b2ue_id"] = "clash"
mirror["b2ue_id"] = "clash"
reject("Duplicate")

# Explicit keys survive a rename as well as a transform edit.
mirror["b2ue_id"] = "mirror-id"
def mirror_key():
    return next(identity(item) for item in bpy.context.evaluated_depsgraph_get().object_instances
                if item.object.original == mirror)


before = mirror_key()
mirror.name = "Renamed"
assert mirror_key() == before
