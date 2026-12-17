"""Create a saved Unreal map and Level Sequence from a camera publication."""

from itertools import groupby
import json
import os
from pathlib import Path
import re
import sys

import unreal as u

if __package__:
    from .package_validation import validate_package
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from package_validation import validate_package


FILMBACK_FIELDS = {
    "width_mm": ("SensorWidth", "sensor_width"),
    "height_mm": ("SensorHeight", "sensor_height"),
    "offset_x_mm": ("SensorHorizontalOffset", "sensor_horizontal_offset"),
    "offset_y_mm": ("SensorVerticalOffset", "sensor_vertical_offset"),
}


def rotation(sample):
    return u.MathLibrary.make_rotation_from_axes(
        *[u.Vector(*sample[axis]) for axis in ("forward", "right", "up")])


def section_for(track, first, end):
    section = track.add_section()
    section.set_range(first, end)
    return section


def float_track(binding, name, path):
    track = binding.add_track(u.MovieSceneFloatTrack)
    track.set_property_name_and_path(name, path)
    return track


def linear_key(channel, frame, value):
    channel.add_key(frame, value, interpolation=u.MovieSceneKeyInterpolation.LINEAR)


def add_camera(sequence, actor_system, camera):
    samples = camera["samples"]
    first = samples[0]
    actor = actor_system.spawn_actor_from_class(u.CineCameraActor, u.Vector(*first["position_cm"]), rotation(first))
    if not actor:
        raise RuntimeError(f"Failed to create camera {camera['name']!r}")
    actor.set_actor_label(camera["name"])
    actor.tags = [u.Name("B2UE_" + camera["id"])]
    component = actor.get_cine_camera_component()

    settings = component.lens_settings
    focal_lengths = [sample["focal_length_mm"] for sample in samples]
    settings.min_focal_length = min(settings.min_focal_length, min(focal_lengths))
    settings.max_focal_length = max(settings.max_focal_length, max(focal_lengths))
    settings.squeeze_factor = 1.0
    component.set_editor_property("lens_settings", settings)
    film = component.filmback
    for key, (_, prop) in FILMBACK_FIELDS.items():
        film.set_editor_property(prop, first["filmback"][key])
    component.set_editor_property("filmback", film)
    component.set_editor_property("current_focal_length", first["focal_length_mm"])

    binding = sequence.add_possessable(actor)
    child = sequence.add_possessable(component)
    child.set_parent(binding)
    transforms = binding.add_track(u.MovieScene3DTransformTrack)
    focal = float_track(child, "CurrentFocalLength", "CurrentFocalLength")
    film_tracks = {
        key: float_track(child, name, "Filmback." + name)
        for key, (name, _) in FILMBACK_FIELDS.items()
        if any(sample["filmback"][key] != first["filmback"][key] for sample in samples)
    }

    def contiguous(item):
        index, sample = item
        return sample["frame"] - index

    for _, run in groupby(enumerate(samples), key=contiguous):
        segment = [sample for _, sample in run]
        start, end = segment[0]["frame"], segment[-1]["frame"] + 1
        transform = section_for(transforms, start, end)
        transform.set_editor_property("use_quaternion_interpolation", True)
        channels = list(transform.get_all_channels())[:6]
        focal_channel = section_for(focal, start, end).get_all_channels()[0]
        film_channels = {key: section_for(track, start, end).get_all_channels()[0]
                         for key, track in film_tracks.items()}
        previous = None
        for sample in segment:
            frame = u.FrameNumber(sample["frame"])
            pose = rotation(sample)
            angles = [pose.roll, pose.pitch, pose.yaw]
            if previous is not None:
                angles = [prev + (angle - prev + 180) % 360 - 180 for prev, angle in zip(previous, angles)]
            previous = angles
            for channel, value in zip(channels, sample["position_cm"] + angles):
                linear_key(channel, frame, value)
            linear_key(focal_channel, frame, sample["focal_length_mm"])
            for key, channel in film_channels.items():
                linear_key(channel, frame, sample["filmback"][key])
    return binding


def import_publication(data, content_folder, *, warn=u.log_warning):
    fps, tick_rate, square_raster = validate_package(data)
    if not re.fullmatch(r"/Game(?:/[A-Za-z0-9_]+)+", content_folder):
        raise ValueError("Choose a new content folder such as /Game/Animatics/Test")
    map_path = content_folder + "/Animatic"
    sequence_path = content_folder + "/LS_Animatic"
    assets = u.get_editor_subsystem(u.EditorAssetSubsystem)
    if assets.does_asset_exist(map_path) or assets.does_asset_exist(sequence_path):
        raise ValueError(f"{content_folder} already contains the target map or sequence. Use a new folder.")

    saving = u.EditorLoadingAndSavingUtils
    if saving.get_dirty_map_packages():
        raise RuntimeError("Save the currently edited map before importing into a new map")
    world = saving.new_blank_map(False)
    if not world:
        raise RuntimeError("Could not open a new blank map")
    # Bind possessables only after the level owns its final package path.
    if not saving.save_map(world, map_path):
        raise RuntimeError(f"Could not initialize {map_path}")

    tools = u.AssetToolsHelpers.get_asset_tools()
    seq = tools.create_asset("LS_Animatic", content_folder, u.LevelSequence, u.LevelSequenceFactoryNew())
    if not seq:
        raise RuntimeError(f"Could not create {sequence_path}")
    seq.set_display_rate(u.FrameRate(fps.numerator, fps.denominator))
    seq.set_tick_resolution(u.FrameRate(tick_rate, 1))
    seq.set_playback_start(data["timeline"]["start_frame"])
    seq.set_playback_end(data["timeline"]["end_frame_exclusive"])

    actor_system = u.get_editor_subsystem(u.EditorActorSubsystem)
    bindings = {camera["id"]: add_camera(seq, actor_system, camera) for camera in data["cameras"]}
    cuts = seq.add_track(u.MovieSceneCameraCutTrack)
    for shot in data["shots"]:
        section = section_for(cuts, shot["start_frame"], shot["end_frame_exclusive"])
        section.set_camera_binding_id(seq.get_binding_id(bindings[shot["camera_id"]]))

    sequence_actor = actor_system.spawn_actor_from_class(u.LevelSequenceActor, u.Vector())
    if not sequence_actor:
        raise RuntimeError("Could not create the level sequence actor")
    sequence_actor.set_sequence(seq)
    assets.set_metadata_tag(seq, "B2UE_SceneId", data["scene_id"])
    assets.set_metadata_tag(seq, "B2UE_ReferenceRaster", json.dumps(square_raster))
    assets.set_metadata_tag(seq, "B2UE_Shots", json.dumps(data["shots"]))
    if square_raster != (data["image"]["width"], data["image"]["height"]):
        warn(f"Non-square source pixels. Use {square_raster[0]} x {square_raster[1]} square pixels "
                      "to preserve the source display aspect.")
    if not assets.save_loaded_asset(seq, only_if_is_dirty=False):
        raise RuntimeError(f"Could not save {sequence_path}")
    if not saving.save_map(world, map_path):
        raise RuntimeError(f"Could not save {map_path}. The new sequence was saved at {sequence_path}.")
    u.log(f"Saved {map_path} and {sequence_path}")
    return world, seq


def main():
    source = Path(os.environ["B2UE_CAMERAS_JSON"])
    folder = os.environ["B2UE_CONTENT_FOLDER"]
    with source.open(encoding="utf-8") as file:
        data = json.load(file)
    import_publication(data, folder)


if __name__ == "__main__":
    main()
