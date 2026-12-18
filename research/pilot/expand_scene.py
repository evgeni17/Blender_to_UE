"""Create the persistent camera map, USD environment and editable skinned clip."""
import json
from pathlib import Path
import sys
import time

import unreal as u

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from camera.import_unreal import import_publication, save_sequence
from geometry.import_skin import import_skin, add_clip

lab = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).parent
folder = "/Game/Expanded"
start = time.perf_counter()
data = json.loads((lab/"cameras.json").read_text())
world, seq = import_publication(data,folder)
actors = u.get_editor_subsystem(u.EditorActorSubsystem)
assets = u.get_editor_subsystem(u.EditorAssetSubsystem)
mesh, clip = import_skin(lab/"Pilot.fbx",folder+"/Skin")
person = actors.spawn_actor_from_class(u.SkeletalMeshActor,u.Vector())
person.skeletal_mesh_component.set_skeletal_mesh_asset(mesh)
add_clip(seq,person,clip,2019,2436)
save_sequence(assets,seq)
# A preview key and fill for the default lit viewport.
for pitch,yaw,intensity in [(-48,-35,4.),(-25,145,1.5)]:
    lamp = actors.spawn_actor_from_class(u.DirectionalLight,u.Vector(0,0,500),
                                        u.Rotator(roll=0,pitch=pitch,yaw=yaw))
    sun = lamp.get_component_by_class(u.DirectionalLightComponent)
    sun.set_mobility(u.ComponentMobility.MOVABLE)
    sun.set_intensity(intensity)
    sun.set_cast_shadows(False)
stage = actors.spawn_actor_from_class(u.UsdStageActor,u.Vector(),transient=False)
stage.set_use_prim_kinds_for_collapsing(False)
begin = time.perf_counter()
stage.set_root_layer("Content/Expanded/Source/World.usda")
loaded = time.perf_counter()
components = [c for a in u.GameplayStatics.get_all_actors_of_class(world,u.Actor)
              for c in a.get_components_by_class(u.StaticMeshComponent)]
paths = [stage.get_source_prim_path(c) for c in components if c.static_mesh]
expected = sum(p["meshes"] for p in json.loads((lab/"static.json").read_text())["chunks"])
assert len(set(paths)) == len(components) == expected, (len(set(paths)),len(components),expected)
assert u.EditorLoadingAndSavingUtils.save_map(world,folder+"/Animatic")
(lab/"scene.json").write_text(json.dumps(dict(meshes=len(paths),stage_s=loaded-begin,
    seconds=time.perf_counter()-start,clip_s=clip.get_play_length(),shots=len(data["shots"]))))
