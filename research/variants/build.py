"""Generate independent witnesses from Blender's evaluated viewport geometry."""
import json
from pathlib import Path
import sys

import bpy
from pxr import Usd, UsdGeom

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "geometry"))
from export_mapped import publish

lab = Path(sys.argv[-1])
bpy.ops.wm.read_factory_settings(use_empty=True)
root = bpy.context.scene.collection


def add(name, data, x, collection=root):
    obj = bpy.data.objects.new(name, data)
    collection.objects.link(obj)
    obj.location.x = x
    return obj


def instance(name, collection, x, parent=root):
    obj = add(name, None, x, parent)
    obj.instance_type = "COLLECTION"
    obj.instance_collection = collection


tile = bpy.data.meshes.new("Tile")
tile.from_pydata([(0, 0, 0), (.75, 0, 0), (0, .5, 0)], [], [(0, 1, 2)])
tile.update()
uv = tile.uv_layers.new(name="UVMap")
for loop, value in zip(uv.data, [(0, 0), (1, 0), (0, 1)]):
    loop.uv = value
paint = tile.color_attributes.new("Paint", "FLOAT_COLOR", "CORNER")
for c in paint.data:
    c.color = (1, 0, 0, 1)
for name, color in (("Warm", (1, .25, 0, 1)), ("Cool", (0, .25, 1, 1))):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = color
    mat.node_tree.nodes.get("Principled BSDF").inputs["Base Color"].default_value = color
tile.materials.append(bpy.data.materials["Warm"])
source = add("Source", tile, 0)
add("AltD", tile, 2)
for i, strength in enumerate((.25, .75)):
    obj = add(f"Mod{i}", tile, 4)
    mod = obj.modifiers.new("Offset", "DISPLACE")
    mod.direction, mod.mid_level, mod.strength = "Z", 0, strength
add("UV", tile.copy(), 6).data.uv_layers.active.data[0].uv = (.25, .5)
add("Color", tile.copy(), 6).data.color_attributes["Paint"].data[0].color = (0, 1, 0, 1)
slot = add("Material", tile, 6).material_slots[0]
slot.link = "OBJECT"
slot.material = bpy.data.materials["Cool"]
inner, outer = [bpy.data.collections.new(n) for n in ("Inner", "Outer")]
inner.instance_offset = (.25, .5, 0)
outer.instance_offset = (.5, 0, .25)
add("Leaf", tile, 1, inner)
instance("Branch", inner, 1, outer)
instance("Nested", outer, 8)
instance("NestedB", outer, 10)


def scatter(name, x, realize):
    obj = add(name, tile.copy(), x)
    tree = bpy.data.node_groups.new(name, "GeometryNodeTree")
    for direction in ("INPUT", "OUTPUT"):
        tree.interface.new_socket(name="Geometry", in_out=direction, socket_type="NodeSocketGeometry")
    new, link = tree.nodes.new, tree.links.new
    info = new("GeometryNodeObjectInfo")
    info.inputs["Object"].default_value = source
    info.inputs["As Instance"].default_value = True
    line = new("GeometryNodeMeshLine")
    line.inputs["Count"].default_value = 2
    line.inputs["Start Location"].default_value = (1, 0, 0)
    line.inputs["Offset"].default_value = (1, 0, 0)
    points = new("GeometryNodeInstanceOnPoints")
    link(line.outputs[0], points.inputs["Points"])
    link(info.outputs["Geometry"], points.inputs["Instance"])
    join = new("GeometryNodeJoinGeometry")
    link(new("NodeGroupInput").outputs[0], join.inputs[0])
    link(points.outputs[0], join.inputs[0])
    out = join.outputs[0]
    if realize:
        node = new("GeometryNodeRealizeInstances")
        link(out, node.inputs[0])
        out = node.outputs[0]
    link(out, new("NodeGroupOutput").inputs[0])
    obj.modifiers.new(name, "NODES").node_group = tree


scatter("Mixed", 14, False)
scatter("Realized", 18, True)
expected = []
for item in bpy.context.evaluated_depsgraph_get().object_instances:
    obj = item.object
    if obj.type != "MESH":
        continue
    mesh = obj.data
    for face in mesh.polygons:
        corners = []
        for i in face.loop_indices:
            x, y, z = item.matrix_world @ mesh.vertices[mesh.loops[i].vertex_index].co
            u, v = mesh.uv_layers.active.data[i].uv
            rgb = mesh.color_attributes["Paint"].data[i].color[:3]
            corners.append([100*x, -100*y, 100*z, u, 1-v, *rgb])
        expected.append(dict(group=item.parent.name if item.is_instance else obj.name,
                             material=obj.material_slots[face.material_index].material.name,
                             corners=sorted(corners)))
assert len(expected) == 15
(lab / "expected.json").write_text(json.dumps(expected, indent=2))
publish(lab / "variants.usdc", materials=True)
stage = Usd.Stage.Open(str(lab / "variants.usdc"))
instancers = [p for p in stage.Traverse() if p.IsA(UsdGeom.PointInstancer)]
assert len(instancers) == 1 and instancers[0].GetParent().GetName() == "Mixed"
assert len(UsdGeom.PointInstancer(instancers[0]).GetPositionsAttr().Get()) == 2
(lab / "stage.usda").write_text(stage.GetRootLayer().ExportToString())
