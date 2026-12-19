"""Bake multiple rigs in world space and write evaluated static meshes with NumPy."""
import hashlib
import bpy
import numpy as np
from mathutils import Matrix, Vector
from pxr import Gf, Usd, UsdGeom, Vt

from .display_color import _values, read_colors
from .export_skin import export_skin
from .export_packed import identity


def signature(obj):
    matrix = obj.matrix_world.copy()
    if not obj.modifiers and not obj.data.animation_data:
        return matrix
    mesh = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
    digest = hashlib.sha256(_values(mesh.vertices, "co", 3, np.float32))
    digest.update(_values(mesh.loops, "vertex_index", 1, np.int32))
    return matrix, digest.digest()


def moving(scene, objects, first, end):
    pending = {}
    for obj in objects:
        # Keep procedural attachments with their skinned parent even when
        # viewport evaluation exposes no change in their own control mesh.
        attached = (obj.parent and any(m.type == 'NODES' for m in obj.modifiers)
                    and any(m.type == 'ARMATURE' for m in obj.parent.modifiers))
        if not attached and not obj.data.shape_keys and not any(m.type == 'ARMATURE' for m in obj.modifiers):
            pending[obj] = signature(obj)
    for frame in range(first, end):
        if not pending:
            break
        scene.frame_set(frame)
        pending = {obj: value for obj, value in pending.items() if signature(obj) == value}
    return [obj for obj in objects if obj not in pending]


def export_world(path, objects, first, last):
    scene = bpy.context.scene
    out = bpy.data.scenes.new("B2UE Motion")
    out.frame_start, out.frame_end = first, last
    out.render.fps, out.render.fps_base = scene.render.fps, scene.render.fps_base
    try:
        _bake(path, scene, out, objects, first, last)
    finally:
        if bpy.context.mode == "EDIT_ARMATURE":
            bpy.ops.object.mode_set(mode="OBJECT")
        bpy.context.window.scene = scene
        ids = [out, *out.objects, *(o.data for o in out.objects)]
        ids.extend(o.animation_data.action for o in out.objects if o.animation_data and o.animation_data.action)
        bpy.data.batch_remove(ids=ids)


def _bake(path, scene, out, objects, first, last):
    bind, channels, parts = {}, {}, []
    def joint(obj, bone):
        key = obj, bone
        if key not in channels:
            channels[key] = "J%03d" % len(channels)
            pose = obj.matrix_world.copy()
            if bone:
                pose = pose @ obj.data.bones[bone].matrix_local
            bind[key] = pose
        return channels[key]


    for i, obj in enumerate(objects):
        mod = next((m for m in obj.modifiers if m.type == "ARMATURE"), None)
        mesh = obj.data.copy()
        mesh.transform(obj.matrix_world)
        item = bpy.data.objects.new(f"Part{i:03d}",mesh)
        out.collection.objects.link(item)
        # Copy weight assignments before replacing the object's vertex groups.
        groups = {}
        for vertex in obj.data.vertices:
            weights = []
            if mod:
                for g in vertex.groups:
                    bone = obj.vertex_groups[g.group].name
                    if g.weight > 0 and bone in mod.object.data.bones and mod.object.data.bones[bone].use_deform:
                        weights.append((joint(mod.object, bone),g.weight))
            if not weights:
                weights = [(joint(obj, None),1.)]
            for label, weight in weights:
                groups.setdefault(label,[]).append((vertex.index,weight))
        item.vertex_groups.clear()
        for label, values in groups.items():
            group = item.vertex_groups.new(name=label)
            for index, weight in values:
                group.add([index],weight,"REPLACE")
        parts.append(item)

    frames = range(first,last+2)
    data = np.empty((len(channels),len(frames),10),dtype=np.float32)
    offsets = {k:mat.inverted() @ Matrix.Translation(mat.translation) for k,mat in bind.items()}
    for index, frame in enumerate(frames):
        scene.frame_set(frame)
        for j,key in enumerate(channels):
            obj,bone = key
            current = obj.matrix_world
            if bone:
                current = current @ obj.pose.bones[bone].matrix
            pos, q, scale = (current @ offsets[key]).decompose()
            if index and np.dot(data[j,index-1,3:7],tuple(q)) < 0:
                q.negate()
            data[j,index] = (*tuple(pos-bind[key].translation), *tuple(q), *tuple(scale))
    bpy.context.window.scene = out
    rig = bpy.data.objects.new("BakedRig",bpy.data.armatures.new("BakedBones"))
    out.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    bones = rig.data.edit_bones
    parent = bones.new("Base")
    parent.tail = (0,1,0)
    for k,label in channels.items():
        bone = bones.new(label)
        bone.parent = parent
        bone.head = bind[k].translation
        bone.tail = bone.head + Vector((0,1,0))
    bpy.ops.object.mode_set(mode="OBJECT")
    action = bpy.data.actions.new("Playback")
    rig.animation_data_create().action = action
    for j,label in enumerate(channels.values()):
        for field, a, b in (("location",0,3),("rotation_quaternion",3,7),("scale",7,10)):
            for i in range(a,b):
                curve = action.fcurve_ensure_for_datablock(rig,f'pose.bones["{label}"].{field}',index=i-a)
                curve.keyframe_points.add(len(frames))
                curve.keyframe_points.foreach_set("co",np.column_stack((frames,data[j,:,i])).astype("f").ravel())
                curve.update()
    for item in parts:
        item.parent = rig
        mod = item.modifiers.new("Skin","ARMATURE")
        mod.object = rig
    out.frame_set(first)
    export_skin(path, rig, parts)


def vec(values):
    return Vt.Vec3fArray.FromNumpy(np.ascontiguousarray(values, dtype=np.float32))


def write_static(output, exclude):
    stage = Usd.Stage.CreateNew(str(output))
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1)
    stage.SetDefaultPrim(UsdGeom.Xform.Define(stage, "/World").GetPrim())
    seen = set()
    for item in bpy.context.evaluated_depsgraph_get().object_instances:
        ev = item.object
        if ev.type != "MESH" or not item.show_self or not ev.data.polygons:
            continue
        if not item.is_instance and ev.original in exclude:
            continue
        uid = identity(item)
        if uid in seen:
            raise ValueError("Duplicate placement ID")
        seen.add(uid)
        mesh = ev.data
        matrix = np.array(item.matrix_world, dtype=np.float64)
        linear = matrix[:3, :3]
        if np.linalg.cond(linear) >= 1e8:
            raise ValueError(f"{ev.name}: singular transform")
        geom = UsdGeom.Mesh.Define(stage, f"/World/Item_{uid}")
        geom.AddTranslateOp().Set(Gf.Vec3d(*matrix[:3, 3]))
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
        colors, domain, _ = read_colors(ev, fallback="MATERIAL")
        if domain == "uniform":
            colors = np.repeat(colors, counts, axis=0)
            domain = "faceVarying"
        geom.CreateDisplayColorPrimvar(domain).Set(vec(colors[:, :3]))
    meta = dict(b2ue_scene_id=bpy.context.scene["b2ue_scene_id"], b2ue_meshes=True, b2ue_empty=not seen)
    if exclude:
        with (output.parent / "Motion/motion.json").open("rb") as stream:
            meta["b2ue_motion"] = hashlib.file_digest(stream, "sha256").hexdigest()
    stage.GetRootLayer().customLayerData = meta
    stage.GetRootLayer().Save()
