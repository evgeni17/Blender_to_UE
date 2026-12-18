"""Call the installed Tools action in a disposable pilot project."""
import json
from pathlib import Path
import time
import unreal as u
import b2ue

lab = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).parent
folder = "/Game/Expanded"


def choose(options):
    options.content_folder = folder
    options.publication = u.FilePath(file_path=str(lab / "publication/cameras.json"))
    options.include_geometry = True
    return True


b2ue.choose = choose
b2ue.notify = u.log
start = time.perf_counter()
b2ue.entry.execute(u.ToolMenuContext())
elapsed = time.perf_counter() - start
reports = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_saved_dir())) / "B2UE"
report = json.loads(max(reports.glob("import-*.json"), key=lambda p:p.stat().st_mtime_ns).read_text())
assert report["status"] == "success", report
world = u.get_editor_subsystem(u.UnrealEditorSubsystem).get_editor_world()
actors = lambda cls: u.GameplayStatics.get_all_actors_of_class(world, cls)
owner, = actors(u.LevelSequenceActor)
person, = actors(u.SkeletalMeshActor)
cache, = actors(u.GeometryCacheActor)
stage, = actors(u.UsdStageActor)
assert len(actors(u.DirectionalLight)) == 4
seq = owner.get_sequence()
assert (seq.get_playback_start(), seq.get_playback_end()) == (0, 417)
tracks, = seq.find_tracks_by_type(u.MovieSceneCinematicShotTrack)
assert sorted(s.get_start_frame() for s in tracks.get_sections()) == [0, 69, 213, 309, 351, 357]
# Enable autoplay only in this test map for the standalone timing run.
settings = owner.get_editor_property("playback_settings")
settings.set_editor_property("auto_play", True)
owner.set_editor_property("playback_settings", settings)
assert u.EditorLoadingAndSavingUtils.save_map(world, folder + "/Animatic")
(lab / "import.json").write_text(json.dumps(dict(seconds=elapsed, warnings=report["warning_count"])))
queue = u.MoviePipelineQueue()
job = queue.allocate_new_job(u.MoviePipelineExecutorJob)
job.job_name = "Expanded"
job.map = u.SoftObjectPath("/Game/Expanded/Animatic.Animatic")
job.sequence = u.SoftObjectPath(seq.get_path_name())
config = job.get_configuration()
output = config.find_or_add_setting_by_class(u.MoviePipelineOutputSetting)
output.output_resolution = u.IntPoint(1280,540)
output.output_directory = u.DirectoryPath(str(lab/"renders"))
output.file_name_format = "{frame_number}"
output.zero_pad_frame_numbers = 4
config.find_or_add_setting_by_class(u.MoviePipelineDeferredPassBase)
config.find_or_add_setting_by_class(u.MoviePipelineImageSequenceOutput_PNG)
aa = config.find_or_add_setting_by_class(u.MoviePipelineAntiAliasingSetting)
aa.override_anti_aliasing = True
aa.anti_aliasing_method = u.AntiAliasingMethod.AAM_NONE
aa.spatial_sample_count = aa.temporal_sample_count = 1
aa.render_warm_up_count = 0
saved, manifest = u.MoviePipelineEditorLibrary.save_queue_to_manifest_file(queue)
assert saved and manifest
