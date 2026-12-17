"""Measure components by owner and source position in a disposable UE project."""
from collections import Counter
import json
from pathlib import Path

import unreal as u

lab = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir()))
prototypes = json.loads((lab / "prototypes.json").read_text())
groups = json.loads((lab / "groups.json").read_text())
expected = {tuple(pos): name for name, points in groups.items() for pos in points}
assert len(expected) == 272
actors = u.get_editor_subsystem(u.EditorActorSubsystem)
world = u.get_editor_subsystem(u.UnrealEditorSubsystem).get_editor_world()


def all_actors():
    return set(u.GameplayStatics.get_all_actors_of_class(world, u.Actor))


def inspect(name):
    before = all_actors()
    stage = actors.spawn_actor_from_class(u.UsdStageActor, u.Vector(), transient=True)
    stage.set_use_prim_kinds_for_collapsing(False)
    stage.set_root_layer(str(lab / (name + ".usdc")))
    created = all_actors() - before
    matched = Counter()
    empty = []
    owners = {key: set() for key in groups}
    assets = {key: set() for key in groups}
    counts = {key: Counter() for key in groups}
    for actor in created:
        for component in actor.get_components_by_class(u.StaticMeshComponent):
            ism = isinstance(component, u.InstancedStaticMeshComponent)
            if not component.static_mesh:
                v = component.get_world_location()
                empty.append(dict(kind=component.get_class().get_name(), path=stage.get_source_prim_path(component), owner=actor.get_actor_label(), position=[v.x, v.y, v.z]))
                continue
            positions = ([component.get_instance_transform(i, True).translation
                          for i in range(component.get_instance_count())] if ism
                         else [component.get_world_location()])
            keys = [(round(v.x, 3), round(v.y, 3), round(v.z, 3)) for v in positions]
            matched.update(keys)
            group, = {expected[key] for key in keys}
            owners[group].add(actor)
            assets[group].add(component.static_mesh.get_path_name())
            counts[group]["ism" if ism else "ordinary"] += 1
            if ism:
                counts[group]["instances"] += len(keys)
    assert matched == Counter(expected.keys()), (name, matched - Counter(expected.keys()),
                                                 Counter(expected.keys()) - matched)
    return dict(total_actors=len(created), empty=empty, groups={
        key: dict(prototypes=prototypes[key], source=len(groups[key]), owners=len(owners[key]), meshes=len(assets[key]),
                  ordinary=c["ordinary"], ism=c["ism"], instances=c["instances"])
        for key, c in counts.items()})


report = {key: inspect(key) for key in ("mapped", "flat", "control")}
(lab / "results.json").write_text(json.dumps(report, indent=2) + "\n")
assert not report["mapped"]["empty"] and not report["control"]["empty"]
assert len(report["flat"]["empty"]) == 1 and report["flat"]["empty"][0]["position"] == [0, 0, 0]
assert report["flat"]["groups"] == report["control"]["groups"]
assert report["mapped"]["groups"]["nodes"]["instances"] == 256
assert report["flat"]["empty"][0]["path"] == "/root/Scatter/Grid"
assert report["mapped"]["groups"]["nodes"]["ism"] == 1
