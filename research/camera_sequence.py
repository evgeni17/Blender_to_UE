"""Build the comparison sequence in a disposable Unreal Editor project."""
from itertools import groupby

import unreal as u


def new_sequence(name):
    tools = u.AssetToolsHelpers.get_asset_tools()
    return tools.create_asset(name, "/Game", u.LevelSequence, u.LevelSequenceFactoryNew())


def build_sequence(data, name):
    actors = u.get_editor_subsystem(u.EditorActorSubsystem)
    frames = data["frames"]
    first, end = frames[0]["frame"], frames[-1]["frame"] + 1
    width, height = data["size"]
    seq = new_sequence(name)
    seq.set_display_rate(u.FrameRate(*data["rate"]))
    seq.set_playback_start(first)
    seq.set_playback_end(end)
    cuts = seq.add_track(u.MovieSceneCameraCutTrack)
    cameras = {}
    bindings = {}

    def make_camera(name, samples):
        actor = actors.spawn_actor_from_class(u.CineCameraActor, u.Vector(), transient=True)
        actor.set_actor_label(name)
        component = actor.get_cine_camera_component()
        film = component.get_editor_property("filmback")
        film.sensor_width = samples[0].get("sensor", data.get("sensor"))
        film.sensor_height = film.sensor_width * height / width
        film.sensor_horizontal_offset = samples[0]["shift"][0] * film.sensor_width
        film.sensor_vertical_offset = samples[0]["shift"][1] * film.sensor_width
        component.set_editor_property("filmback", film)
        binding = seq.add_possessable(actor)
        child = seq.add_possessable(component)
        child.set_parent(binding)
        cameras[name] = component
        bindings[name] = binding
        transform = binding.add_track(u.MovieScene3DTransformTrack).add_section()
        lens = child.add_track(u.MovieSceneFloatTrack)
        lens.set_property_name_and_path("CurrentFocalLength", "CurrentFocalLength")
        focal = lens.add_section()
        for section in [transform, focal]:
            section.set_range(first, end)
        channels = list(transform.get_all_channels())[:6] + [focal.get_all_channels()[0]]
        for sample in samples:
            rot = u.MathLibrary.make_rotation_from_axes(
                *[u.Vector(*sample[k]) for k in ("forward", "right", "up")])
            values = sample["origin"] + [rot.roll, rot.pitch, rot.yaw, sample["lens"]]
            for channel, value in zip(channels, values):
                channel.add_key(u.FrameNumber(sample["frame"]), value,
                                interpolation=u.MovieSceneKeyInterpolation.LINEAR)

    for camera_name in sorted({frame["name"] for frame in frames}):
        make_camera(camera_name, [frame for frame in frames if frame["name"] == camera_name])
    for camera_name, group in groupby(frames, key=lambda frame: frame["name"]):
        shot = list(group)
        section = cuts.add_section()
        section.set_range(shot[0]["frame"], shot[-1]["frame"] + 1)
        section.set_camera_binding_id(seq.get_binding_id(bindings[camera_name]))
    return seq, cameras, cuts
