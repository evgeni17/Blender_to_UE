"""Make the USD displayColor material available to the game renderer."""
from pathlib import Path
import unreal as u

lab = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).parent
folder = "/Game/Expanded/Preview"
tools = u.AssetToolsHelpers.get_asset_tools()
assets = u.get_editor_subsystem(u.EditorAssetSubsystem)
mat = tools.create_asset("M_World",folder,u.Material,u.MaterialFactoryNew())
mat.set_editor_property("two_sided",True)
mat.set_editor_property("used_with_nanite",True)
edit = u.MaterialEditingLibrary
color = edit.create_material_expression(mat,u.MaterialExpressionVertexColor,-700,0)
decode = edit.create_material_expression(mat,u.MaterialExpressionPower,-500,0)
decode.set_editor_property("const_exponent",2.2)
assert edit.connect_material_expressions(color,"",decode,"Base")
assert edit.connect_material_property(decode,"",u.MaterialProperty.MP_BASE_COLOR)
ambient = edit.create_material_expression(mat,u.MaterialExpressionMultiply,-250,150)
ambient.set_editor_property("const_b",.3)
assert edit.connect_material_expressions(decode,"",ambient,"A")
assert edit.connect_material_property(ambient,"",u.MaterialProperty.MP_EMISSIVE_COLOR)
edit.recompile_material(mat)
assert assets.save_loaded_asset(mat,only_if_is_dirty=False)
(lab/"environment.json").write_text('{"world":true}')
