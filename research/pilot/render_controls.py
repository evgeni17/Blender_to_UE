"""Make the control spheres visible without adding lighting to the pilot map."""
import json
from pathlib import Path
from statistics import median
import sys

import unreal as u

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from research.camera_render_setup import make_material

root = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir()))
ref = json.loads((root.parent / "projection.json").read_text())
package = json.loads((root.parent / "cameras.json").read_text())
map_path = "/Game/Pilot/Animatic"
assert u.get_editor_subsystem(u.LevelEditorSubsystem).load_level(map_path)
world = u.get_editor_subsystem(u.UnrealEditorSubsystem).get_editor_world()
sequence = u.load_asset("/Game/Pilot/LS_Animatic")
assets = u.get_editor_subsystem(u.EditorAssetSubsystem)
material = make_material(assets)
samples = [s for c in package["cameras"] for s in c["samples"]]
for actor in u.GameplayStatics.get_all_actors_of_class(world, u.StaticMeshActor):
    i = str(int(actor.get_actor_label().split("_")[-1]))
    sizes = []
    for sample in samples:
        if i not in ref[str(sample["frame"])]["coords"]:
            continue
        delta = actor.get_actor_location() - u.Vector(*sample["position_cm"])
        z = delta.dot(u.Vector(*sample["forward"]))
        fx = 2560 * sample["focal_length_mm"] / sample["filmback"]["width_mm"]
        sizes.append(12 * z / fx / 100)
    scale = median(sizes)
    actor.set_actor_scale3d(u.Vector(scale, scale, scale))
    actor.static_mesh_component.set_material(0, material)
assert u.EditorLoadingAndSavingUtils.save_map(world, map_path)
queue = u.MoviePipelineQueue()
job = queue.allocate_new_job(u.MoviePipelineExecutorJob)
job.job_name = "Pilot"
job.map = u.SoftObjectPath(map_path + ".Animatic")
job.sequence = u.SoftObjectPath(sequence.get_path_name())
config = job.get_configuration()
output = config.find_or_add_setting_by_class(u.MoviePipelineOutputSetting)
output.output_resolution = u.IntPoint(2560, 1080)
output.output_directory = u.DirectoryPath(str(root.parent / "renders"))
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
