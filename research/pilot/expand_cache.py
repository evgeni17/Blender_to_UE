"""Import the deformation cache separately from the skeletal clip."""
import json
from pathlib import Path
import sys
import time

import unreal as u

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from geometry.import_skin import load
from camera.import_unreal import save_sequence, section_for

lab = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).parent
folder = "/Game/Expanded"
assets = u.get_editor_subsystem(u.EditorAssetSubsystem)
start = time.perf_counter()
path = folder + "/Cache/Complex"
if not assets.does_asset_exist(path):
    options = u.AbcImportSettings()
    options.set_editor_property("import_type", u.AlembicImportType.GEOMETRY_CACHE)
    sampling = options.get_editor_property("sampling_settings")
    sampling.set_editor_property("frame_start",2019)
    sampling.set_editor_property("frame_end",2436)
    options.set_editor_property("sampling_settings",sampling)
    load(lab / "Complex.abc", folder + "/Cache",options)
cache = assets.load_asset(path)
assert cache
elapsed = time.perf_counter()-start
slots = [str(n) for n in cache.get_editor_property("material_slot_names")]
(lab/"cache_slots.json").write_text(json.dumps(slots))
assert u.get_editor_subsystem(u.LevelEditorSubsystem).load_level(folder+"/Animatic")
world = u.get_editor_subsystem(u.UnrealEditorSubsystem).get_editor_world()
seq = assets.load_asset(folder+"/LS_Animatic")
actor = u.get_editor_subsystem(u.EditorActorSubsystem).spawn_actor_from_class(u.GeometryCacheActor,u.Vector())
component = actor.get_component_by_class(u.GeometryCacheComponent)
component.set_geometry_cache(cache)
duration = component.get_duration()
assert abs(duration-417/24)<.001,duration
binding = seq.add_possessable(actor)
track = binding.add_track(u.MovieSceneGeometryCacheTrack)
section = section_for(track,2019,2436)
params = section.get_editor_property("params")
params.set_editor_property("geometry_cache_asset",cache)
section.set_editor_property("params",params)
save_sequence(assets,seq)
assert u.EditorLoadingAndSavingUtils.save_map(world,folder+"/Animatic")
person, = u.GameplayStatics.get_all_actors_of_class(world,u.SkeletalMeshActor)
from research.pilot.expand_look import setup
setup(lab,world,seq,person.skeletal_mesh_component,component)
(lab/"cache.json").write_text(json.dumps(dict(seconds=elapsed, duration=duration,slots=len(slots))))
