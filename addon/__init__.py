"""Camera publication panel for Blender."""
from pathlib import Path
from .scenes import activated, export, sources

import bpy
from bpy.props import BoolProperty, EnumProperty, IntProperty, PointerProperty, StringProperty

from .diagnostics import inventory
from .export_blender import build_publication


class B2UE_Settings(bpy.types.PropertyGroup):
    directory: StringProperty(name="Папка", subtype="DIR_PATH", default="//publication/")
    all_scenes: BoolProperty(name="Все сцены с камерами", default=True,
        description="Отключите для публикации только активной сцены")
    world_bake: BoolProperty(default=True, name="Общий скелет в мировых координатах")
    motion: BoolProperty(default=True, name="Анимация мешей (FBX и Alembic)")
    custom: BoolProperty(name="Задать диапазон кадров")
    first: IntProperty(name="Начало", default=1, min=-1048574, max=1048574)
    last: IntProperty(name="Конец", default=250, min=-1048574, max=1048574)
    scope: EnumProperty(name="Камеры", items=[
        ("ALL", "Весь монтаж", "Все планы выбранного диапазона"),
        ("SELECTED", "Только выделенные", "Выделите все камеры, которые используются в выбранном диапазоне"),
    ])

    def options(self, context):
        return dict(frame_range=(self.first, self.last) if self.custom else None,
                    selected=set(context.selected_objects) if self.scope == "SELECTED" else None)


class B2UE_OT_check(bpy.types.Operator):
    bl_idname = "b2ue.check_scene"
    bl_label = "Проверить сцену"
    bl_description = "Проверить камеры и ресурсы сцены без записи файлов"

    def execute(self, context):
        scene = context.scene
        try:
            settings = scene.b2ue
            warnings = cameras = shots = 0
            changes = False
            scenes = sources(context, settings)
            for source in scenes:
                with activated(context, source):
                    for level, line in inventory(source):
                        self.report({level}, line)
                        warnings += level == 'WARNING'
                    data, pending = build_publication(source, **settings.options(context))
                    cameras += len(data["cameras"])
                    shots += len(data["shots"])
                    changes |= bool(pending)
        except (ValueError, RuntimeError, TypeError, OSError) as error:
            self.report({'ERROR'}, f"{context.scene.name_full} — {getattr(error, 'ru', error)}")
            return {'CANCELLED'}
        message = f"Сцен — {len(scenes)}, камер — {cameras}, планов — {shots}, предупреждений — {warnings}"
        if not bpy.data.filepath or not scene.is_editable:
            self.report({'WARNING'}, message + ". Перед публикацией сохраните сцену в доступный для записи файл .blend")
        else:
            self.report({'INFO'}, message + (". Для публикации нужно сохранить новые ID в .blend" if changes else ""))
        return {'FINISHED'}


class B2UE_OT_publish(bpy.types.Operator):
    bl_idname = "b2ue.publish_cameras"
    bl_label = "Опубликовать камеры"
    bl_description = "Опубликовать монтаж и выбранные данные сцены для Unreal Engine"
    include_geometry: BoolProperty(options={'SKIP_SAVE', 'HIDDEN'})
    save_ids: BoolProperty(default=True,
        name="Сохранить новые ID и все правки в .blend",
        description="Если нужны новые ID, Blender сохранит весь файл вместе с текущими изменениями",
        options={'SKIP_SAVE'})
    accept_changes: BoolProperty(
        name="Подтвердить изменения камер и планов",
        description="Разрешить обновление ID после изменения маркеров или связанных камер",
        options={'SKIP_SAVE'})

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=480, confirm_text="Опубликовать")

    def draw(self, context):
        layout = self.layout
        folder = context.scene.b2ue.directory
        destination = Path(bpy.path.abspath(folder)) / "cameras.json"
        if context.scene.b2ue.all_scenes and sum(any(o.type == 'CAMERA' for o in s.objects)
                                                 for s in bpy.data.scenes) > 1:
            layout.label(text="Список — scenes.json, для каждой сцены отдельная папка")
            if destination.with_name("scenes.json").exists():
                layout.label(text="Прежний список и публикации в этих папках будут заменены", icon='ERROR')
        elif folder and destination.is_file():
            layout.label(text="Существующий файл cameras.json будет заменён", icon='ERROR')
        else:
            layout.label(text="Файл публикации — cameras.json", icon='FILE')
        if self.include_geometry:
            layout.label(text="Статика в USD, движение при наличии в Motion" if context.scene.b2ue.motion
                         else "Меши активного слоя на текущем кадре, без анимации")
            if destination.with_name("geometry.usdc").exists():
                layout.label(text="Файл geometry.usdc будет заменён", icon='ERROR')
            else:
                layout.label(text="Геометрия — geometry.usdc")
        layout.prop(self, "save_ids")
        layout.label(text="Если нужны новые ID, сохранятся все изменения файла.")
        layout.separator()
        layout.prop(self, "accept_changes")
        layout.label(text="Включайте только после предупреждения о смене ID.")

    def execute(self, context):
        settings = context.scene.b2ue
        try:
            if not settings.directory.strip():
                raise ValueError("Выберите папку для публикации")
            path = Path(bpy.path.abspath(settings.directory))
            if not path.is_absolute():
                raise ValueError("Укажите полный путь или путь от папки сохранённого файла .blend с префиксом //")
            total, shots, destination = export(context, path, settings, self)
        except (ValueError, RuntimeError, TypeError, OSError) as error:
            self.report({'ERROR'}, f"{context.scene.name_full} — {getattr(error, 'ru', error)}")
            return {'CANCELLED'}
        self.report({'INFO'}, f"Сцен — {total}, планов — {shots}. Файл — {destination}")
        return {'FINISHED'}


class B2UE_PT_cameras(bpy.types.Panel):
    bl_label = "Сцена для Unreal"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "B2UE"

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        settings = scene.b2ue
        layout.prop(settings, "directory")
        layout.prop(settings, "all_scenes")
        layout.prop(settings, "scope")
        layout.prop(settings, "custom")
        if settings.custom:
            row = layout.row(align=True)
            row.prop(settings, "first")
            row.prop(settings, "last")
        else:
            layout.label(text=f"Кадры сцены {scene.frame_start} – {scene.frame_end}")
        layout.operator("b2ue.check_scene")
        layout.prop(settings, "motion")
        if settings.motion:
            layout.prop(settings, "world_bake")
        layout.operator("b2ue.publish_cameras", text="Опубликовать сцену с USD").include_geometry = True
        layout.operator("b2ue.publish_cameras").include_geometry = False


classes = (B2UE_Settings, B2UE_OT_check, B2UE_OT_publish, B2UE_PT_cameras)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.b2ue = PointerProperty(type=B2UE_Settings)


def unregister():
    del bpy.types.Scene.b2ue
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
