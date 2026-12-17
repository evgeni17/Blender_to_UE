import json
from pathlib import Path
import sys
import os
import traceback
import unreal as u
lab = Path(__file__).resolve().parent
sys.path.insert(0, str(lab))
from geometry.import_skin import import_skin, load, add_clip

folder = "/Game/TestSkin"
reopen = os.getenv("REOPEN") == "1"
if reopen:
    assert u.get_editor_subsystem(u.LevelEditorSubsystem).load_level(folder + "/BendMap")
    world = u.get_editor_subsystem(u.UnrealEditorSubsystem).get_editor_world()
else:
    world = u.EditorLoadingAndSavingUtils.new_blank_map(False)
    mesh_asset, clip = import_skin(lab / "Strip.fbx", folder)
actors = u.get_editor_subsystem(u.EditorActorSubsystem)
tools = u.AssetToolsHelpers.get_asset_tools()
library = u.get_editor_subsystem(u.EditorAssetSubsystem)


def points(comp):
    m = u.DynamicMesh()
    ret = u.GeometryScript_SceneUtils.copy_mesh_from_component(
        comp, m, u.GeometryScriptCopyMeshFromComponentOptions(), True)
    assert ret[-1] == u.GeometryScriptOutcomePins.SUCCESS, ret
    result = set()
    for i in range(m.get_triangle_count()):
        ok, *verts = u.GeometryScript_MeshQueries.get_triangle_positions(m, i)
        for v in verts:
            result.add((v.x, v.y, v.z))
    return sorted(result)


def cache(name):
    opt = u.AbcImportSettings()
    opt.set_editor_property("import_type", u.AlembicImportType.GEOMETRY_CACHE)
    sampling = opt.get_editor_property("sampling_settings")
    sampling.set_editor_property("frame_start",1)
    sampling.set_editor_property("frame_end",9)
    opt.set_editor_property("sampling_settings", sampling)
    if not reopen:
        load(lab / (name+".abc"), "/Game/Cache", opt)
    asset = u.load_asset("/Game/Cache/" + name)

    actor = actors.spawn_actor_from_class(u.GeometryCacheActor, u.Vector())
    c = actor.get_component_by_class(u.GeometryCacheComponent)
    c.set_geometry_cache(asset)
    c.set_editor_property("manual_tick", True)
    c.set_looping(False)
    c.play()
    assert abs(c.get_duration() - 8/24) < 1e-5
    result = []
    for i in range(9):
        c.tick_at_this_time(i/24, True, False, False)
        result.append(points(c))
    actors.destroy_actor(actor)
    return result


for name in ("Bend", "Copies"):
    (lab / (name+".json")).write_text(json.dumps(cache(name)))

if reopen:
    actor, = u.GameplayStatics.get_all_actors_of_class(world, u.SkeletalMeshActor)
    seq = u.load_asset(folder + "/LS_Bend")
else:
    # Bind only after the level has a persistent package path.
    lamp = actors.spawn_actor_from_class(u.DirectionalLight, u.Vector(0, 0, 300),
                                         u.Rotator(roll=0, pitch=-30, yaw=-90))
    sun = lamp.get_component_by_class(u.DirectionalLightComponent)
    sun.set_mobility(u.ComponentMobility.MOVABLE)
    sun.set_intensity(4.)
    sun.set_cast_shadows(False)
    assert u.EditorLoadingAndSavingUtils.save_map(world, folder + "/BendMap")
    actor = actors.spawn_actor_from_class(u.SkeletalMeshActor, u.Vector())
    actor.skeletal_mesh_component.set_skeletal_mesh_asset(mesh_asset)
    seq = tools.create_asset("LS_Bend", folder, u.LevelSequence, u.LevelSequenceFactoryNew())
    seq.set_display_rate(u.FrameRate(24, 1))
    seq.set_playback_start(0)
    seq.set_playback_end(9)
    add_clip(seq, actor, clip, 0, 9)
    assert library.save_loaded_asset(seq, only_if_is_dirty=False)
    assert u.EditorLoadingAndSavingUtils.save_map(world, folder + "/BendMap")

comp = actor.skeletal_mesh_component
assert [str(comp.get_bone_name(i)) for i in range(comp.get_num_bones())] == ["Rig", "Root", "Tip"]
comp.set_update_animation_in_editor(False)
comp.set_editor_property("visibility_based_anim_tick_option",
                         u.VisibilityBasedAnimTickOption.ALWAYS_TICK_POSE_AND_REFRESH_BONES)
assert u.LevelSequenceEditorBlueprintLibrary.open_level_sequence(seq)


def poses(comp):
    m = u.DynamicMesh()
    ret = u.GeometryScript_AssetUtils.copy_mesh_from_skeletal_mesh(
        comp.get_skeletal_mesh_asset(),m,u.GeometryScriptCopyMeshFromAssetOptions(),
        u.GeometryScriptMeshReadLOD(lod_type=u.GeometryScriptLODType.SOURCE_MODEL))
    assert ret[-1] == u.GeometryScriptOutcomePins.SUCCESS, ret
    anim = u.load_asset(folder + "/Strip_Anim")
    ext = u.AnimPoseExtensions
    result = []
    for i in range(9):
        pose = ext.get_anim_pose_at_time(anim, i/24, u.AnimPoseEvaluationOptions())
        def bone(name):
            return ext.get_bone_pose(pose,name,u.AnimPoseSpaces.WORLD)
        bones = [bone(name).translation for name in ("Root","Tip")]
        points = []
        weights = []
        for j in range(m.get_vertex_count()):
            pos, ok = u.GeometryScript_MeshQueries.get_vertex_position(m,j)
            _, values, valid = u.GeometryScript_BoneWeights.get_vertex_bone_weights(m,j)
            assert ok and valid
            v = u.Vector()
            for item in values:
                name = comp.get_bone_name(item.bone_index)
                bind = ext.get_ref_bone_pose(pose,name,u.AnimPoseSpaces.WORLD)
                local = u.MathLibrary.inverse_transform_location(bind,pos)
                v += u.MathLibrary.transform_location(bone(name),local)*item.weight
            weights.append([[item.bone_index,item.weight] for item in values])
            points.append([v.x,v.y,v.z])
        result.append(dict(bones=[[v.x,v.y,v.z] for v in bones], points=points, weights=weights))
    (lab / "poses.json").write_text(json.dumps(result))


poses(comp)
values = []


def frames():
    for i in range(9):
        p = u.MovieSceneSequencePlaybackParams()
        p.frame = u.FrameTime(frame_number=u.FrameNumber(i))
        p.position_type = u.MovieScenePositionType.FRAME
        p.update_method = u.UpdatePositionMethod.JUMP
        u.LevelSequenceEditorBlueprintLibrary.set_global_position(p)
        u.LevelSequenceEditorBlueprintLibrary.force_update()
        u.LevelSequenceEditorBlueprintLibrary.set_global_position(p)
        for _ in range(4):
            yield
        bones = [comp.get_socket_location(k) for k in ("Root","Tip")]
        values.append(dict(bones=[[v.x,v.y,v.z] for v in bones], points=points(comp)))
    (lab / "skin.json").write_text(json.dumps(values))


steps = frames()
def tick(delta):
    try:
        next(steps)
        return
    except StopIteration:
        pass
    except Exception:
        (lab / "skin.err").write_text(traceback.format_exc())
    u.unregister_slate_post_tick_callback(handle)
    u.EditorPythonScripting.set_keep_python_script_alive(False)


u.EditorPythonScripting.set_keep_python_script_alive(True)
handle = u.register_slate_post_tick_callback(tick)
