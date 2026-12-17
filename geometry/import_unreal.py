"""Import cameras and a self-contained packed USD into one new editor map."""
import json
from pathlib import Path
import re
import shutil

import unreal as u

from camera.import_unreal import import_publication


def import_bundle(source, folder, *, start_at_zero=False):
    """Use a new /Game folder and keep the two input files with the map."""
    if not re.fullmatch(r"/Game(?:/[A-Za-z0-9_]+)+", folder):
        raise ValueError("Expected /Game followed by a new content path")
    source = Path(source)
    package = json.loads((source / "cameras.json").read_text(encoding="utf-8"))
    usd = source / "geometry.usdc"
    with usd.open("rb") as stream:
        if stream.read(8) != b"PXR-USDC":
            raise ValueError("Expected a binary geometry.usdc")
    project = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir()))
    target = project / "Content" / folder[len("/Game/"):] / "Source"
    if target.exists():
        raise FileExistsError(target)
    world, sequence = import_publication(package, folder, start_at_zero=start_at_zero)
    target.mkdir(parents=True)
    for name in ("geometry.usdc", "cameras.json"):
        shutil.copyfile(source / name, target / name)
    actors = u.get_editor_subsystem(u.EditorActorSubsystem)
    stage = actors.spawn_actor_from_class(u.UsdStageActor, u.Vector(), transient=False)
    stage.set_actor_label("B2UE Geometry")
    stage.set_use_prim_kinds_for_collapsing(False)
    stage.set_root_layer((target / usd.name).relative_to(project).as_posix())
    components = [c for actor in u.GameplayStatics.get_all_actors_of_class(world, u.Actor)
                  for c in actor.get_components_by_class(u.InstancedStaticMeshComponent)]
    if not components or any(not c.static_mesh or not c.get_instance_count() for c in components):
        raise RuntimeError("Missing or empty packed USD component in imported map")
    if not u.EditorLoadingAndSavingUtils.save_map(world, folder + "/Animatic"):
        raise RuntimeError("Could not save the combined map")
    return world, sequence
