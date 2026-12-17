import json
from pathlib import Path
import sys
import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from research.camera_import_fixture import new_scene
from research.camera_fixture import build_camera_rig
from camera.export_blender import build_publication
from geometry.export_motion import publish

lab = Path(sys.argv[-1])
scene = new_scene(24, 1.001, (1920, 1080))
build_camera_rig(scene, (101, 106, 110))


def add(name, mesh=None):
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    return obj


mesh = bpy.data.meshes.new("Triangle")
mesh.from_pydata([(0, 0, 0), (1, 0, 0), (0, 0, .5)], [], [(0, 1, 2)])
mesh.update()
parent = add("Parent")
a, b = add("A", mesh), add("B", mesh)
a.parent = b.parent = parent
a.location.x, b.location.x = 1, 2
source = add("Template", mesh)
points = bpy.data.meshes.new("Points")
points.from_pydata([(2, 1, 0), (4, 1, 0), (6, 1, 0)], [], [])
ids = points.attributes.new("b2ue_id", "INT", "POINT")
for i, v in enumerate(ids.data):
    v.value = (11, 22, 33)[i]
emitter = add("Scatter", points)
tree = bpy.data.node_groups.new("Scatter", "GeometryNodeTree")
for direction in ("INPUT", "OUTPUT"):
    tree.interface.new_socket(name="Geometry", in_out=direction, socket_type="NodeSocketGeometry")
new, link = tree.nodes.new, tree.links.new
sort = new("GeometryNodeSortElements")
sort.domain = "POINT"
link(new("NodeGroupInput").outputs[0], sort.inputs["Geometry"])
index = new("GeometryNodeInputIndex").outputs[0]
weight = new("ShaderNodeMath")
weight.operation = "MULTIPLY"
link(index, weight.inputs[0])
link(weight.outputs[0], sort.inputs["Sort Weight"])
info = new("GeometryNodeObjectInfo")
info.inputs["Object"].default_value = source
info.inputs["As Instance"].default_value = True
inst = new("GeometryNodeInstanceOnPoints")
link(sort.outputs[0], inst.inputs["Points"])
link(info.outputs["Geometry"], inst.inputs["Instance"])
select = new("ShaderNodeMath")
select.operation = "LESS_THAN"
link(index, select.inputs[0])
link(select.outputs[0], inst.inputs["Selection"])
link(inst.outputs[0], new("NodeGroupOutput").inputs[0])
emitter.modifiers.new("Scatter", "NODES").node_group = tree
for frame, reverse, count in [(101, 1, 3), (105, 1, 3), (106, -1, 2), (109, -1, 2), (110, 1, 3)]:
    for node, value in [(weight, reverse), (select, count)]:
        node.inputs[1].default_value = value
        node.inputs[1].keyframe_insert("default_value", frame=frame)
    for obj, hidden in ((a, reverse < 0), (b, reverse > 0)):
        obj.hide_render = hidden
        obj.keyframe_insert("hide_render", frame=frame)
for frame, x in [(101, 0), (112, 1)]:
    parent.location = (x, 0, .5*x)
    parent.rotation_euler.z = x*.9
    emitter.location.z = x
    for obj, prop in ((parent, "location"), (parent, "rotation_euler"), (emitter, "location")):
        obj.keyframe_insert(prop, frame=frame)
scene.frame_set(101)
package, _ = build_publication(scene)
(lab / "cameras.json").write_text(json.dumps(package))
publish(lab / "motion", [a, b], {emitter: source})
assert scene.frame_current == 101
expected = {}
for frame in range(101, 113):
    scene.frame_set(frame)
    deps = bpy.context.evaluated_depsgraph_get()
    current = {}
    def witness(uid, matrix):
        current[uid] = [[100*p.x, -100*p.y, 100*p.z] for p in (matrix @ v.co for v in mesh.vertices)]
    obj = b if 106 <= frame < 110 else a
    witness("object/" + obj.name, obj.evaluated_get(deps).matrix_world)
    order = []
    for item in deps.object_instances:
        if item.is_instance and item.parent.original == emitter:
            i = round(item.matrix_world.translation.x/2)*11
            order.append(i)
            witness(f"gn/Scatter/{i}", item.matrix_world)
    assert order == ([33, 22] if 106 <= frame < 110 else [11, 22, 33]), order
    expected[frame] = current
(lab / "reference.json").write_text(json.dumps(expected))

points.attributes["b2ue_id"].data[1].value = 11
points.update()
scene.frame_set(101)
try:
    publish(lab / "invalid", [a, b], {emitter: source})
except ValueError as exc:
    assert "duplicate b2ue_id" in str(exc) and not (lab / "invalid").exists(), exc
else:
    raise AssertionError("Accepted duplicate IDs")
