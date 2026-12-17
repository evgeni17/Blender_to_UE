"""Verify saved-import construction and camera projection in a disposable UE project."""
from copy import deepcopy
import json
import math
import os
from pathlib import Path
import sys

import unreal as u

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from camera.import_unreal import FILMBACK_FIELDS, import_publication


def jump(player, frame, subframe=0.0):
    params = u.MovieSceneSequencePlaybackParams()
    params.frame = u.FrameTime(frame_number=u.FrameNumber(frame), sub_frame=subframe)
    params.position_type = u.MovieScenePositionType.FRAME
    params.update_method = u.UpdatePositionMethod.JUMP
    player.set_playback_position(params)
    return player.get_active_camera_component()


def project(camera, point):
    delta = point - camera.get_world_location()
    depth = delta.dot(camera.get_forward_vector())
    assert depth > 0
    fx = 0.5 / math.tan(math.radians(camera.get_horizontal_field_of_view()) / 2)
    fy = 0.5 / math.tan(math.radians(camera.get_vertical_field_of_view()) / 2)
    cx = (1 - camera.get_horizontal_projection_offset()) / 2
    cy = (1 + camera.get_vertical_projection_offset()) / 2
    return [cx + fx * delta.dot(camera.get_right_vector()) / depth,
            cy - fy * delta.dot(camera.get_up_vector()) / depth]


def verify_case(root, name, raster, reopen=False):
    case = json.loads((root / "fixture" / f"{name}.json").read_text())
    package = case["package"]
    folder = "/Game/Animatics/" + name
    if reopen:
        assert u.get_editor_subsystem(u.LevelEditorSubsystem).load_level(folder + "/Animatic")
        world = u.get_editor_subsystem(u.UnrealEditorSubsystem).get_editor_world()
        sequence = u.load_asset(folder + "/LS_Animatic")
    else:
        world, sequence = import_publication(package, folder)
    assets = u.get_editor_subsystem(u.EditorAssetSubsystem)
    assert assets.does_asset_exist(folder + "/Animatic")
    assert assets.does_asset_exist(folder + "/LS_Animatic")
    directory = root / "Content" / "Animatics" / name
    assert (directory / "Animatic.umap").stat().st_size
    assert (directory / "LS_Animatic.uasset").stat().st_size
    assert json.loads(assets.get_metadata_tag(sequence, "B2UE_ReferenceRaster")) == list(raster)
    assert json.loads(assets.get_metadata_tag(sequence, "B2UE_Shots")) == package["shots"]

    timeline = package["timeline"]
    first = timeline["start_frame"]
    assert sequence.get_playback_start() == first
    assert sequence.get_playback_end() == timeline["end_frame_exclusive"]
    fps = sequence.get_display_rate()
    rate = fps.numerator / fps.denominator
    # UE recalculates the transient work range on load, without view padding.
    assert sequence.get_view_range_start() < first / rate
    assert sequence.get_view_range_end() > timeline["end_frame_exclusive"] / rate
    assert sequence.get_work_range_start() <= first / rate + 1e-6
    assert sequence.get_work_range_end() >= timeline["end_frame_exclusive"] / rate - 1e-6
    assert dict(numerator=fps.numerator, denominator=fps.denominator) == timeline["fps"]
    track, = sequence.find_tracks_by_type(u.MovieSceneCinematicShotTrack)
    sections = track.get_sections()
    assert len(sections) == len(package["shots"])
    for section, shot in zip(sections, package["shots"]):
        assert (section.get_start_frame(), section.get_end_frame()) == (shot["start_frame"], shot["end_frame_exclusive"])
        child = section.get_sequence()
        duration = shot["end_frame_exclusive"] - shot["start_frame"]
        assert child.get_playback_start() == 0 and child.get_playback_end() == duration
        assert json.loads(assets.get_metadata_tag(child, "B2UE_Shot")) == shot
        assert len(child.get_spawnables()) == 1
        layers = child.find_tracks_by_exact_type(u.MovieSceneSubTrack)
        assert {layer.get_sections()[0].get_sequence().get_name().split("_")[0] for layer in layers} == {"Animation", "Light", "VFX"}
        cut_track, = child.find_tracks_by_type(u.MovieSceneCameraCutTrack)
        cut, = cut_track.get_sections()
        assert cut.get_start_frame() == 0 and cut.get_end_frame() == duration
    points = [u.Vector(x * 100, -y * 100, z * 100) for x, y, z in case["landmarks"]]
    by_camera = {camera["id"]: {s["frame"]: s for s in camera["samples"]}
                 for camera in package["cameras"]}
    sequences = u.GameplayStatics.get_all_actors_of_class(world, u.LevelSequenceActor)
    assert sum(actor.get_sequence() == sequence for actor in sequences) == 1
    player, probe_actor = u.LevelSequencePlayer.create_level_sequence_player(
        world, sequence, u.MovieSceneSequencePlaybackSettings())
    peak = 0
    rolls = []
    for shot in package["shots"]:
        for frame in range(shot["start_frame"], shot["end_frame_exclusive"]):
            component = jump(player, frame)
            assert component and u.Name("B2UE_" + shot["camera_id"]) in component.get_owner().tags, frame
            sample = by_camera[shot["camera_id"]][frame]
            assert abs(component.current_focal_length - sample["focal_length_mm"]) < 1e-4, frame
            for key, (_, prop) in FILMBACK_FIELDS.items():
                actual = component.filmback.get_editor_property(prop)
                assert abs(actual - sample["filmback"][key]) < 1e-4, (name, frame, key, actual, sample["filmback"][key])
            for point, expected in zip(points, case["reference"][frame - first]):
                error = math.hypot(*(size * (a - b) for size, a, b in zip(raster, project(component, point), expected)))
                peak = max(peak, error)
            rolls.append(component.get_world_rotation().roll)
    limit = 0.01 if name == "Montage" else 0.5
    assert peak < limit, (name, peak)
    if name != "Montage":
        index = next(i for i, (a, b) in enumerate(zip(rolls, rolls[1:])) if abs(a - b) > 180)
        frame = first + index
        component = jump(player, frame)
        axis = component.get_right_vector()
        start_roll = component.get_world_rotation().roll
        component = jump(player, frame, 0.5)
        middle = component.get_right_vector()
        assert axis.dot(middle) > 0.99, (name, frame, start_roll, component.get_world_rotation().roll,
                                         axis.dot(middle), str(player.get_current_time()))
    player.stop()
    probe_actor.destroy_actor()
    try:
        import_publication(package, folder)
    except ValueError as error:
        assert "already contains" in str(error)
    else:
        raise AssertionError("A second import should not overwrite assets")

    broken = deepcopy(package)
    broken["cameras"][0]["samples"].pop()
    try:
        import_publication(broken, folder + "Invalid")
    except ValueError as error:
        assert "missing samples" in str(error)
        assert not assets.does_asset_exist(folder + "Invalid/Animatic")
    else:
        raise AssertionError("Import accepted missing samples")
    return dict(frames=len(case["reference"]), max_px=peak, raster=raster, fps=timeline["fps"])


def main():
    root = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir()))
    reopen = os.environ.get("B2UE_REOPEN") == "1"
    report = "camera_reopen_results.json" if reopen else "camera_import_results.json"
    results = {}
    for name, raster in [("Montage", (1920, 1080)), ("Portrait", (1080, 1920)), ("AutoPixels", (1920, 1080))]:
        results[name] = verify_case(root, name, raster, reopen)
        (root / report).write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
