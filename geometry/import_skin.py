"""FBX skeletal import using the UE legacy FBX factory."""
from pathlib import Path
import unreal as u


def load(path, folder, options):
    task = u.AssetImportTask()
    for name, value in dict(filename=str(path), destination_path=folder, options=options,
                            automated=True, save=True, replace_existing=False).items():
        task.set_editor_property(name, value)
    u.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    return list(task.get_objects())


def import_skin(path, folder):
    if u.get_editor_subsystem(u.EditorAssetSubsystem).does_directory_exist(folder):
        raise ValueError("Choose a new folder for the skeleton and animation")
    options = u.FbxImportUI()
    for key, value in dict(automated_import_should_detect_type=False,
                           mesh_type_to_import=u.FBXImportType.FBXIT_SKELETAL_MESH,
                           import_as_skeletal=True, import_mesh=True, import_animations=True,
                           create_physics_asset=False, import_materials=False, import_textures=False).items():
        options.set_editor_property(key, value)
    world = u.get_editor_subsystem(u.UnrealEditorSubsystem).get_editor_world()
    flag = "Interchange.FeatureFlags.Import.FBX"
    previous = u.SystemLibrary.get_console_variable_int_value(flag)
    try:
        u.SystemLibrary.execute_console_command(world, flag + " 0")
        meshes = load(Path(path), folder, options)
    finally:
        u.SystemLibrary.execute_console_command(world, f"{flag} {previous}")
    mesh, = [a for a in meshes if isinstance(a, u.SkeletalMesh)]
    anim = u.load_asset(folder + "/" + mesh.get_name() + "_Anim")
    if not isinstance(anim, u.AnimSequence):
        raise RuntimeError("Expected one baked animation")
    anim.set_editor_property("bone_compression_settings",
                             u.load_asset("/Engine/Animation/DefaultRecorderBoneCompression"))
    library = u.get_editor_subsystem(u.EditorAssetSubsystem)
    for asset in (mesh.get_editor_property("skeleton"), mesh, anim):
        if not library.save_loaded_asset(asset, only_if_is_dirty=False):
            raise RuntimeError(f"Could not save {asset.get_name()}")
    return mesh, anim


def add_clip(sequence, actor, animation, first, end):
    """Attach the full baked clip on [first, end) at its authored rate."""
    fps = sequence.get_display_rate()
    seconds = (end - first) * fps.denominator / fps.numerator
    if end <= first or abs(animation.get_play_length() - seconds) > 1e-4:
        raise ValueError("Section and baked animation durations differ")
    binding = sequence.add_possessable(actor)
    track = binding.add_track(u.MovieSceneSkeletalAnimationTrack)
    section = track.add_section()
    params = section.get_editor_property("params")
    params.set_editor_property("animation", animation)
    section.set_editor_property("params", params)
    section.set_range(first, end)
    return section
