"""Read-only inventory. Camera export remains the authority for blocking errors."""
from collections import Counter
from pathlib import Path

import bpy

from .export_blender import centimeters_per_unit


def external_files():
    for owner, paths in bpy.data.file_path_map().items():
        if owner.is_missing:
            yield 'WARNING', f"{owner.name_full} is missing from its library. Restore the source ID and reload"
        if getattr(owner, "packed_file", None):
            continue
        library = isinstance(owner, bpy.types.Library)
        for raw in sorted(paths):
            if not raw or raw == "<builtin>":
                continue
            parent = owner.parent if library else owner.library
            path = Path(bpy.path.abspath(raw, library=parent))
            label = f"{owner.name_full} ({owner.id_type})"
            if "<UDIM>" in raw or "<UVTILE>" in raw or "#" in raw:
                yield 'INFO', f"{label} uses a file pattern {raw}. Verify individual files manually"
            elif not path.exists():
                yield 'WARNING', f"{label} missing {path}. Relink the file or restore it at this path"
            elif library:
                yield 'INFO', f"{label} linked from {path}"


def inventory(scene):
    render = scene.render
    scale = centimeters_per_unit(scene)
    markers = list(scene.timeline_markers)
    bound = sum(m.camera is not None for m in markers)
    cameras = sum(o.type == 'CAMERA' for o in scene.objects)
    editor = scene.sequence_editor
    strips = len(editor.strips_all) if editor else 0
    yield 'INFO', (f"{scene.name_full} | {scene.unit_settings.system}, {scale:g} cm/unit | "
                   f"{render.fps}/{render.fps_base:.7g} fps | {cameras} cameras | "
                   f"{bound}/{len(markers)} camera markers | {strips} VSE strips | "
                   f"{len(bpy.data.libraries)} libraries")
    if scene.unit_settings.system == 'NONE':
        yield 'INFO', f"{scene.name_full} has no units. Confirm that 1 Blender unit means 1 metre"
    if strips and not render.use_sequencer:
        yield 'INFO', f"{scene.name_full} Sequencer output is disabled. Enable it to check strip overlaps"
    yield from external_files()
    for obj in scene.objects:
        for mod in obj.modifiers:
            name = f"{obj.name_full} / {mod.name} ({mod.type})"
            if mod.type == 'NODES' and not mod.node_group:
                yield 'WARNING', f"{name} has no node group. Assign a group or remove the modifier"
            if mod.show_viewport != mod.show_render:
                yield 'WARNING', f"{name} visibility differs in viewport and render. Match visibility before baking"
            yield 'INFO', f"{name} geometry is omitted. Export evaluated geometry separately"
        if obj.instance_type != 'NONE':
            if obj.instance_type == 'COLLECTION' and not obj.instance_collection:
                yield 'WARNING', f"{obj.name_full} has no instance collection. Assign a collection"
            yield 'INFO', f"{obj.name_full} uses {obj.instance_type} instances. Transfer placements separately"
        for attr in getattr(obj.data, "color_attributes", ()):
            yield 'INFO', (f"{obj.name_full} / {attr.name} ({attr.domain}, {attr.data_type}) "
                           "is omitted. Preserve the layer in the geometry export")
    instances = Counter()
    for item in bpy.context.evaluated_depsgraph_get().object_instances:
        if item.is_instance:
            parent = item.parent
            instances[parent.name_full if parent else scene.name_full] += 1
    for name, count in instances.items():
        noun = "instance" if count == 1 else "instances"
        yield 'INFO', f"{name} generates {count} {noun} at frame {scene.frame_current}. Check placement export separately"
