"""Partition visible meshes and bake the camera interval including its end boundary."""
from contextlib import contextmanager
import hashlib
import json

import bpy

from .export_skin import export_skin
from .names import latin, slug


def animated(obj):
    while obj:
        if obj.animation_data or obj.constraints or obj.rigid_body or obj.parent_type == 'BONE':
            return True
        obj = obj.parent
    return False


def partition():
    rigs, cache = {}, []
    for obj in bpy.context.visible_objects:
        if obj.type != "MESH":
            continue
        mods = [m for m in obj.modifiers if m.show_viewport or m.show_render]
        arms = [m for m in mods if m.type == 'ARMATURE' and m.object]
        if len(arms) == len(mods) == 1:
            mod = arms[0]
            rig = mod.object
            if (not obj.data.shape_keys and not mod.use_deform_preserve_volume
                    and mod.use_vertex_groups and not mod.use_bone_envelopes and not mod.vertex_group
                    and mod.show_viewport and mod.show_render and rig.visible_get()
                    and not rig.library and all(b.bbone_segments == 1 for b in rig.data.bones)):
                rigs.setdefault(rig, []).append(obj)
                continue
        if (arms or obj.data.shape_keys or animated(obj) or obj.data.animation_data
                or any(m.type in {'CLOTH', 'SOFT_BODY', 'MESH_SEQUENCE_CACHE', 'MESH_CACHE', 'NODES'}
                       for m in mods)):
            cache.append(obj)
    return rigs, cache


@contextmanager
def export_names(objects, rigs):
    # FBX and Alembic read names directly from Blender. Restore them before saving IDs.
    renamed = []
    def rename(item):
        if item and latin(item.name) != item.name:
            if getattr(item, "library", None):
                raise ValueError(f"Для транслитерации сделайте ресурс локальным — {item.name}")
            renamed.append((item, item.name))
            item.name = slug(item.name)
            if latin(item.name) != item.name:
                raise ValueError(f"Нельзя переименовать ресурс — {item.name}")

    try:
        for obj in sorted(objects, key=lambda o: o.name):
            rename(obj)
            rename(obj.data)
            for slot in obj.material_slots:
                rename(slot.material)
        for rig in rigs:
            rename(rig)
            rename(rig.data)
            for bone in rig.data.bones:
                rename(bone)
        yield
    finally:
        for item, name in reversed(renamed):
            item.name = name


def bake(directory, data, world_bake):
    rigs, cache = partition()
    objects = set(cache).union(*rigs.values())
    if not objects:
        return set()
    with export_names(objects, {} if world_bake else rigs):
        return _bake(directory, data, world_bake, rigs, cache, objects)


def _bake(directory, data, world_bake, rigs, cache, objects):
    scene = bpy.context.scene
    timeline = data["timeline"]
    first, end = timeline["start_frame"], timeline["end_frame_exclusive"]
    if first < 0 or end > 1048574:
        raise ValueError("Для анимации нужен неотрицательный диапазон с запасом одного кадра")
    if bpy.context.mode != "OBJECT" or scene.unit_settings.scale_length != 1:
        raise ValueError("Для анимации нужны Object Mode и масштаб 1 м на единицу")
    directory.mkdir()
    selected = list(bpy.context.selected_objects)
    active = bpy.context.view_layer.objects.active
    frame, sub, camera = scene.frame_current, scene.frame_subframe, scene.camera
    start, last = scene.frame_start, scene.frame_end
    files = []
    try:
        scene.frame_end = end
        scene.frame_start, scene.frame_end = first, end - 1
        if world_bake:
            from .evaluated import moving, export_world
            cache = moving(scene, cache, first, end)
            objects = set(cache).union(*rigs.values())
            if not objects:
                directory.rmdir()
                return set()
            scene.frame_set(frame, subframe=sub)
            if rigs:
                path = directory / "Skin_000.fbx"
                export_world(path, sorted(objects.difference(cache), key=lambda o: o.name), first, end-1)
                files.append(path)
                rigs = {}
        scene.frame_set(first)
        for i, (rig, meshes) in enumerate(rigs.items()):
            path = directory / f"Skin_{i:03d}.fbx"
            export_skin(path, rig, meshes)
            files.append(path)
        if cache:
            path = directory / "Deform.abc"
            bpy.ops.object.select_all(action="DESELECT")
            for obj in cache:
                obj.select_set(True)
            if set(bpy.context.selected_objects) != set(cache):
                raise ValueError("Проверьте доступность мешей Alembic для выделения")
            result = bpy.ops.wm.alembic_export(filepath=str(path), selected=True, start=first, end=end,
                triangulate=True, global_scale=100, flatten=True, face_sets=True, uvs=False,
                vcolors=False, normals=True, use_instancing=False, evaluation_mode='VIEWPORT')
            if result != {'FINISHED'}:
                raise RuntimeError("Alembic export failed")
            files.append(path)
    finally:
        scene.frame_end = last
        scene.frame_start, scene.frame_end = start, last
        scene.frame_set(frame, subframe=sub)
        scene.camera = camera
        bpy.ops.object.select_all(action="DESELECT")
        for obj in selected:
            obj.select_set(True)
        bpy.context.view_layer.objects.active = active
    hashes = {}
    for path in files:
        with path.open("rb") as stream:
            hashes[path.name] = hashlib.file_digest(stream, "sha256").hexdigest()
    colors = {slot.material.name: list(slot.material.diffuse_color) for obj in objects
              for slot in obj.material_slots if slot.material}
    manifest = dict(version=1, scene_id=data["scene_id"], timeline=timeline, files=hashes, colors=colors)
    (directory / "motion.json").write_text(json.dumps(manifest, allow_nan=False), encoding="utf-8")
    return objects
