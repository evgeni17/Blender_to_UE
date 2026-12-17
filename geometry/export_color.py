"""Export a single mesh from a saved Blender file in a background process."""
import argparse
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from pxr import Usd, UsdGeom

sys.path.insert(0, str(Path(__file__).resolve().parent))
from display_color import write_display


def export_mesh(obj, output, **options):
    if not bpy.app.background or bpy.context.mode != 'OBJECT':
        raise RuntimeError("Run in background Blender in Object Mode")
    if obj.type != 'MESH' or not obj.visible_get():
        raise ValueError("Choose a visible mesh in the active view layer")
    if output.suffix not in (".usdc", ".usda") or output.exists():
        raise ValueError("Choose a new .usdc or .usda file")
    output.parent.mkdir(exist_ok=True, parents=True)
    view = bpy.context.view_layer
    before = [o for o in view.objects if o.select_get()]
    try:
        for item in before:
            item.select_set(False)
        obj.select_set(True)
        with TemporaryDirectory(dir=output.parent) as temp:
            raw = Path(temp) / "raw.usdc"
            result = bpy.ops.wm.usd_export(filepath=str(raw), selected_objects_only=True,
                                           export_materials=False, export_normals=True,
                                           convert_world_material=False, export_lights=False,
                                           export_mesh_colors=True, evaluation_mode='VIEWPORT',
                                           use_instancing=False, export_animation=False)
            if result != {'FINISHED'}:
                raise RuntimeError("Blender USD export failed")
            stage = Usd.Stage.Open(str(raw))
            meshes = [UsdGeom.Mesh(p) for p in stage.Traverse() if p.IsA(UsdGeom.Mesh)]
            if len(meshes) != 1:
                raise ValueError(f"Expected one USD mesh, found {len(meshes)}")
            evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
            info = write_display(meshes[0], evaluated, **options)
            target = Path(temp) / ("mapped" + output.suffix)
            if not stage.GetRootLayer().Export(str(target)):
                raise RuntimeError("Could not write USD")
            target.rename(output)
            return info
    finally:
        obj.select_set(False)
        for item in before:
            item.select_set(True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("object")
    parser.add_argument("output", type=Path)
    parser.add_argument("--source", choices=["ATTRIBUTE", "OBJECT", "MATERIAL"], default="ATTRIBUTE")
    parser.add_argument("--layer")
    parser.add_argument("--fallback", choices=["OBJECT", "MATERIAL"], default="OBJECT")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    print(export_mesh(bpy.context.scene.objects[args.object], args.output.resolve(),
                      source=args.source, layer=args.layer, fallback=args.fallback))
