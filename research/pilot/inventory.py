"""Read original datablocks only. Never change time or evaluate instances."""
from collections import Counter
import json
from pathlib import Path
import sys

import bpy
import numpy as np


def name(item):
    return getattr(item, "name_full", item.name) if item else None


def animation(obj):
    anim = obj.animation_data
    if not anim:
        return {}
    action = anim.action
    curves = [curve for layer in action.layers for strip in layer.strips
              for bag in strip.channelbags if bag.slot == anim.action_slot
              for curve in bag.fcurves] if action else []
    return dict(action=name(action), channels=len(curves),
                pose_channels=sum(c.data_path.startswith("pose.bones[") for c in curves),
                drivers=len(anim.drivers),
                nla=[dict(mute=t.mute, clips=[name(s.action) for s in t.strips]) for t in anim.nla_tracks])


def mesh_info(mesh):
    coords = np.empty(3 * len(mesh.vertices), dtype=np.float32)
    mesh.vertices.foreach_get("co", coords)
    size = np.ptp(coords.reshape(-1, 3), axis=0).tolist() if coords.size else None
    return dict(vertices=len(mesh.vertices), edges=len(mesh.edges), faces=len(mesh.polygons),
                corners=len(mesh.loops), local_size_bu=size, missing=mesh.is_missing,
                colors=[dict(name=a.name, domain=a.domain, type=a.data_type) for a in mesh.color_attributes],
                active_color=name(mesh.color_attributes.active_color),
                shape_keys=bool(mesh.shape_keys))


def object_info(obj):
    info = dict(type=obj.type, data=name(obj.data), parent=name(obj.parent), library=name(obj.library),
                collections=[name(c) for c in obj.users_collection], missing=obj.is_missing,
                animation=animation(obj), instance=obj.instance_type,
                instance_collection=name(obj.instance_collection),
                modifiers=[dict(type=m.type, viewport=m.show_viewport, render=m.show_render,
                                group=name(getattr(m, "node_group", None)),
                                target=name(getattr(m, "object", None))) for m in obj.modifiers],
                hide_render=obj.hide_render, hide_viewport=obj.hide_viewport)
    if obj.type == "ARMATURE":
        info.update(bones=len(obj.data.bones), constrained_bones=sum(bool(b.constraints) for b in obj.pose.bones))
    if obj.type == "LIGHT":
        light = obj.data
        info.update(kind=light.type, energy=light.energy, color=list(light.color),
                    light_animation=animation(light))
    return info


def collection_info(collection):
    return dict(children=[name(c) for c in collection.children], direct=len(collection.objects),
                recursive=len(collection.all_objects), hide_render=collection.hide_render,
                hide_viewport=collection.hide_viewport,
                meshes=Counter(name(o.data) for o in collection.all_objects if o.type == "MESH"))


def exclusions(layer):
    if layer.exclude:
        yield name(layer.collection)
    else:
        for child in layer.children:
            yield from exclusions(child)


def shading(data):
    return dict(mode=data.type, color=data.color_type, light=data.light,
                studio=data.studio_light, shadows=data.show_shadows, cavity=data.show_cavity)


def scene_info(scene):
    r = scene.render
    seq = scene.sequence_editor
    return dict(start=scene.frame_start, end=scene.frame_end, current=scene.frame_current,
                fps=[r.fps, r.fps_base], resolution=[r.resolution_x, r.resolution_y, r.resolution_percentage],
                pixel_aspect=[r.pixel_aspect_x, r.pixel_aspect_y], unit_scale=scene.unit_settings.scale_length,
                camera=name(scene.camera), world=name(scene.world), engine=r.engine,
                workbench=shading(scene.display.shading), transform=scene.view_settings.view_transform,
                markers=[dict(frame=m.frame, label=m.name, camera=name(m.camera))
                         for m in sorted(scene.timeline_markers, key=lambda x: x.frame)],
                vse=None if not seq else [dict(type=s.type, channel=s.channel, start=s.frame_final_start,
                                               end_exclusive=s.frame_final_end) for s in seq.strips_all],
                layers={v.name:dict(excluded=list(exclusions(v.layer_collection)), objects=[name(o) for o in v.objects])
                        for v in scene.view_layers},
                root=collection_info(scene.collection), objects=[name(o) for o in scene.objects])


def library_info(lib):
    path = Path(bpy.path.abspath(lib.filepath, library=lib.parent))
    return dict(path=lib.filepath, packed=bool(lib.packed_file), exists=path.is_file(),
                missing=lib.is_missing, parent=name(lib.parent),
                users=Counter(x.id_type for x in lib.users_id),
                missing_users=Counter(x.id_type for x in lib.users_id if x.is_missing))


def collect():
    d = bpy.data
    return dict(blender=bpy.app.version_string, saved_version=list(d.version),
                active_scene=name(bpy.context.scene), active_layer=bpy.context.view_layer.name,
                screen=name(bpy.context.screen),
                viewport_visible=[name(o) for o in bpy.context.view_layer.objects if o.visible_get()],
                scenes={name(s):scene_info(s) for s in d.scenes},
                collections={name(c):collection_info(c) for c in d.collections},
                objects={name(o):object_info(o) for o in d.objects},
                meshes={name(m):mesh_info(m) for m in d.meshes},
                libraries={name(lib):library_info(lib) for lib in d.libraries},
                actions=len(d.actions), armatures=len(d.armatures),
                particles=len(d.particles), caches=len(d.cache_files),
                groups={name(g):dict(type=g.type, nodes=Counter(n.bl_idname for n in g.nodes))
                        for g in d.node_groups},
                views=[dict(screen=s.name, **shading(a.spaces.active.shading))
                       for s in d.screens for a in s.areas if a.type == "VIEW_3D"])


if __name__ == "__main__":
    assert bpy.app.background
    out = Path(sys.argv[-1])
    out.write_text(json.dumps(collect(), ensure_ascii=False, allow_nan=False, indent=2) + "\n")
