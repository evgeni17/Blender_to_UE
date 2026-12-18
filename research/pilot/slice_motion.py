"""Preserve a tracked bone-tip marker through a camera edit and restart."""
import json
import math
import os
from pathlib import Path
import sys
import time

import unreal as u

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from camera.import_unreal import linear_key, section_for, save_sequence
from geometry.import_unreal import checksum, import_bundle
from research.camera_import_probe import jump, project

root = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir()))
lab = root.parent
folder = "/Game/PilotSlice"
phase = os.environ["PILOT_PHASE"]
motion = json.loads((lab / "motion.json").read_text())
samples = motion["samples"]
source = root / "Content/PilotSlice/Source"
assets = u.get_editor_subsystem(u.EditorAssetSubsystem)


def signature():
    usd = source / "geometry.usdc"
    state = json.loads((source / "publication.json").read_text())
    assert len(state["placements"]) == 59
    return checksum(usd), usd.stat().st_mtime_ns, state["placements"]


if phase == "update":
    world, sequence = import_bundle(lab / "packed", folder)
    actor = u.get_editor_subsystem(u.EditorActorSubsystem).spawn_actor_from_class(
        u.StaticMeshActor, u.Vector(*samples[0]["xyz"]))
    actor.set_actor_label("MotionControl")
    actor.static_mesh_component.set_mobility(u.ComponentMobility.MOVABLE)
    actor.static_mesh_component.set_static_mesh(u.load_asset("/Engine/BasicShapes/Sphere"))
    actor.set_actor_scale3d(u.Vector(.05, .05, .05))
    binding = sequence.add_possessable(actor)
    track = binding.add_track(u.MovieScene3DTransformTrack)
    section = section_for(track, samples[0]["frame"], samples[-1]["frame"]+1)
    channels = section.get_all_channels()[:3]
    for sample in samples:
        for channel, value in zip(channels, sample["xyz"]):
            linear_key(channel, u.FrameNumber(sample["frame"]), value)
    save_sequence(assets, sequence)
    assert u.EditorLoadingAndSavingUtils.save_map(world, folder + "/Animatic")
    before = signature()
    initial = checksum(source / "cameras.json")
    start = time.perf_counter()
    assert import_bundle(lab / "edit", folder, mode="cameras") == (world, sequence)
    elapsed = time.perf_counter() - start
    assert initial != checksum(source / "cameras.json")
    assert before == signature()
    (lab / "camera_update.json").write_text(json.dumps(dict(update_ms=round(elapsed*1000,2),
                                                          usd_unchanged=True)))
else:
    world, sequence = import_bundle(source, folder)
assert signature()[0] == checksum(lab / "packed/geometry.usdc")
assert checksum(source / "cameras.json") == checksum(lab / "edit/cameras.json")
actors = u.GameplayStatics.get_all_actors_of_class(world, u.Actor)
marker, = [a for a in actors if a.get_actor_label() == "MotionControl"]
assert sum(c.get_instance_count() for a in actors
           for c in a.get_components_by_class(u.InstancedStaticMeshComponent)) == 59
player, probe = u.LevelSequencePlayer.create_level_sequence_player(
    world, sequence, u.MovieSceneSequencePlaybackSettings())
distances, errors = [], []
for sample in samples:
    camera = jump(player, sample["frame"])
    point = marker.get_actor_location()
    distances.append((point-u.Vector(*sample["xyz"])).length())
    x, y = project(camera, point)
    a, b = sample["uv"]
    errors.append(math.hypot((x-a)*2560, (y-b)*1080))
report = dict(frames=len(samples), max_error_cm=max(distances), max_error_px=max(errors),
              displacement_cm=motion["displacement_cm"])
(lab / (phase + ".json")).write_text(json.dumps(report, indent=2)+"\n")
assert max(distances) < .1 and max(errors) < .5, report
