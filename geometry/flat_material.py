"""Generate reusable Unlit materials for the Flat pipeline in UE 5.8."""
import unreal as u


def make_material(folder, *, vertex, translucent, rgba=(.2, .5, .8, .4)):
    name = "M_Flat_" + ("Vertex" if vertex else "Constant") + ("_Alpha" if translucent else "")
    tools = u.AssetToolsHelpers.get_asset_tools()
    assets = u.get_editor_subsystem(u.EditorAssetSubsystem)
    if assets.does_asset_exist(folder + "/" + name):
        raise ValueError(f"{name} already exists in {folder}")
    mat = tools.create_asset(name, folder, u.Material, u.MaterialFactoryNew())
    if not mat:
        raise RuntimeError(f"Could not create {name}")
    mat.set_editor_property("shading_model", u.MaterialShadingModel.MSM_UNLIT)
    mat.set_editor_property("blend_mode", u.BlendMode.BLEND_TRANSLUCENT if translucent else u.BlendMode.BLEND_OPAQUE)
    editing = u.MaterialEditingLibrary
    cls = u.MaterialExpressionVertexColor if vertex else u.MaterialExpressionVectorParameter
    color = editing.create_material_expression(mat, cls, -900 if vertex else -350, 0)
    if not vertex:
        color.set_editor_property("parameter_name", "FlatColor")
        color.set_editor_property("default_value", u.LinearColor(*rgba))
    rgb = color
    if vertex:
        # The USD importer stores sRGB-encoded bytes. Decode before rasterization
        # so a black-to-white vertex gradient interpolates in linear light.
        decode = editing.create_material_expression(mat, u.MaterialExpressionCustom, -630, 0)
        pin = u.CustomInput()
        pin.set_editor_property("input_name", "InRGB")
        decode.set_editor_property("inputs", [pin])
        decode.set_editor_property("description", "USD vertex sRGB to linear")
        decode.set_editor_property("code", (
            "return lerp(InRGB / 12.92, pow((InRGB + 0.055) / 1.055, 2.4), step(0.04045, InRGB));"))
        rgb = editing.create_material_expression(mat, u.MaterialExpressionVertexInterpolator, -300, 0)
        if not (editing.connect_material_expressions(color, "", decode, "InRGB")
                and editing.connect_material_expressions(decode, "", rgb, "")):
            raise RuntimeError("Cannot connect vertex color decoder")
    if not editing.connect_material_property(rgb, "", u.MaterialProperty.MP_EMISSIVE_COLOR):
        raise RuntimeError(f"Cannot connect RGB on {name}")
    if translucent and not editing.connect_material_property(color, "A", u.MaterialProperty.MP_OPACITY):
        raise RuntimeError(f"Cannot connect alpha on {name}")
    editing.recompile_material(mat)
    if not assets.save_loaded_asset(mat, only_if_is_dirty=False):
        raise RuntimeError(f"Could not save {name}")
    return mat
