"""Read-only inventory. Camera export remains the authority for blocking errors."""
from collections import Counter
from pathlib import Path

import bpy

from .export_blender import centimeters_per_unit


def external_files():
    for owner, paths in bpy.data.file_path_map().items():
        if owner.is_missing:
            yield 'WARNING', f"{owner.name_full} отсутствует в библиотеке. Восстановите исходный ID и перезагрузите библиотеку"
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
                yield 'INFO', f"{label} — шаблон пути {raw}. Проверьте файлы вручную"
            elif not path.exists():
                yield 'WARNING', f"{label} — файл {path} не найден. Укажите новый путь или восстановите файл"
            elif library:
                yield 'INFO', f"{label} — библиотека {path}"


def inventory(scene):
    render = scene.render
    scale = centimeters_per_unit(scene)
    markers = list(scene.timeline_markers)
    bound = sum(m.camera is not None for m in markers)
    cameras = sum(o.type == 'CAMERA' for o in scene.objects)
    editor = scene.sequence_editor
    strips = len(editor.strips_all) if editor else 0
    yield 'INFO', (f"{scene.name_full} | {scene.unit_settings.system}, {scale:g} см/ед. | "
                   f"{render.fps}/{render.fps_base:.7g} кадр/с | камер — {cameras} | "
                   f"маркеров с камерой — {bound}/{len(markers)} | полос VSE — {strips} | "
                   f"библиотек — {len(bpy.data.libraries)}")
    if scene.unit_settings.system == 'NONE':
        yield 'INFO', f"{scene.name_full} — единицы не заданы. Проверьте, что единица Blender соответствует метру"
    if strips and not render.use_sequencer:
        yield 'INFO', f"{scene.name_full} — видеомонтаж отключён. Включите его для проверки пересечений полос"
    yield from external_files()
    for obj in scene.objects:
        for mod in obj.modifiers:
            name = f"{obj.name_full} / {mod.name} ({mod.type})"
            if mod.type == 'NODES' and not mod.node_group:
                yield 'WARNING', f"{name} — группа узлов не задана. Назначьте группу или удалите модификатор"
            if mod.show_viewport != mod.show_render:
                yield 'WARNING', f"{name} — видимость в окне просмотра и при рендере различается. Согласуйте настройки перед запеканием"
            yield 'INFO', f"{name} — экспортируйте геометрию с учётом модификаторов отдельно"
        if obj.instance_type != 'NONE':
            if obj.instance_type == 'COLLECTION' and not obj.instance_collection:
                yield 'WARNING', f"{obj.name_full} — назначьте коллекцию для экземпляров"
            yield 'INFO', f"{obj.name_full} — тип экземпляров {obj.instance_type}. Перенесите их размещение отдельно"
        for attr in getattr(obj.data, "color_attributes", ()):
            yield 'INFO', (f"{obj.name_full} / {attr.name} ({attr.domain}, {attr.data_type}) "
                           "не входит в монтаж. Сохраните слой при экспорте геометрии")
    instances = Counter()
    for item in bpy.context.evaluated_depsgraph_get().object_instances:
        if item.is_instance:
            parent = item.parent
            instances[parent.name_full if parent else scene.name_full] += 1
    for name, count in instances.items():
        yield 'INFO', f"{name} — экземпляров на кадре {scene.frame_current} — {count}. Проверьте их размещение отдельно"
