"""Publish a packed stage and an editable camera montage into a managed map."""
import hashlib
import json
from pathlib import Path
import re
import shutil
from uuid import uuid4

import unreal as u
from pxr import Sdf, Usd, UsdGeom

if __package__ == "b2ue":
    from .import_unreal import import_publication
else:
    from camera.import_unreal import import_publication

CAM = "cameras.json"
USD = "geometry.usdc"
MODES = {"full": (CAM, USD), "cameras": (CAM,), "geometry": (USD,)}


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def placements(path, scene_id, *, motion_hash=None):
    with path.open("rb") as stream:
        if stream.read(8) != b"PXR-USDC":
            raise ValueError("Expected a binary geometry.usdc")
    stage = Usd.Stage.Open(str(path))
    if stage.GetRootLayer().customLayerData.get("b2ue_scene_id", scene_id) != scene_id:
        raise ValueError("Different Blender scene in USD")
    if stage.GetRootLayer().customLayerData.get("b2ue_motion") != motion_hash:
        raise ValueError("Missing or mismatched Motion folder for this USD")
    groups = {}
    seen = set()
    direct = stage.GetRootLayer().customLayerData.get("b2ue_meshes", False)
    for prim in stage.Traverse():
        if direct and prim.IsA(UsdGeom.Mesh):
            uid = int(prim.GetName().removeprefix("Item_"))
            groups[str(prim.GetPath())] = [uid]
            seen.add(uid)
        if prim.IsA(UsdGeom.PointInstancer):
            pi = UsdGeom.PointInstancer(prim)
            ids = list(pi.GetIdsAttr().Get() or [])
            if not ids or len(ids) != len(pi.GetPositionsAttr().Get()):
                raise ValueError("Missing placement IDs")
            groups[str(prim.GetPath())] = ids
            seen.update(ids)
    if (not groups and not motion_hash and not stage.GetRootLayer().customLayerData.get("b2ue_empty")) or len(seen) != sum(map(len, groups.values())):
        raise ValueError("Missing or duplicate placement IDs")
    return groups, direct


def attach(stage, world, layer, groups, direct):
    stage.set_root_layer(layer)
    mapping = {}
    for actor in u.GameplayStatics.get_all_actors_of_class(world, u.Actor):
        cls = u.StaticMeshComponent if direct else u.InstancedStaticMeshComponent
        for component in actor.get_components_by_class(cls):
            if direct:
                path = stage.get_source_prim_path(component)
                if path and component.static_mesh:
                    uid, = groups.pop(path)
                    mapping[str(uid)] = [path, 0]
                continue
            parent = component.get_attach_parent()
            path = stage.get_source_prim_path(parent) if parent else None
            if not path:
                continue
            path = path.removesuffix("/Mesh")
            ids = groups.pop(path)
            if not component.static_mesh or component.get_instance_count() != len(ids):
                raise RuntimeError(f"Incomplete USD component at {path}")
            for index, uid in enumerate(ids):
                mapping[str(uid)] = [path, index]
    if groups:
        raise RuntimeError(f"Missing USD groups: {list(groups)}")
    return mapping


def import_bundle(source, folder, *, mode="full", start_at_zero=False, warn=u.log_warning):
    if mode not in MODES or not re.fullmatch(r"/Game(?:/[A-Za-z0-9_]+)+", folder):
        raise ValueError("Expected full, cameras or geometry and a /Game content path")
    source = Path(source)
    project = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir()))
    target = project / "Content" / folder[len("/Game/"):] / "Source"
    manifest = target / "publication.json"
    layer = (target / USD).relative_to(project).as_posix()
    assets = u.get_editor_subsystem(u.EditorAssetSubsystem)
    saving = u.EditorLoadingAndSavingUtils
    updating = manifest.is_file()
    if updating:
        state = json.loads(manifest.read_text())
        if state["folder"] != folder or state["version"] != 1:
            raise ValueError("Wrong publication target")
        for name in (CAM, USD):
            if checksum(target / name) != state["sha256"][name]:
                raise ValueError(f"Modified publication file: {name}")
    else:
        if target.exists() or mode != "full":
            raise ValueError("Start with a full publication in a new folder")
        state = dict(version=1, folder=folder, owner=str(uuid4()), sha256={}, zero=start_at_zero)
    hashes = {name: checksum(source / name) for name in MODES[mode]}
    changed = {name for name in hashes if hashes[name] != state["sha256"].get(name)}
    if CAM in changed:
        package = json.loads((source / CAM).read_text(encoding="utf-8-sig"))
        if __package__ == "b2ue":
            from .names import labels
            from .package_validation import validate_package
            validate_package(package)
            labels(package)
        if updating and package["scene_id"] != state["scene_id"]:
            raise ValueError("Different Blender scene")
        state["scene_id"] = package["scene_id"]
    motion = motion_hash = None
    if "motion" in state and CAM in changed and package["timeline"] != state["motion"]["timeline"]:
        raise ValueError("Changing the motion interval requires a new publication")
    if mode == "full" and (source / "Motion").exists():
        from . import motion as clips
        motion_hash = checksum(source / "Motion/motion.json")
        if CAM not in changed:
            package = json.loads((source / CAM).read_text(encoding="utf-8-sig"))
        motion = clips.verify(source / "Motion", package, checksum)
        if updating and motion != state.get("motion"):
            raise ValueError("Changed motion requires a new content folder")
        if not updating and any(assets.does_directory_exist(folder + "/" + name) for name in ("Motion", "Preview")):
            raise ValueError("Choose a new folder for motion and preview assets")
    elif mode == "full" and "motion" in state:
        raise ValueError("Missing Motion folder. Use Update Cameras Only")
    if USD in changed:
        groups, direct = placements(source / USD, state["scene_id"], motion_hash=motion_hash)
        if direct:
            from . import motion as clips
            if not updating and assets.does_directory_exist(folder + "/Preview"):
                raise ValueError("Choose a new folder for preview assets")
        if updating and direct != state.get("direct", False):
            raise ValueError("Changing USD layout requires a new publication")
        state["direct"] = direct
    if state.get("direct"):
        layer = (target / "Preview.usda").relative_to(project).as_posix()
        if updating and checksum(project / layer) != state["preview_hash"]:
            raise ValueError("Modified preview layer")

    tag = u.Name("B2UE_" + state["owner"])
    map_path = folder + "/Animatic"
    if updating:
        world = u.get_editor_subsystem(u.UnrealEditorSubsystem).get_editor_world()
        switching = world.get_path_name() != map_path + ".Animatic"
        if (changed or switching) and saving.get_dirty_map_packages():
            raise RuntimeError("Save the current map before updating")
        if switching:
            world = saving.load_map(map_path)
        if not world or world.get_path_name() != map_path + ".Animatic":
            raise ValueError("Missing managed map")
        sequence = assets.load_asset(folder + "/LS_Animatic")
        def owned(cls, key):
            actor, = [a for a in u.GameplayStatics.get_all_actors_of_class(world, cls)
                      if tag in a.tags and a.get_path_name() == state[key]]
            return actor
        stage = owned(u.UsdStageActor, "stage")
        owner = owned(u.LevelSequenceActor, "actor")
        if (not sequence or owner.get_sequence() != sequence
                or stage.get_editor_property("root_layer").file_path != layer
                or assets.get_metadata_tag(sequence, "B2UE_SceneId") != state["scene_id"]
                or assets.get_metadata_tag(sequence, "B2UE_Owner") != state["owner"]
                or json.loads(assets.get_metadata_tag(sequence, "B2UE_Owned")) != state["editorial"]):
            raise ValueError("Publication ownership mismatch")
        if CAM in changed:
            import_publication(package, folder, warn=warn, start_at_zero=state["zero"],
                               _bundle=(world, sequence, state["editorial"]))
    else:
        world, sequence = import_publication(package, folder, warn=warn, start_at_zero=start_at_zero)
        target.mkdir(parents=True)
        owner, = u.GameplayStatics.get_all_actors_of_class(world, u.LevelSequenceActor)
        stage = u.get_editor_subsystem(u.EditorActorSubsystem).spawn_actor_from_class(
            u.UsdStageActor, u.Vector(), transient=False)
        stage.set_actor_label("B2UE Geometry")
        stage.set_use_prim_kinds_for_collapsing(False)
        stage.tags = owner.tags = [tag]
        state.update(actor=owner.get_path_name(), stage=stage.get_path_name())
        assets.set_metadata_tag(sequence, "B2UE_Owner", state["owner"])
        if not assets.save_loaded_asset(sequence, only_if_is_dirty=False):
            raise RuntimeError("Cannot save publication owner")
    if CAM in changed:
        shutil.copyfile(source / CAM, target / CAM)
        state["editorial"] = json.loads(assets.get_metadata_tag(sequence, "B2UE_Owned"))
    if USD in changed:
        if updating:
            stage.set_root_layer("")
        # Replace the inode so existing USD memory mappings remain valid.
        temp = target / (str(uuid4()) + ".usdc")
        shutil.copyfile(source / USD, temp)
        temp.replace(target / USD)
        cached = Sdf.Layer.Find(str(target / USD))
        if cached:
            cached.Reload(True)
        if direct:
            clips.preview_layer(project / layer, folder, groups, updating)
            state["preview_hash"] = checksum(project / layer)
        state["placements"] = attach(stage, world, layer, groups, direct)
        if motion and not updating:
            clips.install(source / "Motion", motion, folder, sequence, warn, studio=direct)
            state["motion"] = motion
        elif direct and not updating:
            clips.lighting(folder, studio=True)
        if not saving.save_map(world, map_path):
            raise RuntimeError("Could not save the combined map")
    if changed:
        state["sha256"].update(hashes)
        manifest.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")
    return world, sequence
