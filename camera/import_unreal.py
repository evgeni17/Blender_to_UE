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


def add_camera(sequence, actor_system, camera, existing=None):
    samples = camera["samples"]
    first = samples[0]
    if existing:
        binding, child, owned = existing
        actor = binding.get_object_template()
    else:
        actor = actor_system.spawn_actor_from_class(u.CineCameraActor, u.Vector(*first["position_cm"]), rotation(first), transient=True)
    if not actor:
        raise RuntimeError(f"Failed to create camera {camera['name']!r}")
    if not existing:
        actor.set_actor_label(camera["name"])
        actor.tags = [u.Name("B2UE_" + camera["id"])]
    component = actor.get_cine_camera_component() or actor.get_editor_property("camera_component")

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

    if existing:
        for parent in (binding, child):
            for track in parent.get_tracks():
                if track.get_path_name() in owned:
                    parent.remove_track(track)
    else:
        binding = sequence.add_spawnable_from_instance(actor)
        child = sequence.add_possessable(component)
        # Adding the live component also creates a possessable for the
        # temporary editor actor. Only the spawnable should own the component.
        temporary = child.get_parent()
        child.set_parent(binding)
        if temporary.is_valid() and temporary.get_id().export_text() != binding.get_id().export_text():
            temporary.remove()
        actor_system.destroy_actor(actor)
    binding.set_display_name(camera["name"])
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
    tracks = [transforms, focal, *film_tracks.values()]
    return binding, child, [t.get_path_name() for t in tracks]


def shot_paths(folder, shots, cameras):
    used = set()
    for index, shot in enumerate(shots, 1):
        label = cameras[shot["camera_id"]]["name"]
        match = re.fullmatch(r"sh(?:ot)?_?(\d+)(?:[_.]\d+)?", label, re.I)
        number = int(match[1]) if match and len(match[1]) <= 8 else index * 10
        take = 1
        while (number, take) in used:
            take += 1
        used.add((number, take))
        yield f"{folder}/shots/shot{number:04d}/shot_{number:04d}_{take:02d}"


def create_sequence(path, fps, tick_rate, first, end):
    folder, name = path.rsplit("/", 1)
    tools = u.AssetToolsHelpers.get_asset_tools()
    seq = tools.create_asset(name, folder, u.LevelSequence, u.LevelSequenceFactoryNew())
    if not seq:
        raise RuntimeError(f"Could not create {path}")
    seq.set_display_rate(u.FrameRate(fps.numerator, fps.denominator))
    seq.set_tick_resolution(u.FrameRate(tick_rate, 1))
    seq.set_playback_start(first)
    seq.set_playback_end(end)
    margin = max(1, (end - first) * 0.05)
    start_seconds = float((first - margin) / fps)
    end_seconds = float((end + margin) / fps)
    seq.set_work_range_end(end_seconds)
    seq.set_work_range_start(start_seconds)
    seq.set_view_range_end(end_seconds)
    seq.set_view_range_start(start_seconds)
    return seq


def save_sequence(assets, sequence):
    if not assets.save_loaded_asset(sequence, only_if_is_dirty=False):
        raise RuntimeError(f"Could not save {sequence.get_path_name()}")


def owned_item(items, path):
    item, = [item for item in items if item.get_path_name() == path]
    return item


def import_publication(data, content_folder, *, warn=u.log_warning, start_at_zero=False, _bundle=None):
    fps, tick_rate, square_raster = validate_package(data)
    if not re.fullmatch(r"/Game(?:/[A-Za-z0-9_]+)+", content_folder):
        raise ValueError("Choose a new content folder such as /Game/Animatics/Test")
    map_path = content_folder + "/Animatic"
    sequence_path = content_folder + "/LS_Animatic"
    assets = u.get_editor_subsystem(u.EditorAssetSubsystem)
    cameras = {camera["id"]: camera for camera in data["cameras"]}
    paths = list(shot_paths(content_folder, data["shots"], cameras))
    saving = u.EditorLoadingAndSavingUtils
    if not _bundle and saving.get_dirty_map_packages():
        raise RuntimeError("Save the currently edited map before importing")
    if _bundle:
        world, seq, records = _bundle
        rate = seq.get_display_rate()
        if (rate.numerator, rate.denominator) != (fps.numerator, fps.denominator):
            raise ValueError("Changing frame rate requires a new publication")
        shots = owned_item(seq.get_tracks(), records["track"])
        previous = [owned_item(shots.get_sections(), path) for path in records["sections"]]
        for section in previous:
            shots.remove_section(section)
    else:
        if (assets.does_asset_exist(map_path) or assets.does_asset_exist(sequence_path)
                or assets.does_directory_exist(content_folder + "/shots")):
            raise ValueError(f"{content_folder} already contains target assets. Use a new folder.")
        world = saving.new_blank_map(False)
        if not world or not saving.save_map(world, map_path):
            raise RuntimeError(f"Could not initialize {map_path}")
    first = data["timeline"]["start_frame"]
    end = data["timeline"]["end_frame_exclusive"]
    offset = first if start_at_zero else 0
    actor_system = u.get_editor_subsystem(u.EditorActorSubsystem)
    if _bundle:
        seq.set_playback_start(first - offset)
        seq.set_playback_end(end - offset)
    else:
        seq = create_sequence(sequence_path, fps, tick_rate, first - offset, end - offset)
        shots = seq.add_track(u.MovieSceneCinematicShotTrack)
        records = dict(track=shots.get_path_name(), shots={})
    records["sections"] = []
    for shot, path in zip(data["shots"], paths):
        start, stop = shot["start_frame"], shot["end_frame_exclusive"]
        duration = stop - start
        record = records["shots"].get(shot["id"])
        existing = None
        if record:
            path = record["path"]
            child = assets.load_asset(path)
            if (not child or record["camera"] != shot["camera_id"]
                    or json.loads(assets.get_metadata_tag(child, "B2UE_Shot"))["id"] != shot["id"]):
                raise ValueError("Shot ownership or camera changed")
            bindings = {b.get_id().export_text(): b for b in child.get_bindings()}
            existing = bindings[record["binding"]], bindings[record["component"]], record["tracks"]
            cut = owned_item(owned_item(child.get_tracks(), record["cut"]).get_sections(), record["section"])
            cut.set_range(0, duration)
            child.set_playback_end(duration)
            for track_path, section_path in record["layers"].items():
                sub = owned_item(owned_item(child.get_tracks(), track_path).get_sections(), section_path)
                sub.set_range(0, duration)
        else:
            base = path
            suffix = 0
            while assets.does_asset_exist(path):
                suffix += 1
                path = f"{base}_{suffix}"
            child = create_sequence(path, fps, tick_rate, 0, duration)
            record = dict(path=path, camera=shot["camera_id"], layers={})
            records["shots"][shot["id"]] = record
            for department in ("Animation", "Light", "VFX"):
                folder, name = path.rsplit("/", 1)
                layer_path = folder + "/sub/" + department + "_" + name
                if assets.does_asset_exist(layer_path):
                    raise ValueError(f"Layer already exists: {layer_path}")
                layer = create_sequence(layer_path, fps, tick_rate, 0, duration)
                save_sequence(assets, layer)
                track = child.add_track(u.MovieSceneSubTrack)
                track.set_display_name(department)
                sub = section_for(track, 0, duration)
                sub.set_sequence(layer)
                record["layers"][track.get_path_name()] = sub.get_path_name()
            track = child.add_track(u.MovieSceneCameraCutTrack)
            cut = section_for(track, 0, duration)
            record.update(cut=track.get_path_name(), section=cut.get_path_name())
        name = path.rsplit("/", 1)[1]
        camera = cameras[shot["camera_id"]]
        samples = [dict(sample, frame=sample["frame"] - start) for sample in camera["samples"]
                   if start <= sample["frame"] < stop]
        binding, component, tracks = add_camera(child, actor_system, dict(camera, samples=samples), existing)
        record.update(binding=binding.get_id().export_text(), component=component.get_id().export_text(), tracks=tracks)
        cut.set_camera_binding_id(child.get_binding_id(binding))
        assets.set_metadata_tag(child, "B2UE_Shot", json.dumps(shot))
        save_sequence(assets, child)
        section = section_for(shots, start - offset, stop - offset)
        section.set_sequence(child)
        section.set_shot_display_name(name)
        section.set_row_index(1)
        records["sections"].append(section.get_path_name())

    if not _bundle:
        # Reserve editorial tracks. The camera package contains no media or level references.
        for track_type in (u.MovieSceneMediaTrack, u.MovieSceneAudioTrack,
                           u.MovieSceneLevelVisibilityTrack, u.MovieSceneLevelVisibilityTrack):
            seq.add_track(track_type)
        sequence_actor = actor_system.spawn_actor_from_class(u.LevelSequenceActor, u.Vector())
        if not sequence_actor:
            raise RuntimeError("Could not create the level sequence actor")
        sequence_actor.set_sequence(seq)
    assets.set_metadata_tag(seq, "B2UE_SourceOffset", str(offset))
    assets.set_metadata_tag(seq, "B2UE_Owned", json.dumps(records))
    assets.set_metadata_tag(seq, "B2UE_SceneId", data["scene_id"])
    assets.set_metadata_tag(seq, "B2UE_ReferenceRaster", json.dumps(square_raster))
    assets.set_metadata_tag(seq, "B2UE_Shots", json.dumps(data["shots"]))
    if square_raster != (data["image"]["width"], data["image"]["height"]):
        warn(f"Non-square source pixels. Use {square_raster[0]} x {square_raster[1]} square pixels "
             "to preserve the source display aspect.")
    save_sequence(assets, seq)
    if not _bundle and not saving.save_map(world, map_path):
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
