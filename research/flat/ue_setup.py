"""Build the calibration maps and Movie Render Queue in a temporary project."""
from pathlib import Path
import json
import sys
import unreal as u

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root))
from flat_material import make_material

folder = "/Game/Flat"
tools = u.AssetToolsHelpers.get_asset_tools()
assets = u.get_editor_subsystem(u.EditorAssetSubsystem)
actors = u.get_editor_subsystem(u.EditorActorSubsystem)
saving = u.EditorLoadingAndSavingUtils


def import_chart():
    world = saving.new_blank_map(False)
    stage = actors.spawn_actor_from_class(u.UsdStageActor, u.Vector(), transient=True)
    stage.set_use_prim_kinds_for_collapsing(False)
    stage.set_root_layer(str(root / "flat.usdc"))
    source, = [c.static_mesh for a in u.GameplayStatics.get_all_actors_of_class(world, u.Actor)
               for c in a.get_components_by_class(u.StaticMeshComponent) if c.static_mesh]
    mesh = tools.duplicate_asset("SM_Chart", folder, source)
    assert mesh
    for i in range(len(mesh.get_editor_property("static_materials"))):
        mesh.set_material(i, u.load_asset("/Engine/EngineMaterials/DefaultMaterial"))
    assert assets.save_loaded_asset(mesh, only_if_is_dirty=False)
    return mesh


def read_normals(asset, lod):
    mesh = u.DynamicMesh()
    result = u.GeometryScript_AssetUtils.copy_mesh_from_static_mesh(
        asset, mesh, u.GeometryScriptCopyMeshFromAssetOptions(), u.GeometryScriptMeshReadLOD(lod_type=lod))
    assert result[-1] == u.GeometryScriptOutcomePins.SUCCESS
    query = u.GeometryScript_MeshQueries
    triangles = []
    for i in range(mesh.get_triangle_count()):
        valid, *points = query.get_triangle_positions(mesh, i)
        _, *normals, ok = query.get_triangle_normals(mesh, i)
        assert valid and ok and len(normals) == len(points) == 3
        # Express both position and normal in Blender axes. Positions stay in cm.
        triangles.append([dict(point=[p.x, -p.y, p.z], normal=[n.x, -n.y, n.z])
                          for p, n in zip(points, normals)])
    return triangles


def gray_material():
    mat = tools.create_asset("M_Gray", folder, u.Material, u.MaterialFactoryNew())
    mat.set_editor_property("shading_model", u.MaterialShadingModel.MSM_DEFAULT_LIT)
    edit = u.MaterialEditingLibrary
    for i, (pin, value) in enumerate([(u.MaterialProperty.MP_BASE_COLOR, .5),
                                      (u.MaterialProperty.MP_ROUGHNESS, 1.),
                                      (u.MaterialProperty.MP_SPECULAR, 0.)]):
        scalar = edit.create_material_expression(mat, u.MaterialExpressionConstant, -250, i * 120)
        scalar.set_editor_property("r", value)
        assert edit.connect_material_property(scalar, "", pin)
    edit.recompile_material(mat)
    assert assets.save_loaded_asset(mat, only_if_is_dirty=False)
    return mat


def add_job(queue, mesh, material, light_axis=None):
    name = "Light" + light_axis if light_axis else material.get_name()[7:]
    path = folder + "/" + name
    world = saving.new_blank_map(False)
    assert saving.save_map(world, path)
    chart = actors.spawn_actor_from_class(u.StaticMeshActor, u.Vector())
    component = chart.static_mesh_component
    component.set_static_mesh(mesh)
    for slot in range(component.get_num_materials()):
        component.set_material(slot, material)
    if light_axis:
        # Ray directions (-.8, 0, -.6) and (0, .8, -.6) in Unreal.
        rotation = u.Rotator(roll=0, pitch=-36.869898, yaw=180 if light_axis == "X" else 90)
        light = actors.spawn_actor_from_class(u.DirectionalLight, u.Vector(0, 0, 500), rotation)
        sun = light.get_component_by_class(u.DirectionalLightComponent)
        sun.set_mobility(u.ComponentMobility.MOVABLE)
        sun.set_intensity(4.)
        sun.set_cast_shadows(False)
    actor = actors.spawn_actor_from_class(u.CameraActor, u.Vector(0, 0, 1000),
                                          u.Rotator(roll=0, pitch=-90, yaw=-90))
    camera = actor.get_component_by_class(u.CameraComponent)
    camera.set_editor_property("projection_mode", u.CameraProjectionMode.ORTHOGRAPHIC)
    camera.set_editor_property("ortho_width", 1280.)
    camera.set_editor_property("aspect_ratio", 1.6)
    post = camera.get_editor_property("post_process_settings")
    for prop, value in [("auto_exposure_method", u.AutoExposureMethod.AEM_MANUAL),
                        ("auto_exposure_apply_physical_camera_exposure", False),
                        ("auto_exposure_bias", 0.), ("vignette_intensity", 0.),
                        ("expand_gamut", 0.), ("tone_curve_amount", 0.), ("blue_correction", 0.),
                        ("motion_blur_amount", 0.), ("bloom_intensity", 0.)]:
        post.set_editor_property("override_" + prop, True)
        post.set_editor_property(prop, value)
    camera.set_editor_property("post_process_settings", post)
    camera.set_editor_property("post_process_blend_weight", 1.)
    seq = tools.create_asset("LS_" + name, folder, u.LevelSequence, u.LevelSequenceFactoryNew())
    seq.set_display_rate(u.FrameRate(24, 1))
    seq.set_playback_start(0)
    seq.set_playback_end(1)
    binding = seq.add_possessable(actor)
    cut = seq.add_track(u.MovieSceneCameraCutTrack).add_section()
    cut.set_range(0, 1)
    cut.set_camera_binding_id(seq.get_binding_id(binding))
    assert assets.save_loaded_asset(seq, only_if_is_dirty=False)
    assert saving.save_map(world, path)
    job = queue.allocate_new_job(u.MoviePipelineExecutorJob)
    job.job_name = name
    job.map = u.SoftObjectPath(path + "." + name)
    job.sequence = u.SoftObjectPath(seq.get_path_name())
    config = job.get_configuration()
    output = config.find_or_add_setting_by_class(u.MoviePipelineOutputSetting)
    output.output_resolution = u.IntPoint(1280, 800)
    output.output_directory = u.DirectoryPath(str(root / "renders"))
    output.file_name_format = name + "_{frame_number}"
    config.find_or_add_setting_by_class(u.MoviePipelineDeferredPassBase)
    config.find_or_add_setting_by_class(u.MoviePipelineImageSequenceOutput_PNG)
    color = config.find_or_add_setting_by_class(u.MoviePipelineColorSetting)
    color.set_editor_property("disable_tone_curve", True)
    aa = config.find_or_add_setting_by_class(u.MoviePipelineAntiAliasingSetting)
    aa.override_anti_aliasing = True
    aa.anti_aliasing_method = u.AntiAliasingMethod.AAM_NONE
    aa.spatial_sample_count = aa.temporal_sample_count = 1
    aa.render_warm_up_count = 0


assert (root / "Lab.uproject").is_file() and not assets.does_directory_exist(folder)
mesh = import_chart()
queue = u.MoviePipelineQueue()
for vertex in (True, False):
    for alpha in (False, True):
        add_job(queue, mesh, make_material(folder, vertex=vertex, translucent=alpha))
gray = gray_material()
for axis in ("X", "Y"):
    add_job(queue, mesh, gray, axis)
samples = {lod.name: read_normals(mesh, lod)
           for lod in (u.GeometryScriptLODType.SOURCE_MODEL, u.GeometryScriptLODType.RENDER_DATA)}
(root / "ue_normals.json").write_text(json.dumps(samples))
saved, manifest = u.MoviePipelineEditorLibrary.save_queue_to_manifest_file(queue)
assert saved and manifest
