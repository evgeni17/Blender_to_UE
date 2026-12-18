"""Measure saved Sequencer cameras against Blender's independent projections."""
import json
import math
import os
from pathlib import Path
import sys

import unreal as u

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from camera.import_unreal import import_publication
from research.camera_import_probe import jump, project

root = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir()))
lab = root.parent
data = json.loads((lab / "cameras.json").read_text())
ref = json.loads((lab / "projection.json").read_text())
points = json.loads((lab / "points.json").read_text())
folder = "/Game/Pilot"
reopen = os.environ["PILOT_PHASE"] == "reopen"
if reopen:
    assert u.get_editor_subsystem(u.LevelEditorSubsystem).load_level(folder + "/Animatic")
    world = u.get_editor_subsystem(u.UnrealEditorSubsystem).get_editor_world()
    sequence = u.load_asset(folder + "/LS_Animatic")
else:
    world, sequence = import_publication(data, folder)
    actors = u.get_editor_subsystem(u.EditorActorSubsystem)
    sphere = u.load_asset("/Engine/BasicShapes/Sphere")
    assert sphere
    for i, point in enumerate(points):
        x, y, z = point["xyz"]
        actor = actors.spawn_actor_from_class(u.StaticMeshActor, u.Vector(100*x, -100*y, 100*z))
        actor.static_mesh_component.set_static_mesh(sphere)
        actor.set_actor_scale3d(u.Vector(.05, .05, .05))
        actor.set_actor_label(f"Pilot_{i:03d}")
    assert u.EditorLoadingAndSavingUtils.save_map(world, folder + "/Animatic")

controls = u.GameplayStatics.get_all_actors_of_class(world, u.StaticMeshActor)
positions = {a.get_actor_label(): a.get_actor_location() for a in controls}
assert len(positions) == len(controls) == len(points)
assert all(a.static_mesh_component.static_mesh for a in controls)
assert (sequence.get_playback_start(), sequence.get_playback_end()) == (2019, 2090)
rate = sequence.get_display_rate()
assert (rate.numerator, rate.denominator) == (24, 1)
track, = sequence.find_tracks_by_type(u.MovieSceneCinematicShotTrack)
assert sorted((s.get_start_frame(), s.get_end_frame()) for s in track.get_sections()) == [
    (2019, 2088), (2088, 2090)]
player, probe = u.LevelSequencePlayer.create_level_sequence_player(
    world, sequence, u.MovieSceneSequencePlaybackSettings())
names = {c["name"]: c["id"] for c in data["cameras"]}
assert len(names) == 2
errors = {}
changes = []
previous = None
for frame in range(2019, 2090):
    record = ref[str(frame)]
    component = jump(player, frame)
    assert component and u.Name("B2UE_" + names[record["camera"]]) in component.get_owner().tags, frame
    if previous and record["camera"] != previous:
        changes.append(frame)
    previous = record["camera"]
    offsets = []
    for i, (x, y) in record["coords"].items():
        a, b = project(component, positions[f"Pilot_{int(i):03d}"])
        offsets.append(math.hypot((a-x)*2560, (b-y)*1080))
    assert len(offsets) >= 5
    errors[frame] = dict(count=len(offsets), max_px=max(offsets))
assert changes == [2088]
peak = max(e["max_px"] for e in errors.values())
report = dict(frames=len(errors), raster=[2560, 1080], cut=changes[0], controls=len(points),
              projections=sum(e["count"] for e in errors.values()), max_px=peak,
              key_frames={f:errors[f] for f in (2019, 2053, 2087, 2088, 2089)})
(lab / (os.environ["PILOT_PHASE"] + ".json")).write_text(json.dumps(report, indent=2) + "\n")
assert peak < .5, report
