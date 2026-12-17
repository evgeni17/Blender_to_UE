import bpy


def build_tiles(scene):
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
    return mesh
