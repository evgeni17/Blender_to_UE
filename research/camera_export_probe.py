"""Regression cases for the Blender camera publisher. Run in a throwaway process."""

import json
from pathlib import Path
import sys

import bpy
from mathutils import Matrix

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from camera.export_blender import CAMERA_ID, build_publication, camera_axes, publish
from research.camera_fixture import build_camera_rig


def ranges(package):
    names = {camera["id"]: camera["name"] for camera in package["cameras"]}
    return [(shot["start_frame"], shot["end_frame_exclusive"], names[shot["camera_id"]])
            for shot in package["shots"]]


def expect_error(message, call):
    try:
        call()
    except ValueError as error:
        assert message in str(error), str(error)
    else:
        raise AssertionError(f"Expected {message!r}")


def main():
    # Slight non-orthogonality after evaluating a deep constraint hierarchy.
    basis = Matrix.Identity(3)
    basis[1][2] = 1.224e-6
    right, up, back = camera_axes(basis, "rig", 2267)
    assert abs(up.dot(back)) < 1e-7 and right.cross(up).dot(back) > 0.999999
    basis[1][2] = 0.001
    expect_error("sheared", lambda: camera_axes(basis, "rig", 1))
    for scale, reason in ((-1, "mirrored"), (0, "singular")):
        expect_error(reason, lambda: camera_axes(Matrix.Diagonal((scale, 1, 1)), "rig", 1))

    directory = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    source = directory / "fixture.blend"
    output = directory / "cameras.json"
    assert not source.exists(), "Use a fresh output directory"
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 101, 112
    scene.render.fps, scene.render.fps_base = 24, 1.001
    scene.render.resolution_x, scene.render.resolution_y = 1920, 1080
    scene.render.resolution_percentage = 50
    build_camera_rig(scene, (101, 106, 107))
    a, b = scene.objects["CamA"], scene.objects["CamB"]

    scene.timeline_markers.clear()
    scene.timeline_markers.new("Animation note", frame=106)
    scene.camera = a
    scene.frame_set(105, subframe=0.25)
    single, _ = build_publication(scene)
    assert ranges(single) == [(101, 113, "CamA")]
    assert single["image"] == dict(width=960, height=540, pixel_aspect=dict(numerator=1, denominator=1))
    assert single["timeline"]["fps"] == dict(numerator=24000, denominator=1001)
    assert (scene.frame_current, scene.frame_subframe, scene.camera) == (105, 0.25, a)
    (directory / "single.json").write_text(json.dumps(single), encoding="utf-8")

    scene.timeline_markers.new("On B", frame=106).camera = b
    scene.timeline_markers.new("Return to A", frame=107).camera = a
    before_first, _ = build_publication(scene)
    assert ranges(before_first) == [(101, 107, "CamB"), (107, 113, "CamA")]
    earliest = scene.timeline_markers.new("On A", frame=99)
    earliest.camera = a
    montage, _ = build_publication(scene)
    assert ranges(montage) == [(101, 106, "CamA"), (106, 107, "CamB"), (107, 113, "CamA")]
    assert montage["shots"][0]["camera_id"] == montage["shots"][2]["camera_id"]
    assert montage["shots"][0]["id"] != montage["shots"][2]["id"]
    b_samples = next(camera["samples"] for camera in montage["cameras"] if camera["name"] == "CamB")
    assert [sample["frame"] for sample in b_samples] == [106]
    assert abs(b_samples[0]["filmback"]["offset_x_mm"] - 2.7) < 1e-5

    duplicate = scene.timeline_markers.new("Duplicate cut", frame=106)
    duplicate.camera = a
    expect_error("share frame 106", lambda: build_publication(scene))
    scene.timeline_markers.remove(duplicate)

    b.data.type = "ORTHO"
    expect_error("ORTHO projection at frame 106", lambda: build_publication(scene))
    b.data.type = "PERSP"
    assert (scene.frame_current, scene.frame_subframe, scene.camera) == (105, 0.25, a)

    editor = scene.sequence_editor_create()
    first = editor.strips.new_effect("A", "COLOR", 1, 101, length=11)
    second = editor.strips.new_effect("B", "COLOR", 2, 101, length=11)
    transition = editor.strips.new_effect("Fade", "CROSS", 3, 101, input1=first, input2=second)
    expect_error("'Fade' (transition CROSS)", lambda: build_publication(scene))
    for strip in [first, second, transition]:
        strip.mute = True
    late_strip = editor.strips.new_effect("Outside", "COLOR", 5, 113, length=8)
    clip_scene = bpy.data.scenes.new("Clip source")
    clip = editor.strips.new_scene("Retimed shot", clip_scene, 4, 101)
    clip.retiming_keys.add(timeline_frame=104)
    expect_error("'Retimed shot' (retiming SCENE)", lambda: build_publication(scene))
    clip.mute = True

    bpy.ops.wm.save_as_mainfile(filepath=str(source))
    expect_error("--save-ids", lambda: publish(scene, output))
    assert not output.exists()
    saved = publish(scene, output, save_ids=True)
    bpy.ops.wm.open_mainfile(filepath=str(source), load_ui=False)
    scene = bpy.context.scene
    assert publish(scene, output) == saved

    a = scene.objects["CamA"]
    a.name = "Renamed camera"
    renamed = publish(scene, output)
    assert [s["id"] for s in renamed["shots"]] == [s["id"] for s in saved["shots"]]
    assert [s["camera_id"] for s in renamed["shots"]] == [s["camera_id"] for s in saved["shots"]]

    copy = a.copy()
    scene.collection.objects.link(copy)
    assert copy.get(CAMERA_ID) == a.get(CAMERA_ID)
    expect_error("shares b2ue_camera_id", lambda: build_publication(scene))
    bpy.data.objects.remove(copy, do_unlink=True)

    scene.timeline_markers["Return to A"].frame = 108
    old_bytes = output.read_bytes()
    expect_error("--accept-identity-changes", lambda: publish(scene, output, save_ids=True))
    assert output.read_bytes() == old_bytes
    changed = publish(scene, output, save_ids=True, accept_changes=True)
    assert [s["id"] for s in changed["shots"][:2]] == [s["id"] for s in saved["shots"][:2]]
    assert changed["shots"][2]["id"] != saved["shots"][2]["id"]
    assert ranges(changed) == [(101, 106, "Renamed camera"), (106, 108, "CamB"), (108, 113, "Renamed camera")]
    print("Camera publisher checks passed")


if __name__ == "__main__":
    main()
