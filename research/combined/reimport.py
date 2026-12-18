"""Re-edit a relocated map, then verify the same publication in a fresh UE."""
import json
import os
from pathlib import Path
import sys

import unreal as u

root = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir()))
sys.path.insert(0, str(root))
from editorial import check_editorial
from geometry.import_unreal import checksum, import_bundle

lab = root.parent
phase = os.environ["B2UE_PHASE"]
folder = "/Game/Animatics/Combined"
content = root / "Content" / folder[6:]
source = content / "Source"
changes = json.loads((lab / "changes.json").read_text())
edit = json.loads((lab / "edit/cameras.json").read_text())
assets = u.get_editor_subsystem(u.EditorAssetSubsystem)


def snapshot(files):
    return {p: (p.stat().st_mtime_ns, checksum(p)) for p in files}


def inventory():
    return snapshot(p for p in content.rglob("*") if p.is_file())


def state():
    data = json.loads((source / "publication.json").read_text())
    for name in ("cameras.json", "geometry.usdc"):
        assert checksum(source / name) == data["sha256"][name]
    return data


def verify_geometry(step):
    stage, = u.GameplayStatics.get_all_actors_of_class(world, u.UsdStageActor)
    components = {}
    for actor in u.GameplayStatics.get_all_actors_of_class(world, u.Actor):
        for ism in actor.get_components_by_class(u.InstancedStaticMeshComponent):
            path = stage.get_source_prim_path(ism.get_attach_parent())
            assert path and path not in components
            components[path] = ism
    expected = changes["locations"].copy()
    if step != "rename":
        del expected[changes["removed"]]
    records = state()["placements"]
    assert records.keys() == expected.keys()
    assert len(components) == (2 if step == "replace" else 1)
    assert sum(c.get_instance_count() for c in components.values()) == len(records)
    assert len(set(map(tuple, records.values()))) == len(records)
    lengths = {}
    for path, ism in components.items():
        mesh = u.DynamicMesh()
        result = u.GeometryScript_AssetUtils.copy_mesh_from_static_mesh(
            ism.static_mesh, mesh, u.GeometryScriptCopyMeshFromAssetOptions(),
            u.GeometryScriptMeshReadLOD(lod_type=u.GeometryScriptLODType.RENDER_DATA))
        assert result[-1] == u.GeometryScriptOutcomePins.SUCCESS and mesh.get_triangle_count() == 1
        valid, *vertices = u.GeometryScript_MeshQueries.get_triangle_positions(mesh, 0)
        assert valid
        lengths[path] = max(p.x for p in vertices) - min(p.x for p in vertices)
    for uid, (path, index) in records.items():
        ism = components[path]
        assert 0 <= index < ism.get_instance_count()
        pos = ism.get_instance_transform(index, True).translation
        assert (pos - u.Vector(*expected[uid])).length() < .01
        length = 150 if step == "replace" and uid == changes["renamed"] else 100
        assert abs(lengths[path] - length) < .01, (uid, lengths, length)
    return sorted(round(v, 2) for v in lengths.values())


def active_cameras(package):
    check_editorial(world, sequence, root, package)
    master, = sequence.find_tracks_by_type(u.MovieSceneCinematicShotTrack)
    sections = sorted(master.get_sections(), key=lambda s: s.get_start_frame())
    cameras = []
    for section, shot in zip(sections, package["shots"]):
        assert (section.get_start_frame(), section.get_end_frame()) == (
            shot["start_frame"], shot["end_frame_exclusive"])
        child = section.get_sequence()
        assert json.loads(assets.get_metadata_tag(child, "B2UE_Shot")) == shot
        binding, = child.get_spawnables()
        component, = child.get_possessables()
        record = state()["editorial"]["shots"][shot["id"]]
        assert component.get_id().export_text() == record["component"]
        assert component.get_parent().get_id().export_text() == record["binding"]
        assert binding.get_id().export_text() == record["binding"]
        tracks = [t.get_path_name() for b in child.get_bindings() for t in b.get_tracks()
                  if isinstance(t, (u.MovieScene3DTransformTrack, u.MovieSceneFloatTrack))]
        assert sorted(tracks) == sorted(record["tracks"])
        cut, = child.find_tracks_by_type(u.MovieSceneCameraCutTrack)
        assert len(cut.get_sections()) == 1
        cameras.append((child, binding))
    return cameras


def repeat():
    before = inventory()
    pair = import_bundle(source, folder)
    assert before == inventory()
    return pair


if phase == "update":
    protected = snapshot([source / "geometry.usdc", *content.glob("shots/*/sub/*.uasset"),
                          *content.glob("Skin/*.uasset")])
    original = json.loads((lab / "update/cameras.json").read_text())
    world, sequence = import_bundle(lab / "update", folder, mode="cameras")
    child, camera = active_cameras(original)[0]
    manual = camera.add_track(u.MovieSceneVisibilityTrack)
    (root / "manual.txt").write_text(manual.get_path_name())
    visibility_section = manual.add_section()
    visibility_section.set_range(0, 5)
    visibility_section.get_all_channels()[0].set_default(True)
    assert assets.save_loaded_asset(child, only_if_is_dirty=False)
    # Loading a USD stage in the editor can mark its map dirty.
    if u.EditorLoadingAndSavingUtils.get_dirty_map_packages():
        assert u.EditorLoadingAndSavingUtils.save_map(world, folder + "/Animatic")
    assert import_bundle(lab / "edit", folder, mode="cameras") == (world, sequence)
    assert snapshot(protected) == protected
    active_cameras(edit)
    untouched = snapshot([source / "cameras.json", *content.rglob("*.uasset")])
    previous = state()["placements"]
    for step in ("rename", "delete", "replace"):
        assert import_bundle(lab / step, folder, mode="geometry") == (world, sequence)
        assert snapshot(untouched) == untouched
        assert checksum(lab / step / "geometry.usdc") == state()["sha256"]["geometry.usdc"]
        verify_geometry(step)
        current = state()["placements"]
        if step == "rename":
            assert previous == current
        else:
            assert any(previous[uid] != pair for uid, pair in current.items())
        previous = current
    (root / "final_files.json").write_text(json.dumps(
        {str(p.relative_to(content)): list(value) for p, value in inventory().items()}))
else:
    assert phase == "reopen"
    assert json.loads((root / "final_files.json").read_text()) == {
        str(p.relative_to(content)): list(value) for p, value in inventory().items()}
    world, sequence = repeat()

assert repeat() == (world, sequence)
child, camera = active_cameras(edit)[0]
visibility, = [t for t in camera.get_tracks() if isinstance(t, u.MovieSceneVisibilityTrack)]
assert visibility.get_path_name() == (root / "manual.txt").read_text()
visibility_section, = visibility.get_sections()
assert visibility_section.get_start_frame() == 0 and visibility_section.get_end_frame() == 5
assert visibility_section.get_all_channels()[0].get_default()
lengths = verify_geometry("replace")
assert len(state()["editorial"]["shots"]) == 4
report = dict(instances=len(state()["placements"]), prototype_widths_cm=lengths,
              active_shots=len(edit["shots"]), stored_shots=len(state()["editorial"]["shots"]),
              manual_tracks=6, skeletal_clips=1, lights=1)
(root / (phase + ".json")).write_text(json.dumps(report, indent=2) + "\n")
