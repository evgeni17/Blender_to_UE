"""Approximate the Workbench background without transferring production lights."""
from pathlib import Path
import unreal as u

lab = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).parent
assert u.get_editor_subsystem(u.LevelEditorSubsystem).load_level("/Game/Expanded/Animatic")
world = u.get_editor_subsystem(u.UnrealEditorSubsystem).get_editor_world()
assets = u.get_editor_subsystem(u.EditorAssetSubsystem)
tools = u.AssetToolsHelpers.get_asset_tools()
folder = "/Game/Expanded/Preview"
mat = tools.create_asset("M_StudioBackground",folder,u.Material,u.MaterialFactoryNew())
mat.set_editor_property("two_sided",True)
mat.set_editor_property("shading_model",u.MaterialShadingModel.MSM_UNLIT)
edit = u.MaterialEditingLibrary
color = edit.create_material_expression(mat,u.MaterialExpressionConstant3Vector,-200,0)
color.set_editor_property("constant",u.LinearColor(.14,.37,.57,1.))
assert edit.connect_material_property(color,"",u.MaterialProperty.MP_EMISSIVE_COLOR)
edit.recompile_material(mat)
assert assets.save_loaded_asset(mat)
actor = u.get_editor_subsystem(u.EditorActorSubsystem).spawn_actor_from_class(u.StaticMeshActor,u.Vector())
actor.set_actor_label("Preview Background")
sphere = actor.static_mesh_component
sphere.set_mobility(u.ComponentMobility.MOVABLE)
sphere.set_static_mesh(u.load_asset("/Engine/BasicShapes/Sphere"))
sphere.set_material(0,mat)
sphere.set_editor_property("cast_shadow",False)
sphere.set_collision_enabled(u.CollisionEnabled.NO_COLLISION)
actor.set_actor_scale3d(u.Vector(1500,1500,1500))
for lamp in u.GameplayStatics.get_all_actors_of_class(world,u.DirectionalLight):
    sun = lamp.get_component_by_class(u.DirectionalLightComponent)
    sun.set_intensity(sun.get_editor_property("intensity")*.37)
assert u.EditorLoadingAndSavingUtils.save_map(world,"/Game/Expanded/Animatic")
(lab/"studio.json").write_text('{"background":true}')
