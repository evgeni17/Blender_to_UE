"""Compare both importers in a disposable Unreal Editor project."""
from fractions import Fraction
from itertools import groupby
import json
import math
from pathlib import Path
import sys
import traceback

import unreal as u

sys.path.insert(0, str(Path(__file__).resolve().parent))
from camera_sequence import build_sequence, new_sequence


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def bfu_sequence(folder, name, fix_timing):
    data = read_json(folder / "bfu" / "ImportSequencerData.json")
    sys.path.insert(0, data["info"]["addon_path"])
    from bfu_import_module import sequencer_import, sequencer_utils

    seq = new_sequence(name)
    # The stock importer uses a modal asset-creation dialog.
    create_with_dialog = sequencer_utils.create_new_sequence
    sequencer_utils.create_new_sequence = lambda: seq
    try:
        if not sequencer_import.ready_for_sequence_import():
            raise RuntimeError("Enable Editor Scripting Utilities and Sequencer Scripting")
        create_sequencer = headless_importer(sequencer_import, fix_timing)
        create_sequencer(data, show_finished_popup=False)
    finally:
        sequencer_utils.create_new_sequence = create_with_dialog
        sys.path.pop(0)
    return seq


def headless_importer(module, fix_timing):
    """Skip editor UI and optionally test timing edits in the pinned importer."""
    import inspect
    import textwrap

    # BFU 4.4.8 match strings below are excerpts from sequencer_import.py.
    # SPDX-FileCopyrightText: Xavier Loux (BleuRaven)
    # SPDX-License-Identifier: GPL-3.0-or-later
    # https://github.com/xavier150/Blender-For-UnrealEngine-Addons/blob/ea415063a014ac519e9f9f80e5e7a4458b2356a2/blender_for_unrealengine/bfu_import_module/sequencer_import.py
    # See ../addon/COPYING. The test applies local edits in memory only.
    source = textwrap.dedent(inspect.getsource(module.create_sequencer))
    replacements = [("unreal.EditorAssetLibrary.sync_browser_to_objects([seq.get_path_name()])", "pass")]
    if fix_timing:
        replacements.extend([
            ("seq.set_display_rate(myFFrameRate)", """rate = Fraction(sequencer_frame_rate_numerator) / Fraction(f"{sequencer_frame_rate_denominator:.7g}")
    seq.set_display_rate(unreal.FrameRate(rate.numerator, rate.denominator))"""),
            ("seq.set_playback_end_seconds((sequencer_frame_end-secure_crop)/float(sequencer_frame_rate_numerator))",
             "seq.set_playback_end(sequencer_frame_end)"),
            ("seq.set_playback_start_seconds(sequencer_frame_start/float(sequencer_frame_rate_numerator))",
             "seq.set_playback_start(sequencer_frame_start)"),
            ('camera_cut_section.set_end_frame_seconds((section["end_time"]-secure_crop)/float(sequencer_frame_rate_numerator))\n'
             '        camera_cut_section.set_start_frame_seconds(section["start_time"]/float(sequencer_frame_rate_numerator))',
             'camera_cut_section.set_range(section["start_time"], section["end_time"])'),
        ])
    for old, new in replacements:
        if source.count(old) != 1:
            raise RuntimeError("Unexpected BFU source revision")
        source = source.replace(old, new)
    namespace = dict(vars(module), Fraction=Fraction)
    exec(compile(source, module.__file__, "exec"), namespace)
    return namespace["create_sequencer"]


def project(component, points, size):
    width, height = size
    position = component.get_world_location()
    directions = (component.get_forward_vector(), component.get_right_vector(), component.get_up_vector())
    focal = width / (2 * math.tan(math.radians(component.get_horizontal_field_of_view()) / 2))
    cx = width * (1 - component.get_horizontal_projection_offset()) / 2
    cy = height * (1 + component.get_vertical_projection_offset()) / 2
    pixels = []
    for point in points:
        delta = point - position
        depth, x, y = [delta.dot(axis) for axis in directions]
        if depth <= 0:
            return []
        pixels.append([cx + focal * x / depth, cy - focal * y / depth])
    return pixels


def measure(seq, reference, expected_rate, expected_cuts, tolerance):
    world = u.get_editor_subsystem(u.UnrealEditorSubsystem).get_editor_world()
    display = seq.get_display_rate()
    ticks = seq.get_tick_resolution()
    tick_rate = Fraction(ticks.numerator, ticks.denominator)
    rate = Fraction(display.numerator, display.denominator)
    frames = reference["frames"]
    expected_range = [frames[0]["frame"], frames[-1]["frame"] + 1]
    expected_sections = []
    for name, run in groupby(frames, key=lambda frame: frame["name"]):
        samples = list(run)
        expected_sections.append([samples[0]["frame"], samples[-1]["frame"] + 1, name])
    assert expected_sections == expected_cuts
    cut_tracks = seq.find_tracks_by_type(u.MovieSceneCameraCutTrack)
    if len(cut_tracks) != 1:
        raise RuntimeError(f"Expected one Camera Cut track, got {len(cut_tracks)}")
    sections = sorted(cut_tracks[0].get_sections(), key=lambda s: s.get_start_frame_seconds())
    sections_at_ticks = [
        [round(section.get_start_frame_seconds() * float(tick_rate)),
         round(section.get_end_frame_seconds() * float(tick_rate))]
        for section in sections
    ]
    cuts = [
        [float(Fraction(start) * rate / tick_rate), float(Fraction(end) * rate / tick_rate)]
        for start, end in sections_at_ticks
    ]
    playback_ticks = [round(seq.get_playback_start_seconds() * float(tick_rate)),
                      round(seq.get_playback_end_seconds() * float(tick_rate))]
    actual_seconds = [[float(Fraction(t) / tick_rate) for t in pair] for pair in sections_at_ticks]
    expected_seconds = [[float(Fraction(f) / expected_rate) for f in pair[:2]]
                        for pair in expected_sections]
    duration = float(Fraction(playback_ticks[1] - playback_ticks[0]) / tick_rate)
    expected_duration = float(Fraction(len(frames)) / expected_rate)
    target_ticks = [[Fraction(frame) * tick_rate / expected_rate for frame in pair[:2]]
                    for pair in expected_sections]
    timing_correct = (rate == expected_rate and sections_at_ticks == target_ticks
                      and playback_ticks == [Fraction(frame) * tick_rate / expected_rate
                                             for frame in expected_range])

    points = [u.Vector(x * 100, -y * 100, z * 100) for x, y, z in reference["landmarks"]]
    player, owner = u.LevelSequencePlayer.create_level_sequence_player(
        world, seq, u.MovieSceneSequencePlaybackSettings())
    names = {frame["name"] for frame in frames}
    bindings = {}
    for binding in seq.get_bindings():
        name = str(binding.get_display_name())
        if name in names:
            bindings[name] = seq.get_binding_id(binding)
    if set(bindings) != names:
        raise RuntimeError(f"Unmatched camera bindings: {names - bindings.keys()}")
    bad_cameras, bad_projections, checks = [], [], []
    for sample in frames:
        frame = sample["frame"]
        params = u.MovieSceneSequencePlaybackParams()
        params.frame = u.FrameTime(frame_number=u.FrameNumber(frame))
        params.position_type = u.MovieScenePositionType.FRAME
        params.update_method = u.UpdatePositionMethod.JUMP
        player.set_playback_position(params)
        camera = player.get_active_camera_component()
        label = next((name for name, binding in bindings.items()
                      if camera and camera.get_owner() in player.get_bound_objects(binding)), None)
        pixels = project(camera, points, reference["size"]) if camera else []
        error = max(math.dist(a, b) for a, b in zip(pixels, sample["pixels"])) if pixels else None
        if label != sample["name"]:
            bad_cameras.append(frame)
        if error is None or error >= tolerance:
            bad_projections.append(frame)
        checks.append(dict(frame=frame, label=label, error_px=error,
                           lens_mm=camera.current_focal_length if camera else None))
    player.stop()
    owner.destroy_actor()
    errors = [c["error_px"] for c in checks if c["error_px"] is not None]
    return dict(
        rate=[display.numerator, display.denominator], tick_rate=[ticks.numerator, ticks.denominator],
        expected_rate=[expected_rate.numerator, expected_rate.denominator],
        playback_frames=[seq.get_playback_start(), seq.get_playback_end()],
        playback_ticks=playback_ticks, expected_playback_frames=expected_range,
        cuts_frames=cuts, cuts_ticks=sections_at_ticks, expected_cuts=expected_sections,
        cut_seconds=actual_seconds, expected_cut_seconds=expected_seconds,
        duration_seconds=duration, expected_duration_seconds=expected_duration,
        first_frame=checks[0], last_frame=checks[-1],
        samples=len(checks), projected_samples=len(errors), max_px=max(errors, default=None),
        first_wrong_camera=next(iter(bad_cameras), None), wrong_cameras=len(bad_cameras),
        first_bad_projection=next(iter(bad_projections), None), bad_projections=len(bad_projections),
        timing_correct=timing_correct, passed=timing_correct and not bad_cameras and not bad_projections)


def main():
    root = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir()))
    cases = {
        "short24": (Fraction(24), [[101, 106, "CamA"], [106, 110, "CamB"], [110, 113, "CamA"]]),
        "short23976": (Fraction(24000, 1001), [[101, 106, "CamA"], [106, 110, "CamB"], [110, 113, "CamA"]]),
        "long23976": (Fraction(24000, 1001), [[101, 1101, "CamA"], [1101, 1110, "CamB"], [1110, 1113, "CamA"]]),
    }
    results = {}
    output = root / "comparison.json"
    for case, (rate, cuts) in cases.items():
        folder = root / case
        reference = read_json(folder / "reference.json")
        actual_source_rate = reference["fps"] / reference["fps_base"]
        assert math.isclose(float(rate), actual_source_rate, rel_tol=1e-7)
        results[case] = {}
        for route in ("control", "bfu", "bfu_timing"):
            name = f"LS_{case}_{route}"
            try:
                if route == "control":
                    seq, _, _ = build_sequence(read_json(folder / "control.json"), name)
                else:
                    seq = bfu_sequence(folder, name, fix_timing=route == "bfu_timing")
                tolerance = 0.01 if case == "short23976" else 0.5
                results[case][route] = measure(seq, reference, rate, cuts, tolerance)
            except Exception:
                results[case][route] = dict(error=traceback.format_exc(), passed=False)
            output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    assert all(result["control"]["passed"] for result in results.values()), str(output)
    assert all("error" not in stats for case in results.values() for stats in case.values()), str(output)


if __name__ == "__main__":
    main()
