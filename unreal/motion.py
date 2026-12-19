"""Install baked motion on the master sequence, with opaque preview materials."""
import json
import re
import unreal as u

from .import_skin import add_clip, import_skin, load
from .import_unreal import section_for, save_sequence


def verify(directory, package, checksum):
    path = directory / "motion.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if (data["version"] != 1 or data["scene_id"] != package["scene_id"]
            or data["timeline"] != package["timeline"] or not data["files"]):
        raise ValueError("Motion and camera publications differ")
    for name, digest in data["files"].items():
        if not re.fullmatch(r"Skin_[0-9]{3,}\.fbx|Deform\.abc", name) or checksum(directory / name) != digest:
            raise ValueError("Invalid motion file or checksum")
    return data


def tint(folder, name, rgb):
    tools = u.AssetToolsHelpers.get_asset_tools()
    editing = u.MaterialEditingLibrary
    mat = tools.create_asset(name, folder, u.Material, u.MaterialFactoryNew())
    for name in ("two_sided", "used_with_skeletal_mesh", "used_with_geometry_cache"):
        mat.set_editor_property(name, True)
    node = editing.create_material_expression(mat, u.MaterialExpressionConstant3Vector, -250, 0)
    node.set_editor_property("constant", u.LinearColor(*rgb, 1))
    if not editing.connect_material_property(node, "", u.MaterialProperty.MP_BASE_COLOR):
        raise RuntimeError("Cannot connect preview color")
    editing.recompile_material(mat)
    if not u.get_editor_subsystem(u.EditorAssetSubsystem).save_loaded_asset(mat, only_if_is_dirty=False):
        raise RuntimeError("Cannot save preview color")
    return mat


def install(directory, data, folder, sequence, warn, *, studio=False):
    actors = u.get_editor_subsystem(u.EditorActorSubsystem)
    first, end = sequence.get_playback_start(), sequence.get_playback_end()
    timeline = data["timeline"]
    rate = sequence.get_display_rate()
    colors = {re.sub(r"[^\w]", "_", key): tuple(value[:3]) for key, value in data["colors"].items()}
    materials = {}
    for name in data["files"]:
        path = directory / name
        dest = folder + "/Motion/" + path.stem
        if path.suffix == ".fbx":
            mesh, clip = import_skin(path, dest)
            actor = actors.spawn_actor_from_class(u.SkeletalMeshActor, u.Vector())
            component = actor.skeletal_mesh_component
            component.set_skeletal_mesh_asset(mesh)
            add_clip(sequence, actor, clip, first, end)
            slots = [m.get_editor_property("material_slot_name") for m in mesh.get_editor_property("materials")]
        else:
            options = u.AbcImportSettings()
            options.set_editor_property("import_type", u.AlembicImportType.GEOMETRY_CACHE)
            sampling = options.get_editor_property("sampling_settings")
            sampling.set_editor_property("frame_start", timeline["start_frame"])
            sampling.set_editor_property("frame_end", timeline["end_frame_exclusive"])
            options.set_editor_property("sampling_settings", sampling)
            load(path, dest, options)
            cache = u.load_asset(dest + "/" + path.stem)
            actor = actors.spawn_actor_from_class(u.GeometryCacheActor, u.Vector())
            component = actor.get_component_by_class(u.GeometryCacheComponent)
            component.set_geometry_cache(cache)
            if abs(component.get_duration() - (end-first)*rate.denominator/rate.numerator) > .001:
                raise ValueError("Alembic duration differs from montage")
            track = sequence.add_possessable(actor).add_track(u.MovieSceneGeometryCacheTrack)
            section = section_for(track, first, end)
            params = section.get_editor_property("params")
            params.set_editor_property("geometry_cache_asset", cache)
            section.set_editor_property("params", params)
            slots = cache.get_editor_property("material_slot_names")
        actor.set_actor_label("B2UE " + path.stem)
        for i, slot in enumerate(slots):
            rgb = colors.get(re.sub(r"[^\w]", "_", str(slot)))
            if rgb is None:
                warn(f"{name}: no preview color for {slot}")
                continue
            if rgb not in materials:
                materials[rgb] = tint(folder + "/Preview", f"M_Tint{len(materials):03d}", rgb)
            component.set_material(i, materials[rgb])
    lighting(folder, studio)
    save_sequence(u.get_editor_subsystem(u.EditorAssetSubsystem), sequence)


def lighting(folder, studio):
    actors = u.get_editor_subsystem(u.EditorActorSubsystem)
    for pitch, yaw, intensity in [(-48, -35, 7.), (-25, 145, 3.5), (30, 55, 2.), (35, -125, 2.)]:
        rotation = u.Rotator(roll=0, pitch=pitch, yaw=yaw)
        lamp = actors.spawn_actor_from_class(u.DirectionalLight, u.Vector(0, 0, 500), rotation)
        lamp.set_actor_label("B2UE Preview " + str(yaw))
        sun = lamp.get_component_by_class(u.DirectionalLightComponent)
        sun.set_mobility(u.ComponentMobility.MOVABLE)
        sun.set_intensity(intensity * .37 if studio else intensity)
        sun.set_cast_shadows(False)
    if studio:
        background(folder + "/Preview")


def world_material(folder):
    tools = u.AssetToolsHelpers.get_asset_tools()
    assets = u.get_editor_subsystem(u.EditorAssetSubsystem)
    mat = tools.create_asset("M_World",folder,u.Material,u.MaterialFactoryNew())
    mat.set_editor_property("two_sided",True)
    mat.set_editor_property("used_with_nanite",True)
    edit = u.MaterialEditingLibrary
    color = edit.create_material_expression(mat,u.MaterialExpressionVertexColor,-700,0)
    decode = edit.create_material_expression(mat,u.MaterialExpressionPower,-500,0)
    decode.set_editor_property("const_exponent",2.2)
    if not edit.connect_material_expressions(color,"",decode,"Base"):
        raise RuntimeError("Cannot connect vertex color")
    if not edit.connect_material_property(decode,"",u.MaterialProperty.MP_BASE_COLOR):
        raise RuntimeError("Cannot connect base color")
    ambient = edit.create_material_expression(mat,u.MaterialExpressionMultiply,-250,150)
    ambient.set_editor_property("const_b",.3)
    if not edit.connect_material_expressions(decode,"",ambient,"A"):
        raise RuntimeError("Cannot connect ambient")
    if not edit.connect_material_property(ambient,"",u.MaterialProperty.MP_EMISSIVE_COLOR):
        raise RuntimeError("Cannot connect emissive color")
    edit.recompile_material(mat)
    if not assets.save_loaded_asset(mat,only_if_is_dirty=False):
        raise RuntimeError("Cannot save preview material")
    return mat


def preview_layer(path, folder, groups, updating):
    from pxr import Sdf, Usd, UsdGeom
    if not updating:
        world_material(folder + "/Preview")
    stage = Usd.Stage.Open(str(path)) if updating else Usd.Stage.CreateNew(str(path))
    root = stage.GetRootLayer()
    if updating:
        root.Clear()
    root.subLayerPaths = ["geometry.usdc"]
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1)
    for key in groups:
        stage.OverridePrim(key).CreateAttribute("unrealMaterial", Sdf.ValueTypeNames.String).Set(
            folder + "/Preview/M_World.M_World")
    root.Save()


def background(folder):
    assets = u.get_editor_subsystem(u.EditorAssetSubsystem)
    tools = u.AssetToolsHelpers.get_asset_tools()
    mat = tools.create_asset("M_StudioBackground",folder,u.Material,u.MaterialFactoryNew())
    mat.set_editor_property("two_sided",True)
    mat.set_editor_property("shading_model",u.MaterialShadingModel.MSM_UNLIT)
    edit = u.MaterialEditingLibrary
    color = edit.create_material_expression(mat,u.MaterialExpressionConstant3Vector,-200,0)
    color.set_editor_property("constant",u.LinearColor(.14,.37,.57,1.))
    if not edit.connect_material_property(color,"",u.MaterialProperty.MP_EMISSIVE_COLOR):
        raise RuntimeError("Cannot connect studio background")
    edit.recompile_material(mat)
    if not assets.save_loaded_asset(mat):
        raise RuntimeError("Cannot save studio background")
    actor = u.get_editor_subsystem(u.EditorActorSubsystem).spawn_actor_from_class(u.StaticMeshActor,u.Vector())
    actor.set_actor_label("Preview Background")
    sphere = actor.static_mesh_component
    sphere.set_mobility(u.ComponentMobility.MOVABLE)
    sphere.set_static_mesh(u.load_asset("/Engine/BasicShapes/Sphere"))
    sphere.set_material(0,mat)
    sphere.set_editor_property("cast_shadow",False)
    sphere.set_collision_enabled(u.CollisionEnabled.NO_COLLISION)
    actor.set_actor_scale3d(u.Vector(1500,1500,1500))
