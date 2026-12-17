"""Build editable world-space Sequencer tracks for a small rigid motion package."""
import json
from pathlib import Path
import unreal as u
from camera.import_unreal import import_publication, rotation, section_for, linear_key, save_sequence


def import_motion(source, folder):
    source = Path(source)
    data = json.loads((source / "motion/motion.json").read_text())
    cameras = json.loads((source / "cameras.json").read_text())
    start, stop = data["start"], data["stop"]
    timeline = cameras["timeline"]
    if data["fps"] != timeline["fps"]:
        raise ValueError("Motion and camera rates differ")
    if (start, stop) != (timeline["start_frame"], timeline["end_frame_exclusive"]):
        raise ValueError("Motion and camera ranges differ")
    world, seq = import_publication(cameras, folder)
    actors = u.get_editor_subsystem(u.EditorActorSubsystem)
    assets = u.get_editor_subsystem(u.EditorAssetSubsystem)
    tools = u.AssetToolsHelpers.get_asset_tools()
    stage = actors.spawn_actor_from_class(u.UsdStageActor, u.Vector(), transient=True)
    stage.set_use_prim_kinds_for_collapsing(False)
    stage.set_root_layer(str((source / "motion/prototypes.usdc").resolve()))
    meshes = {}
    for actor in u.GameplayStatics.get_all_actors_of_class(world, u.Actor):
        for c in actor.get_components_by_class(u.InstancedStaticMeshComponent):
            key = stage.get_source_prim_path(c.get_attach_parent()).split("/P")[-1]
            mesh = tools.duplicate_asset("SM_" + key, folder + "/Meshes", c.static_mesh)
            for i in range(len(mesh.get_editor_property("static_materials"))):
                mesh.set_material(i, u.load_asset("/Engine/EngineMaterials/DefaultMaterial"))
            if not assets.save_loaded_asset(mesh, only_if_is_dirty=False):
                raise RuntimeError("Could not save motion mesh")
            meshes[key] = mesh
    stage.set_root_layer("")
    actors.destroy_actor(stage)
    for uid, item in data["tracks"].items():
        actor = actors.spawn_actor_from_class(u.StaticMeshActor, u.Vector())
        component = actor.static_mesh_component
        component.set_mobility(u.ComponentMobility.MOVABLE)
        component.set_static_mesh(meshes[item["mesh"]])
        actor.set_actor_label(uid)
        actor.tags = [u.Name("B2UE_" + uid)]
        binding = seq.add_possessable(actor)
        section = section_for(binding.add_track(u.MovieScene3DTransformTrack), start, stop)
        section.set_editor_property("use_quaternion_interpolation", True)
        channels = section.get_all_channels()[:9]
        visibility = binding.add_track(u.MovieSceneVisibilityTrack)
        visibility.set_property_name_and_path("bHidden", "bHidden")
        channel = section_for(visibility, start, stop).get_all_channels()[0]
        samples = item["frames"]
        sample = samples[str(min(map(int, samples)))]
        for f in range(start, stop):
            sample = samples.get(str(f), sample)
            frame = u.FrameNumber(f)
            pose = rotation(sample)
            values = sample["position_cm"] + [pose.roll, pose.pitch, pose.yaw] + sample["scale"]
            for ch, value in zip(channels, values):
                linear_key(ch, frame, value)
            visible = str(f) in samples and sample["visible"]
            channel.add_key(frame, visible)
            if f == start:
                actor.set_actor_location_and_rotation(u.Vector(*values[:3]), pose, False, True)
                actor.set_actor_scale3d(u.Vector(*values[6:]))
                actor.set_actor_hidden_in_game(not visible)
    save_sequence(assets, seq)
    if not u.EditorLoadingAndSavingUtils.save_map(world, folder + "/Animatic"):
        raise RuntimeError("Could not save motion map")
    return world, seq
