"""Verify saved tracks, colors, actor counts and actual poses after restart."""
import json
import math
from pathlib import Path
import unreal as u

lab = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir()))
index = json.loads((lab / "multi/scenes.json").read_text())
for item in index["scenes"]:
    target = "/Game/Multi/" + item["folder"]
    package = json.loads((lab / "multi_edit" / item["folder"] / "cameras.json").read_text())
    assert u.get_editor_subsystem(u.LevelEditorSubsystem).load_level(target + "/Animatic")
    world = u.get_editor_subsystem(u.UnrealEditorSubsystem).get_editor_world()
    owner, = u.GameplayStatics.get_all_actors_of_class(world, u.LevelSequenceActor)
    seq = u.load_asset(target + "/LS_Animatic")
    assert owner.get_sequence() == seq
    assert seq.get_display_rate().numerator == package["timeline"]["fps"]["numerator"]
    assert u.get_editor_subsystem(u.EditorAssetSubsystem).get_metadata_tag(seq, "B2UE_SceneId") == item["scene_id"]
    track, = seq.find_tracks_by_type(u.MovieSceneCinematicShotTrack)
    section, = track.get_sections()
    names = [str(binding.get_display_name()) for binding in section.get_sequence().get_bindings()]
    assert package["cameras"][0]["name"] in names, names
    animated = seq.get_playback_end() == 7
    for cls in (u.SkeletalMeshActor, u.GeometryCacheActor):
        assert len(u.GameplayStatics.get_all_actors_of_class(world, cls)) == int(animated)

folder = "/Game/Animated"
assert u.get_editor_subsystem(u.LevelEditorSubsystem).load_level(folder + "/Animatic")
world = u.get_editor_subsystem(u.UnrealEditorSubsystem).get_editor_world()
seq = u.load_asset(folder + "/LS_Animatic")
actors = lambda cls: u.GameplayStatics.get_all_actors_of_class(world, cls)
person, = actors(u.SkeletalMeshActor)
deform, = actors(u.GeometryCacheActor)
stage, = actors(u.UsdStageActor)
assert len(actors(u.DirectionalLight)) == 4
assert sum(c.get_instance_count() for a in actors(u.Actor)
           for c in a.get_components_by_class(u.InstancedStaticMeshComponent)) == 1
shots, = seq.find_tracks_by_type(u.MovieSceneCinematicShotTrack)
assert sorted(s.get_start_frame() for s in shots.get_sections()) == [0, 4]
assert "Manual" in [str(t.get_display_name()) for t in seq.find_tracks_by_type(u.MovieSceneAudioTrack)]
for cls in (u.MovieSceneSkeletalAnimationTrack, u.MovieSceneGeometryCacheTrack):
    track, = [t for b in seq.get_bindings() for t in b.get_tracks() if isinstance(t, cls)]
    section, = track.get_sections()
    assert (section.get_start_frame(), section.get_end_frame()) == (0, 7)
skin = person.skeletal_mesh_component
cache = deform.get_component_by_class(u.GeometryCacheComponent)
for comp in (skin, cache):
    assert comp.get_material(0).get_name().startswith("M_Tint"), comp.get_material(0)
assert abs(cache.get_duration() - 7/24) < .001
clip = u.load_asset(folder + "/Motion/Skin_000/Skin_000_Anim")
errors = []
for i, frame in enumerate(json.loads((lab / "bones.json").read_text())):
    pose = u.AnimPoseExtensions.get_anim_pose_at_time(clip, i/24, u.AnimPoseEvaluationOptions())
    for name, point in zip(("Root", "Tip"), frame):
        pos = u.AnimPoseExtensions.get_bone_pose(pose, name, u.AnimPoseSpaces.WORLD).translation
        errors.append(math.dist(point, (pos.x, pos.y, pos.z)))
assert max(errors) < .05, errors

timeline = u.LevelSequenceEditorBlueprintLibrary
skin.set_update_animation_in_editor(False)
skin.set_editor_property("visibility_based_anim_tick_option",
                         u.VisibilityBasedAnimTickOption.ALWAYS_TICK_POSE_AND_REFRESH_BONES)
assert timeline.open_level_sequence(seq)


def points(component):
    mesh = u.DynamicMesh()
    ret = u.GeometryScript_SceneUtils.copy_mesh_from_component(
        component, mesh, u.GeometryScriptCopyMeshFromComponentOptions(), True)
    assert ret[-1] == u.GeometryScriptOutcomePins.SUCCESS, ret
    result = set()
    for i in range(mesh.get_triangle_count()):
        ok, *verts = u.GeometryScript_MeshQueries.get_triangle_positions(mesh, i)
        assert ok
        result.update((v.x, v.y, v.z) for v in verts)
    return result


def frames():
    vertices = json.loads((lab / "vertices.json").read_text())
    deviations = []
    times = []
    for i, frame in enumerate(json.loads((lab / "bones.json").read_text())):
        p = u.MovieSceneSequencePlaybackParams()
        p.frame = u.FrameTime(frame_number=u.FrameNumber(i))
        p.position_type = u.MovieScenePositionType.FRAME
        p.update_method = u.UpdatePositionMethod.JUMP
        timeline.set_global_position(p)
        timeline.force_update()
        timeline.set_global_position(p)
        for _ in range(4):
            yield
        times.append(cache.get_animation_time())
        for component, expected in zip((skin, cache), vertices[i]):
            actual = points(component)
            assert len(actual) == len(expected), (i, component, actual, expected)
            for point in expected:
                nearest = min(actual, key=lambda v: math.dist(v, point))
                deviations.append(math.dist(nearest, point))
                actual.remove(nearest)
        for name, point in zip(("Root", "Tip"), frame):
            pos = skin.get_socket_location(name)
            errors.append(math.dist(point, (pos.x, pos.y, pos.z)))
    assert max(errors) < .05, errors
    assert max(deviations) < .1, deviations
    assert all(abs(t - i/24) < .001 for i, t in enumerate(times)), times
    (lab / "reopen.txt").write_text(f"PASS reopen, max bone error {max(errors)} cm, max vertex error {max(deviations)} cm, cache times {times}")


steps = frames()


def tick(delta):
    if steps.gi_running:
        return
    try:
        next(steps)
        return
    except StopIteration:
        pass
    except Exception:
        import traceback
        (lab / "reopen.err").write_text(traceback.format_exc())
    u.unregister_slate_post_tick_callback(handle)
    u.EditorPythonScripting.set_keep_python_script_alive(False)


u.EditorPythonScripting.set_keep_python_script_alive(True)
handle = u.register_slate_post_tick_callback(tick)
