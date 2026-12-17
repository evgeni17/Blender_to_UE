"""One independent UE Editor process per capture."""
import json
import math
import os
from pathlib import Path
import subprocess
import time
import traceback

import unreal as u

root = Path(__file__).resolve().parent
mode, count, run = root.name.split("_")
count = int(count)
world = u.EditorLoadingAndSavingUtils.new_blank_map(False)
editor = u.get_editor_subsystem(u.UnrealEditorSubsystem)
level = u.get_editor_subsystem(u.LevelEditorSubsystem)
actors = u.get_editor_subsystem(u.EditorActorSubsystem)
stage = actors.spawn_actor_from_class(u.UsdStageActor, u.Vector(), transient=True)
stage.set_use_prim_kinds_for_collapsing(False)
lamp = actors.spawn_actor_from_class(u.DirectionalLight, u.Vector(0,0,500),
                                     u.Rotator(roll=0,pitch=-65,yaw=40))
sun = lamp.get_component_by_class(u.DirectionalLightComponent)
sun.set_mobility(u.ComponentMobility.MOVABLE)
sun.set_intensity(4.)
sun.set_cast_shadows(False)
report = dict(mode=mode, count=count, run=run)


def command(value):
    u.SystemLibrary.execute_console_command(world, value)


def rss():
    return int(subprocess.check_output(["/bin/ps","-o","rss=","-p",str(os.getpid())])) / 1024


def move(i):
    x = 1200*math.sin(2*math.pi*i/180)
    editor.set_level_viewport_camera_info(u.Vector(x,0,12000),u.Rotator(roll=0,pitch=-90,yaw=0))
    level.editor_invalidate_viewports()


def frames():
    for _ in range(25):
        yield
    level.editor_set_game_view(True)
    for value in ("r.VSyncEditor 0", "t.MaxFPS 0", "r.ScreenPercentage 100", "r.GPUCsvStatsEnabled 1",
                  "r.DynamicRes.OperationMode 0", "r.MotionBlurQuality 0"):
        command(value)
    move(0)
    for _ in range(40):
        yield
    size = editor.get_level_viewport_size()
    u.log_warning(str((size,editor.get_level_viewport_camera_info())))
    assert size.x > 0 and size.y > 0
    report["size"] = [size.x,size.y]
    report["baseline_mib"] = rss()
    for rev, label in enumerate(("open","update")):
        path = root.parent / f"{mode}_{count}_{rev}.usdc"
        assert path.is_file()
        start = time.perf_counter()
        stage.set_root_layer(str(path))
        report[label+"_ms"] = (time.perf_counter()-start)*1000
        yield
        report[label+"_tick_ms"] = (time.perf_counter()-start)*1000
        components = [c for a in u.GameplayStatics.get_all_actors_of_class(world,u.Actor)
                      for c in a.get_components_by_class(u.StaticMeshComponent)]
        assert all(c.static_mesh for c in components)
        positions = []
        for c in components:
            if isinstance(c,u.InstancedStaticMeshComponent):
                positions.extend(c.get_instance_transform(i, True).translation.z for i in range(c.get_instance_count()))
            else:
                positions.append(c.get_world_location().z)
        assert len(positions) == count and abs(sum(positions)-100*rev) < .1, (len(positions),sum(positions))
        report["components"] = len(components)
        for i in range(90):
            move(i)
            yield
        report[label+"_mib"] = rss()
        del components, positions
    for i in range(180):
        move(i)
        yield
    command("csvprofile frames=200")
    timings = []
    for i in range(240):
        move(i)
        start = time.perf_counter()
        yield
        timings.append((time.perf_counter()-start)*1000)
    report["tick_ms"] = timings[10:190]
    report["final_mib"] = rss()
    for i in (0,45,135):
        move(i)
        for _ in range(10):
            yield
        location, rotation = editor.get_level_viewport_camera_info()
        assert abs(location.x - 1200*math.sin(2*math.pi*i/180)) < .1
        command(f"r.MeshDrawCommands.DumpStats View{i}")
        if i == 0:
            command("DumpPrimitiveDrawCalls")
            command("r.MeshDrawCommands.LogDynamicInstancingStats 1")
        for _ in range(18):
            level.editor_invalidate_viewports()
            yield
    (root / "probe.json").write_text(json.dumps(report))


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
        (root / "error.txt").write_text(traceback.format_exc())
    u.unregister_slate_post_tick_callback(handle)
    u.EditorPythonScripting.set_keep_python_script_alive(False)


u.EditorPythonScripting.set_keep_python_script_alive(True)
handle = u.register_slate_post_tick_callback(tick)
