"""Assign opaque preview colors to animation slots and prepare the local movie."""
import json
import re
import unreal as u


def setup(lab,world,seq,skin,cache):
    assets = u.get_editor_subsystem(u.EditorAssetSubsystem)
    tools = u.AssetToolsHelpers.get_asset_tools()
    editing = u.MaterialEditingLibrary
    folder = "/Game/Expanded/Preview"
    palette = json.loads((lab/"palette.json").read_text())
    def normal(s):
        return re.sub(r"[^\w]", "_", s)
    colors = {normal(k):v for k,v in palette.items()}
    slots = dict(cache=json.loads((lab/"cache_slots.json").read_text()),
                 skin=[str(v.get_editor_property("material_slot_name"))
                       for v in skin.get_skeletal_mesh_asset().get_editor_property("materials")])
    (lab/"slots.json").write_text(json.dumps(slots))
    instances = {}
    missing = []
    for key,component in (("skin",skin),("cache",cache)):
        component.modify()
        for i,name in enumerate(slots[key]):
            color = colors.get(normal(name))
            if color is None:
                missing.append(name)
                color = [.8,.8,.8,1]
            rgb = tuple(color[:3])
            if rgb not in instances:
                label = "M_Tint%03d"%len(instances)
                path = folder+"/"+label
                if assets.does_asset_exist(path):
                    inst = assets.load_asset(path)
                else:
                    inst = tools.create_asset(label,folder,u.Material,u.MaterialFactoryNew())
                    inst.set_editor_property("two_sided",True)
                    param = editing.create_material_expression(inst,u.MaterialExpressionConstant3Vector,-250,0)
                    param.set_editor_property("constant",u.LinearColor(*rgb,1))
                    editing.connect_material_property(param,"",u.MaterialProperty.MP_BASE_COLOR)
                    editing.recompile_material(inst)
                    assert assets.save_loaded_asset(inst,only_if_is_dirty=False)
                instances[rgb] = inst
            component.set_material(i,instances[rgb])
    for mat in instances.values():
        mat.set_editor_property("used_with_skeletal_mesh",True)
        mat.set_editor_property("used_with_geometry_cache",True)
        editing.recompile_material(mat)
        assert assets.save_loaded_asset(mat,only_if_is_dirty=False)
    lamps = list(u.GameplayStatics.get_all_actors_of_class(world,u.DirectionalLight))
    for pitch,yaw,intensity in [(-48,-35,7.),(-25,145,3.5),(30,55,2.),(35,-125,2.)]:
        rotation = u.Rotator(roll=0,pitch=pitch,yaw=yaw)
        lamp = lamps.pop() if lamps else u.get_editor_subsystem(u.EditorActorSubsystem).spawn_actor_from_class(
            u.DirectionalLight,u.Vector(0,0,500),rotation)
        sun = lamp.get_component_by_class(u.DirectionalLightComponent)
        sun.set_mobility(u.ComponentMobility.MOVABLE)
        lamp.set_actor_rotation(rotation,False)
        sun.set_intensity(intensity)
        sun.set_cast_shadows(False)
    assert u.EditorLoadingAndSavingUtils.save_map(world,"/Game/Expanded/Animatic")
    (lab/"look.json").write_text(json.dumps(dict(colors=len(instances),missing=missing)))
    queue = u.MoviePipelineQueue()
    job = queue.allocate_new_job(u.MoviePipelineExecutorJob)
    job.job_name = "Expanded"
    job.map = u.SoftObjectPath("/Game/Expanded/Animatic.Animatic")
    job.sequence = u.SoftObjectPath(seq.get_path_name())
    config = job.get_configuration()
    output = config.find_or_add_setting_by_class(u.MoviePipelineOutputSetting)
    output.output_resolution = u.IntPoint(1280,540)
    output.output_directory = u.DirectoryPath(str(lab/"renders"))
    output.file_name_format = "{frame_number}"
    output.zero_pad_frame_numbers = 4
    config.find_or_add_setting_by_class(u.MoviePipelineDeferredPassBase)
    config.find_or_add_setting_by_class(u.MoviePipelineImageSequenceOutput_PNG)
    aa = config.find_or_add_setting_by_class(u.MoviePipelineAntiAliasingSetting)
    aa.override_anti_aliasing = True
    aa.anti_aliasing_method = u.AntiAliasingMethod.AAM_NONE
    aa.spatial_sample_count = aa.temporal_sample_count = 1
    aa.render_warm_up_count = 0
    saved, manifest = u.MoviePipelineEditorLibrary.save_queue_to_manifest_file(queue)
    assert saved and manifest
