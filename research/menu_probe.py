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


def run(file, folder, status):
    def fill(options):
        assert options.content_folder.startswith("/Game/")
        options.publication = u.FilePath(file_path=str(file))
        options.content_folder = folder
        return True

    b2ue.choose = fill
    before = set(reports.glob("import-*.json"))
    b2ue.entry.execute(u.ToolMenuContext())
    new, = set(reports.glob("import-*.json")) - before
    report = json.loads(new.read_text())
    assert report["status"] == status and str(new) in messages[-1], report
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
(lab / "passed.txt").write_text("PASS Tools menu action and import reports")
