import json
import os
from pathlib import Path
import sys
import unreal as u

lab = Path(__file__).resolve().parent
sys.path.insert(0, str(lab))
from geometry.import_motion import import_motion
from research.camera_import_probe import jump

folder = "/Game/Animatics/Motion"
reopen = os.getenv("REOPEN") == "1"
if reopen:
    assert u.get_editor_subsystem(u.LevelEditorSubsystem).load_level(folder + "/Animatic")
    world = u.get_editor_subsystem(u.UnrealEditorSubsystem).get_editor_world()
    sequence = u.load_asset(folder + "/LS_Animatic")
else:
    world, sequence = import_motion(lab, folder)
expected = json.loads((lab / "reference.json").read_text())
actors = {str(a.tags[0])[5:]: a for a in u.GameplayStatics.get_all_actors_of_class(world, u.StaticMeshActor)
          if a.tags and str(a.tags[0]).startswith("B2UE_")}
assert len(actors) == len(sequence.get_possessables()) == 5, actors
mesh = u.DynamicMesh()
assets = {a.static_mesh_component.static_mesh for a in actors.values()}
asset, = assets
result = u.GeometryScript_AssetUtils.copy_mesh_from_static_mesh(
    asset, mesh, u.GeometryScriptCopyMeshFromAssetOptions(),
    u.GeometryScriptMeshReadLOD(lod_type=u.GeometryScriptLODType.RENDER_DATA))
assert result[-1] == u.GeometryScriptOutcomePins.SUCCESS
valid, *points = u.GeometryScript_MeshQueries.get_triangle_positions(mesh, 0)
assert valid and len(points) == 3
points.sort(key=lambda v: (v.z, v.x))
player, owner = u.LevelSequencePlayer.create_level_sequence_player(
    world, sequence, u.MovieSceneSequencePlaybackSettings())
errors = []
for f in list(range(101, 113)) + [106, 105, 110, 109, 101]:
    camera = jump(player, f)
    assert camera
    current = expected[str(f)]
    visible = {key for key, a in actors.items() if not a.get_editor_property("hidden")}
    assert visible == set(current), (f, visible, list(current))
    for key, corners in current.items():
        t = actors[key].get_actor_transform()
        for v, point in zip(points, corners):
            errors.append((u.MathLibrary.transform_location(t, v) - u.Vector(*point)).length())
assert max(errors) < .1, max(errors)
report = dict(ids=sorted(actors), frames=len(expected), checks=len(errors), max_cm=max(errors))
(lab / ("reopen.json" if reopen else "results.json")).write_text(json.dumps(report, indent=2)+"\n")
