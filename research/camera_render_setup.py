"""Add reference landmarks and prepare a Movie Render Queue in a temporary project."""
import json
from pathlib import Path

import unreal as u


def make_material(assets):
    tools = u.AssetToolsHelpers.get_asset_tools()
    material = tools.create_asset("M_Landmark", "/Game/RenderCheck", u.Material, u.MaterialFactoryNew())
    material.set_editor_property("shading_model", u.MaterialShadingModel.MSM_UNLIT)
    editing = u.MaterialEditingLibrary
    value = editing.create_material_expression(material, u.MaterialExpressionConstant, -150, 0)
    value.set_editor_property("r", 1.0)
    editing.connect_material_property(value, "", u.MaterialProperty.MP_EMISSIVE_COLOR)
    editing.recompile_material(material)
    assert assets.save_loaded_asset(material)
    return material


def add_job(root, queue, name, sphere, material, assets):
    folder = "/Game/Animatics/" + name
    map_path = folder + "/Animatic"
    sequence_path = folder + "/LS_Animatic"
    assert u.get_editor_subsystem(u.LevelEditorSubsystem).load_level(map_path)
    world = u.get_editor_subsystem(u.UnrealEditorSubsystem).get_editor_world()
    sequence = u.load_asset(sequence_path)
    actors = u.get_editor_subsystem(u.EditorActorSubsystem)
    case = json.loads((root / "fixture" / f"{name}.json").read_text())
    for i, (x, y, z) in enumerate(case["landmarks"], 1):
        actor = actors.spawn_actor_from_class(u.StaticMeshActor, u.Vector(x * 100, -y * 100, z * 100))
        actor.set_actor_label(f"Projection landmark {i}")
        component = actor.static_mesh_component
        component.set_static_mesh(sphere)
        component.set_material(0, material)
        actor.set_actor_scale3d(u.Vector(0.08, 0.08, 0.08))
    assert u.EditorLoadingAndSavingUtils.save_map(world, map_path)

    job = queue.allocate_new_job(u.MoviePipelineExecutorJob)
    job.job_name = name
    job.map = u.SoftObjectPath(map_path + ".Animatic")
    job.sequence = u.SoftObjectPath(sequence.get_path_name())
    config = job.get_configuration()
    output = config.find_or_add_setting_by_class(u.MoviePipelineOutputSetting)
    width, height = json.loads(assets.get_metadata_tag(sequence, "B2UE_ReferenceRaster"))
    output.output_resolution = u.IntPoint(width, height)
    output.output_directory = u.DirectoryPath(str(root / "renders" / name))
    output.file_name_format = "{frame_number}"
    output.zero_pad_frame_numbers = 4
    config.find_or_add_setting_by_class(u.MoviePipelineDeferredPassBase)
    config.find_or_add_setting_by_class(u.MoviePipelineImageSequenceOutput_PNG)
    aa = config.find_or_add_setting_by_class(u.MoviePipelineAntiAliasingSetting)
    aa.override_anti_aliasing = True
    aa.anti_aliasing_method = u.AntiAliasingMethod.AAM_NONE
    aa.spatial_sample_count = aa.temporal_sample_count = 1
    aa.render_warm_up_count = 0


def main():
    root = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir()))
    assets = u.get_editor_subsystem(u.EditorAssetSubsystem)
    sphere = u.load_asset("/Engine/BasicShapes/Sphere.Sphere")
    material = make_material(assets)
    queue = u.MoviePipelineQueue()
    for name in ("Montage", "Portrait", "AutoPixels"):
        add_job(root, queue, name, sphere, material, assets)
    saved_queue, manifest = u.MoviePipelineEditorLibrary.save_queue_to_manifest_file(queue)
    if not saved_queue or not manifest:
        raise RuntimeError("Movie Render Queue manifest could not be saved")


if __name__ == "__main__":
    main()
