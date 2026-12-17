"""Camera publication panel for Blender."""
from pathlib import Path

import bpy
from bpy.props import BoolProperty, EnumProperty, IntProperty, PointerProperty, StringProperty

from .diagnostics import inventory
from .export_blender import build_publication, publish


class B2UE_Settings(bpy.types.PropertyGroup):
    directory: StringProperty(name="Folder", subtype="DIR_PATH", default="//publication/")
    custom: BoolProperty(name="Custom frame range")
    first: IntProperty(name="Start", default=1, min=-1048574, max=1048574)
    last: IntProperty(name="End", default=250, min=-1048574, max=1048574)
    scope: EnumProperty(name="Scope", items=[
        ("ALL", "Camera timeline", "All cuts in the range"),
        ("SELECTED", "Selected cameras", "Every cut in the range must use a selected camera"),
    ])

    def options(self, context):
        return dict(frame_range=(self.first, self.last) if self.custom else None,
                    selected=set(context.selected_objects) if self.scope == "SELECTED" else None)


class B2UE_OT_check(bpy.types.Operator):
    bl_idname = "b2ue.check_scene"
    bl_label = "Check Scene"

    def execute(self, context):
        scene = context.scene
        try:
            warnings = 0
            for level, line in inventory(scene):
                self.report({level}, line)
                warnings += level == 'WARNING'
            data, changes = build_publication(scene, **scene.b2ue.options(context))
        except (ValueError, RuntimeError, TypeError, OSError) as error:
            self.report({'ERROR'}, f"{context.scene.name_full} — {error}".replace("--accept-identity-changes", "Accept identity changes"))
            return {'CANCELLED'}
        message = f"{len(data['cameras'])} cameras, {len(data['shots'])} shots, {warnings} warnings (see Info editor)"
        if not bpy.data.filepath or not scene.is_editable:
            self.report({'WARNING'}, message + ". Save an editable .blend before publishing")
        else:
            self.report({'INFO'}, message + (". Publishing requires saving IDs" if changes else ""))
        return {'FINISHED'}


class B2UE_OT_publish(bpy.types.Operator):
    bl_idname = "b2ue.publish_cameras"
    bl_label = "Publish Cameras"
    save_ids: BoolProperty(name="Save new IDs and all edits to the .blend", options={'SKIP_SAVE'})
    accept_changes: BoolProperty(name="Accept identity changes", options={'SKIP_SAVE'})

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=420)

    def draw(self, context):
        layout = self.layout
        layout.label(text="Replace cameras.json in the output folder")
        layout.prop(self, "save_ids")
        layout.prop(self, "accept_changes")

    def execute(self, context):
        settings = context.scene.b2ue
        try:
            if not settings.directory.strip():
                raise ValueError("Choose a publication folder")
            path = Path(bpy.path.abspath(settings.directory))
            if not path.is_absolute():
                raise ValueError("Use an absolute folder or a // path relative to the saved .blend")
            destination = path / "cameras.json"
            data = publish(context.scene, destination, save_ids=self.save_ids,
                           accept_changes=self.accept_changes, **settings.options(context))
        except (ValueError, RuntimeError, TypeError, OSError) as error:
            self.report({'ERROR'}, f"{context.scene.name_full} — {error}".replace("--save-ids", "Save new IDs").replace(
                "--accept-identity-changes", "Accept identity changes"))
            return {'CANCELLED'}
        self.report({'INFO'}, f"Published {len(data['shots'])} shots to {destination}")
        return {'FINISHED'}


class B2UE_PT_cameras(bpy.types.Panel):
    bl_label = "Unreal Cameras"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "B2UE"

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        settings = scene.b2ue
        layout.prop(settings, "directory")
        layout.prop(settings, "scope")
        layout.prop(settings, "custom")
        if settings.custom:
            row = layout.row(align=True)
            row.prop(settings, "first")
            row.prop(settings, "last")
        else:
            layout.label(text=f"Scene frames {scene.frame_start} – {scene.frame_end}")
        layout.operator("b2ue.check_scene")
        layout.operator("b2ue.publish_cameras")


classes = (B2UE_Settings, B2UE_OT_check, B2UE_OT_publish, B2UE_PT_cameras)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.b2ue = PointerProperty(type=B2UE_Settings)


def unregister():
    del bpy.types.Scene.b2ue
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
