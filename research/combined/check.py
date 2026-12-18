import json
import math
import os
from pathlib import Path
import sys

import unreal as u

root = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir()))
sys.path.insert(0, str(root))
from geometry.import_unreal import import_bundle, checksum
from geometry.import_skin import import_skin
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
    assets = u.get_editor_subsystem(u.EditorAssetSubsystem)
    mesh_asset, clip = import_skin(root.parent / "skin/Strip.fbx", folder + "/Skin")
    actor = u.get_editor_subsystem(u.EditorActorSubsystem).spawn_actor_from_class(
        u.SkeletalMeshActor, u.Vector(0, 0, -500))
    actor.skeletal_mesh_component.set_skeletal_mesh_asset(mesh_asset)
    track = sequence.add_possessable(actor).add_track(u.MovieSceneSkeletalAnimationTrack)
    section = track.add_section()
    params = section.get_editor_property("params")
    params.set_editor_property("animation", clip)
    section.set_editor_property("params", params)
    section.set_range(101, 110)
    first_child = sequence.find_tracks_by_type(u.MovieSceneCinematicShotTrack)[0].get_sections()[0].get_sequence()
    layers = [t.get_sections()[0].get_sequence() for t in first_child.find_tracks_by_exact_type(u.MovieSceneSubTrack)]
    for seq in [sequence, first_child, *layers]:
        manual = seq.add_track(u.MovieSceneAudioTrack)
        manual.set_display_name("Manual")
        assert assets.save_loaded_asset(seq, only_if_is_dirty=False)
    assert u.EditorLoadingAndSavingUtils.save_map(world, folder + "/Animatic")
    content = root / "Content" / folder[6:]
    source = content / "Source"
    manifest = source / "publication.json"

    def snapshot(files):
        return {p: (p.stat().st_mtime_ns, checksum(p)) for p in files}

    def state():
        return json.loads(manifest.read_text())

    def positions():
        ism, = [c for a in u.GameplayStatics.get_all_actors_of_class(world, u.Actor)
                for c in a.get_components_by_class(u.InstancedStaticMeshComponent)]
        return {uid: ism.get_instance_transform(index, True).translation
                for uid, (_, index) in state()["placements"].items()}

    original = state()
    before = positions()
    untouched = snapshot([source / "geometry.usdc", content / "Animatic.umap",
                          *content.glob("shots/*/sub/*.uasset"), *content.glob("Skin/*.uasset")])
    assert import_bundle(root.parent / "edit", folder, mode="cameras") == (world, sequence)
    assert snapshot(untouched) == untouched
    assert state()["placements"] == original["placements"]
    cameras = snapshot([source / "cameras.json", *content.rglob("*.uasset")])
    assert import_bundle(root.parent / "move", folder, mode="geometry") == (world, sequence)
    assert snapshot(cameras) == cameras
    after = positions()
    assert sorted(round((after[k]-v).length(), 2) for k, v in before.items()) == [0, 0, 0, 0, 25]
    assert state()["placements"].keys() == original["placements"].keys()
    assert state()["sha256"]["geometry.usdc"] != original["sha256"]["geometry.usdc"]
    import_bundle(root.parent / "publication", folder, mode="geometry")
    repeat = snapshot(p for p in content.rglob("*") if p.is_file())
    assert import_bundle(source, folder) == (world, sequence)
    foreign = root.parent / "foreign"
    foreign.mkdir()
    (foreign / "cameras.json").write_text(json.dumps(dict(ref["package"], scene_id="foreign")))
    try:
        import_bundle(foreign, folder, mode="cameras")
    except ValueError as error:
        assert "Different Blender scene" in str(error)
    else:
        raise AssertionError("Replaced a different scene")
    assert snapshot(repeat) == repeat


def actors(cls):
    return u.GameplayStatics.get_all_actors_of_class(world, cls)


lamp, = actors(u.DirectionalLight)
assert lamp.get_component_by_class(u.DirectionalLightComponent).intensity == 4.
assert len(actors(u.SkeletalMeshActor)) == 1
skeletal, = [t for b in sequence.get_bindings() for t in b.get_tracks()
             if isinstance(t, u.MovieSceneSkeletalAnimationTrack)]
clip_section, = skeletal.get_sections()
assert clip_section.get_start_frame() == 101 and clip_section.get_end_frame() == 110
assert isinstance(clip_section.get_editor_property("params").get_editor_property("animation"), u.AnimSequence)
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
child = min(track.get_sections(), key=lambda s: s.get_start_frame()).get_sequence()
for seq in [sequence, child, *(t.get_sections()[0].get_sequence()
                              for t in child.find_tracks_by_exact_type(u.MovieSceneSubTrack))]:
    assert sum(str(t.get_display_name()) == "Manual" for t in seq.get_tracks()) == 1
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
