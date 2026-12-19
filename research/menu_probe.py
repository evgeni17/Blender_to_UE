"""Run inside an isolated full Unreal Editor after plugin startup."""
import json
from pathlib import Path
import sys
import unreal as u

lab = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir()))
assert "b2ue" in sys.modules, "Plugin startup did not load b2ue"
import b2ue

assert u.ToolMenus.get().is_menu_registered(b2ue.MENU)
assert b2ue.entry
source = lab / "out/cameras.json"
data = json.loads(source.read_text())
reports = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_saved_dir())) / "B2UE"
editor = u.get_editor_subsystem(u.UnrealEditorSubsystem)
messages = []
b2ue.notify = messages.append


def run(file, folder, status, *, geometry=False, update=False):
    def fill(options):
        assert options.content_folder.startswith("/Game/") and options.include_geometry
        options.publication = u.FilePath(file_path=str(file))
        options.content_folder = folder
        options.include_geometry = geometry
        options.update_cameras_only = update
        return True

    b2ue.choose = fill
    before = set(reports.glob("import-*.json"))
    b2ue.entry.execute(u.ToolMenuContext())
    new, = set(reports.glob("import-*.json")) - before
    report = json.loads(new.read_text())
    assert report["status"] == status and str(new) in messages[-1], report
    if status == "success":
        assert all(item["sequence"] in messages[-1] for item in report["scenes"])
    return report


world = editor.get_editor_world()
b2ue.choose = lambda options: False
b2ue.entry.execute(u.ToolMenuContext())
assert not messages and not reports.exists()
broken = lab / "bad.json"
for payload, reason in [
    (None, "existing"),
    ("{", "Expecting"),
    ('{"version":1,"version":2}', "Duplicate JSON"),
    (json.dumps(dict(data, version=2)), "version 1"),
    (json.dumps(dict(data, scene_id="broken")), "UUID"),
    (json.dumps(dict(data, shots=data["shots"][1:])), "range"),
    (json.dumps(dict(data, cameras=data["cameras"][:1])), "unknown camera"),
]:
    if payload is not None:
        broken.write_text(payload)
    report = run(broken, "/Game/Invalid", "failed")
    assert reason in report["error"], report
    assert editor.get_editor_world() == world and not (lab / "Content/Invalid").exists()
report = run(source, "/Game/AddonTest", "success")
assert (report["cameras"], report["shots"], report["warning_count"]) == (2, 2, 0)
master = u.load_asset(report["sequence"])
assert (master.get_playback_start(), master.get_playback_end()) == (0, 7)
shots, = master.find_tracks_by_type(u.MovieSceneCinematicShotTrack)
assert [(s.get_start_frame(), s.get_end_frame()) for s in shots.get_sections()] == [(0, 4), (4, 7)]
assert len(master.find_tracks_by_type(u.MovieSceneAudioTrack)) == 1
assert len(master.find_tracks_by_type(u.MovieSceneMediaTrack)) == 1
assert len(master.find_tracks_by_type(u.MovieSceneLevelVisibilityTrack)) == 2
world = editor.get_editor_world()
assert "already contains" in run(source, "/Game/AddonTest", "failed")["error"]
assert editor.get_editor_world() == world
data["image"]["pixel_aspect"] = dict(numerator=2, denominator=1)
broken.write_text(json.dumps(data))
report = run(broken, "/Game/Wide", "success")
assert report["warning_count"] == 1 and "Non-square" in report["warnings"][0]
folder = "/Game/SceneTest"
bundle = lab / "bundle/cameras.json"
target = lab / "Content/SceneTest"
run(source, folder, "failed", geometry=True)
assert not target.exists()
run(bundle, folder, "success", geometry=True)
world = editor.get_editor_world()
stage, = u.GameplayStatics.get_all_actors_of_class(world, u.UsdStageActor)
mesh, = [c for actor in u.GameplayStatics.get_all_actors_of_class(world, u.Actor)
         for c in actor.get_components_by_class(u.InstancedStaticMeshComponent)]
assert mesh.get_instance_count() == 1
assert abs(mesh.get_instance_transform(0, True).translation.x - 200) < 0.001
master = u.load_asset(folder + "/LS_Animatic")
shots, = master.find_tracks_by_type(u.MovieSceneCinematicShotTrack)
assert sorted(s.get_start_frame() for s in shots.get_sections()) == [0, 4]
paths = [target / "Animatic.umap", target / "Source/geometry.usdc"]
snapshot = [(p.stat().st_mtime_ns, p.read_bytes()) for p in paths]
run(lab / "edit/cameras.json", folder, "success", update=True)
assert sorted(s.get_start_frame() for s in shots.get_sections()) == [0, 5]
assert snapshot == [(p.stat().st_mtime_ns, p.read_bytes()) for p in paths]
assert list(u.GameplayStatics.get_all_actors_of_class(world, u.UsdStageActor)) == [stage]
(lab / "passed.txt").write_text("PASS Tools menu, reports, USD placement and camera-only update")

folder = "/Game/Animated"
source = lab / "animated/cameras.json"
motion = source.parent / "Motion"
motion.rename(lab / "offline")
assert "Motion" in run(source, folder, "failed", geometry=True)["error"]
assert not (lab / "Content/Animated").exists()
(lab / "offline").rename(motion)
run(source, folder, "success", geometry=True)
seq = u.load_asset(folder + "/LS_Animatic")
manual = seq.add_track(u.MovieSceneAudioTrack)
manual.set_display_name("Manual")
assert u.get_editor_subsystem(u.EditorAssetSubsystem).save_loaded_asset(seq, only_if_is_dirty=False)
run(source, folder, "success", geometry=True)
run(lab / "animated_edit/cameras.json", folder, "success", update=True)
(lab / "animated.txt").write_text("PASS motion import and update")

folder = "/Game/World"
source = lab / "world/cameras.json"
run(source, folder, "success", geometry=True)
world = editor.get_editor_world()
stage, = u.GameplayStatics.get_all_actors_of_class(world, u.UsdStageActor)
static, = [c for a in u.GameplayStatics.get_all_actors_of_class(world, u.Actor)
           for c in a.get_components_by_class(u.StaticMeshComponent) if c.static_mesh and stage.get_source_prim_path(c)]
assert static.get_material(0).get_name() == "M_World", static.get_material(0)
assert len(u.GameplayStatics.get_all_actors_of_class(world, u.SkeletalMeshActor)) == 1
assert len(u.GameplayStatics.get_all_actors_of_class(world, u.GeometryCacheActor)) == 1
run(source, folder, "success", geometry=True)
(lab / "world.txt").write_text("PASS baked skeleton and static preview")

folder = "/Game/Multi"
report = run(lab / "multi/scenes.json", folder, "success", geometry=True)
assert len(report["scenes"]) == report["shots"] == 3
assert len(set(s["sequence"] for s in report["scenes"])) == 3
assert sorted(u.load_asset(s["sequence"]).get_playback_end() for s in report["scenes"]) == [1, 2, 7]
updated = run(lab / "multi_edit/scenes.json", folder, "success", geometry=True, update=True)
assert report["scenes"] == updated["scenes"]
(lab / "multi.txt").write_text("PASS three independent maps and masters, update")
