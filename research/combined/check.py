import json
import math
import os
from pathlib import Path
import sys

import unreal as u

root = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir()))
sys.path.insert(0, str(root))
from geometry.import_unreal import import_bundle
from research.camera_import_probe import jump, project

folder = "/Game/Animatics/Combined"
ref = json.loads((root.parent / "reference.json").read_text())
if os.getenv("B2UE_RELOCATED") == "1":
    assert not (root.parent / "publication").exists()
    assert not (root.parent / "original").exists()
    assert u.get_editor_subsystem(u.LevelEditorSubsystem).load_level(folder + "/Animatic")
    world = u.get_editor_subsystem(u.UnrealEditorSubsystem).get_editor_world()
    sequence = u.load_asset(folder + "/LS_Animatic")
else:
    world, sequence = import_bundle(root.parent / "publication", folder)
    # A preview lamp only for the example map. The importer adds no lights.
    lamp = u.get_editor_subsystem(u.EditorActorSubsystem).spawn_actor_from_class(
        u.DirectionalLight, u.Vector(0, 0, 500), u.Rotator(roll=0, pitch=-30, yaw=-90))
    sun = lamp.get_component_by_class(u.DirectionalLightComponent)
    sun.set_mobility(u.ComponentMobility.MOVABLE)
    sun.set_intensity(4.)
    sun.set_cast_shadows(False)
    assert u.EditorLoadingAndSavingUtils.save_map(world, folder + "/Animatic")


def actors(cls):
    return u.GameplayStatics.get_all_actors_of_class(world, cls)


assert len(actors(u.DirectionalLight)) == 1
stage, = actors(u.UsdStageActor)
layer = stage.get_editor_property("root_layer").file_path
assert layer == "Content/Animatics/Combined/Source/geometry.usdc" and (root / layer).is_file(), layer
package = json.loads((root / layer).with_name("cameras.json").read_text())
assert package == ref["package"]
owner, = actors(u.LevelSequenceActor)
assert owner.get_sequence() == sequence
track, = sequence.find_tracks_by_type(u.MovieSceneCinematicShotTrack)
assert len(track.get_sections()) == len(package["shots"]) == 3
for section in track.get_sections():
    layers = section.get_sequence().find_tracks_by_exact_type(u.MovieSceneSubTrack)
    assert {t.get_sections()[0].get_sequence().get_name().split("_")[0] for t in layers} == {
        "Animation", "Light", "VFX"}
component, = [c for actor in actors(u.Actor) for c in actor.get_components_by_class(u.InstancedStaticMeshComponent)]
assert component.static_mesh and component.get_instance_count() == 5
mesh = u.DynamicMesh()
result = u.GeometryScript_AssetUtils.copy_mesh_from_static_mesh(
    component.static_mesh, mesh, u.GeometryScriptCopyMeshFromAssetOptions(),
    u.GeometryScriptMeshReadLOD(lod_type=u.GeometryScriptLODType.RENDER_DATA))
assert result[-1] == u.GeometryScriptOutcomePins.SUCCESS and mesh.get_triangle_count() == 1
valid, *vertices = u.GeometryScript_MeshQueries.get_triangle_positions(mesh, 0)
assert valid and len(vertices) == 3
vertices.sort(key=lambda v: (v.z, v.x))
points, lengths = [], []
for i in range(5):
    t = component.get_instance_transform(i, True)
    a, b, d = [u.MathLibrary.transform_location(t, p) for p in vertices]
    lengths.append((b-a).length())
    points.extend([a, b, d])
assert max(abs(v-100) for v in lengths) < .1, lengths
world_error = max((p-u.Vector(100*x, -100*y, 100*z)).length()
                  for p, (x, y, z) in zip(points, ref["landmarks"]))
assert world_error < .1
player, probe = u.LevelSequencePlayer.create_level_sequence_player(
    world, sequence, u.MovieSceneSequencePlaybackSettings())
first = package["timeline"]["start_frame"]
errors = []
for shot in package["shots"]:
    for frame in range(shot["start_frame"], shot["end_frame_exclusive"]):
        camera = jump(player, frame)
        assert camera and u.Name("B2UE_" + shot["camera_id"]) in camera.get_owner().tags
        expected = ref["reference"][frame-first]
        assert len(expected) == len(points)
        for point, (x, y) in zip(points, expected):
            assert 0 <= x <= 1 and 0 <= y <= 1
            a, b = project(camera, point)
            errors.append(math.hypot((a-x)*1920, (b-y)*1080))
assert len(errors) == 180 and max(errors) < .1, max(errors)
report = dict(layer=layer, metre_cm=lengths, max_world_cm=world_error, shots=len(package["shots"]),
              frames=len(ref["reference"]), projections=len(errors), max_px=max(errors))
(root / "results.json").write_text(json.dumps(report, indent=2) + "\n")
