"""Measure frame stepping after reopening the persisted pilot map."""
import array
import json
from pathlib import Path
import sys
import time
import traceback

import unreal as u

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from research.camera_import_probe import jump

lab = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).parent
editor = u.get_editor_subsystem(u.UnrealEditorSubsystem)
level = u.get_editor_subsystem(u.LevelEditorSubsystem)
assert level.load_level("/Game/Expanded/Animatic")
world = editor.get_editor_world()
seq = u.load_asset("/Game/Expanded/LS_Animatic")
shots = json.loads((lab/"cameras.json").read_text())["shots"]
expected = {i:u.Name("B2UE_"+s["camera_id"]) for s in shots
            for i in range(s["start_frame"],s["end_frame_exclusive"])}
assert sorted(expected) == list(range(2019,2436))
offset = 2019 - seq.get_playback_start()
assert offset in (0, 2019) and seq.get_playback_end() == 2436 - offset
person, = u.GameplayStatics.get_all_actors_of_class(world,u.SkeletalMeshActor)
actor, = u.GameplayStatics.get_all_actors_of_class(world,u.GeometryCacheActor)
cache = actor.get_component_by_class(u.GeometryCacheComponent)
count = sum(bool(c.static_mesh) and a.get_actor_label() != "Preview Background" for a in u.GameplayStatics.get_all_actors_of_class(world,u.Actor)
            for c in a.get_components_by_class(u.StaticMeshComponent))
assert count == 824, count


player, probe = u.LevelSequencePlayer.create_level_sequence_player(
    world, seq, u.MovieSceneSequencePlaybackSettings())


timeline = u.LevelSequenceEditorBlueprintLibrary
comp = person.skeletal_mesh_component
comp.set_update_animation_in_editor(False)
comp.set_editor_property("visibility_based_anim_tick_option",
                         u.VisibilityBasedAnimTickOption.ALWAYS_TICK_POSE_AND_REFRESH_BONES)


def move(i):
    p = u.MovieSceneSequencePlaybackParams()
    p.frame = u.FrameTime(frame_number=u.FrameNumber(i - offset))
    p.position_type = u.MovieScenePositionType.FRAME
    p.update_method = u.UpdatePositionMethod.JUMP
    timeline.set_global_position(p)
    timeline.force_update()
    level.editor_invalidate_viewports()


def frames():
    for _ in range(25):
        yield
    for i in sorted(expected):
        camera = jump(player,i - offset)
        assert camera and expected[i] in camera.get_owner().tags,i
    player.stop()
    assert timeline.open_level_sequence(seq)
    timeline.set_lock_camera_cut_to_viewport(True)
    level.editor_set_game_view(True)
    for value in ("r.VSyncEditor 0","t.MaxFPS 0","r.ScreenPercentage 100",
                  "r.GPUCsvStatsEnabled 1","r.MotionBlurQuality 0"):
        u.SystemLibrary.execute_console_command(world,value)
    for i in range(120):
        move(2019+i%60)
        yield
    u.SystemLibrary.execute_console_command(world,"csvprofile frames=440")
    for _ in range(10):
        move(2019)
        yield
    ticks = []
    for i in range(2019,2436):
        start = time.perf_counter()
        move(i)
        yield
        ticks.append((time.perf_counter()-start)*1000)
    for _ in range(45):
        move(2435)
        yield
    (lab/"ticks.json").write_text(json.dumps(ticks))
    checks = {}
    for key in json.loads((lab/"skin_reference.json").read_text()):
        move(int(key))
        move(int(key))
        for _ in range(4):
            yield
        mesh = u.DynamicMesh()
        ret = u.GeometryScript_SceneUtils.copy_mesh_from_component(
            comp,mesh,u.GeometryScriptCopyMeshFromComponentOptions(),True)
        assert ret[-1] == u.GeometryScriptOutcomePins.SUCCESS, ret
        points = array.array("f")
        for j in range(mesh.get_vertex_count()):
            v, valid = u.GeometryScript_MeshQueries.get_vertex_position(mesh,j)
            if valid:
                points.extend((v.x,v.y,v.z))
        (lab/("skin"+key+".bin")).write_bytes(points.tobytes())
        checks[key] = dict(vertices=len(points)//3, time=cache.get_animation_time())
        (lab/"checks.json").write_text(json.dumps(checks))
    size = editor.get_level_viewport_size()
    (lab/"profile.json").write_text(json.dumps(dict(meshes=count, frames=len(ticks),
        viewport=[size.x,size.y], shots=len(shots), fps=1000*len(ticks)/sum(ticks), p95_ms=sorted(ticks)[396])))


steps = frames()
def tick(delta):
    # Long USD loads can pump Slate events before the outer callback returns.
    if steps.gi_running:
        return
    try:
        next(steps)
        return
    except StopIteration:
        pass
    except Exception:
        (lab / "error.txt").write_text(traceback.format_exc())
    u.unregister_slate_post_tick_callback(handle)
    u.EditorPythonScripting.set_keep_python_script_alive(False)


u.EditorPythonScripting.set_keep_python_script_alive(True)
handle = u.register_slate_post_tick_callback(tick)
