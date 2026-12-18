"""Bake the active armature action and bound meshes to one FBX."""
from pathlib import Path
import bpy


def export_skin(path, rig, meshes):
    path = Path(path).resolve()
    scene = bpy.context.scene
    if bpy.context.mode != "OBJECT":
        raise RuntimeError("Switch to Object mode")
    if path.exists() or path.suffix != ".fbx" or not meshes or rig.type != "ARMATURE":
        raise ValueError("Expected new FBX, armature and skinned meshes")
    for obj in meshes:
        mods = [m for m in obj.modifiers if m.show_viewport or m.show_render]
        if (obj.type != "MESH" or len(mods) != 1 or mods[0].type != "ARMATURE"
                or mods[0].object != rig or mods[0].use_deform_preserve_volume or obj.data.shape_keys):
            raise ValueError(f"{obj.name}: expected linear armature skinning only. Check Geometry Cache.")
    if scene.unit_settings.scale_length != 1:
        raise ValueError("Expected metre units")
    original_name = rig.name
    previous = list(bpy.context.selected_objects)
    frame = scene.frame_current, scene.frame_subframe
    last = scene.frame_end
    try:
        # Legacy FBX strips an object named Armature, losing its unit conversion.
        if original_name.casefold() == "armature":
            rig.name = "Rig"
        # Include the end boundary so the last displayed frame does not wrap.
        scene.frame_end = last + 1
        bpy.ops.object.select_all(action="DESELECT")
        for obj in [rig, *meshes]:
            obj.select_set(True)
            if not obj.select_get():
                raise ValueError(f"{obj.name}: not selectable")
        result = bpy.ops.export_scene.fbx(filepath=str(path), use_selection=True,
            object_types={"ARMATURE", "MESH"}, add_leaf_bones=False, bake_anim=True,
            bake_anim_use_nla_strips=False, bake_anim_use_all_actions=False,
            bake_anim_step=1, bake_anim_simplify_factor=0, mesh_smooth_type="FACE",
            axis_forward="-Y", axis_up="Z", apply_scale_options="FBX_SCALE_NONE")
        if result != {"FINISHED"}:
            raise RuntimeError("FBX export failed")
    finally:
        if rig.name != original_name:
            rig.name = original_name
        scene.frame_end = last
        bpy.ops.object.select_all(action="DESELECT")
        for obj in previous:
            obj.select_set(True)
        scene.frame_set(frame[0], subframe=frame[1])
