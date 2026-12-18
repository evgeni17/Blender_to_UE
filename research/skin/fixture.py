import bpy


def build(scene):
    def add(name, data):
        obj = bpy.data.objects.new(name, data)
        scene.collection.objects.link(obj)
        return obj

    rig = add("Armature", bpy.data.armatures.new("Bones"))
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    for i, name in enumerate(("Root", "Tip")):
        bone = rig.data.edit_bones.new(name)
        bone.head, bone.tail = (0, 0, i), (0, 0, i+1)
        if i:
            bone.parent = rig.data.edit_bones["Root"]
            bone.use_connect = True
    bpy.ops.object.mode_set(mode="OBJECT")
    mesh = bpy.data.meshes.new("Strip")
    mesh.from_pydata([(x, .1, z) for z in (0, 1, 2) for x in (-.2, .2)], [],
                     [(0, 1, 3, 2), (2, 3, 5, 4)])
    mesh.update()
    uv = mesh.uv_layers.new(name="UVMap")
    for loop in mesh.loops:
        v = mesh.vertices[loop.vertex_index].co
        uv.data[loop.index].uv = (v.x+.5,v.z*.5)
    obj = add("Strip", mesh)
    obj.parent = rig
    obj.modifiers.new("Skin", "ARMATURE").object = rig
    for i, name in enumerate(("Root", "Tip")):
        group = obj.vertex_groups.new(name=name)
        group.add([i*4, i*4+1], 1, "REPLACE")
        group.add([2, 3], .5, "REPLACE")
    root, tip = rig.pose.bones["Root"], rig.pose.bones["Tip"]
    tip.rotation_mode = "XYZ"
    for f, angle in [(1, 0), (5, 1.1), (9, -.45)]:
        root.location.x = .025*(f-1)
        root.keyframe_insert("location", frame=f)
        tip.rotation_euler.z = angle
        tip.keyframe_insert("rotation_euler", frame=f)
    array = add("Copies", mesh.copy())
    mod = array.modifiers.new("Copies", "ARRAY")
    mod.use_relative_offset = False
    mod.use_constant_offset = True
    mod.constant_offset_displace = (1, 0, 0)
    for f, count in [(1, 1), (4, 1), (5, 2), (9, 2)]:
        mod.count = count
        mod.keyframe_insert("count", frame=f)
    return rig, obj, root, tip, array
