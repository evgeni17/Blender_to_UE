"""Static viewport scene with Blender's native USD instances and named RGBA primvars."""
import argparse
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from pxr import Sdf, Usd, UsdGeom


def publish(output, layer="Paint", *, materials=False):
    if not bpy.app.background or bpy.context.mode != "OBJECT":
        raise RuntimeError("Run in background Blender in Object Mode")
    if output.suffix != ".usdc" or output.exists():
        raise ValueError("Choose a new .usdc file")
    output.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        raw = Path(tmp) / "raw.usdc"
        result = bpy.ops.wm.usd_export(filepath=str(raw), evaluation_mode="VIEWPORT",
            use_instancing=True, export_materials=materials, export_mesh_colors=True,
            export_uvmaps=True, export_textures_mode="KEEP",
            export_normals=True, export_animation=False, export_cameras=False,
            export_lights=False, convert_world_material=False)
        if result != {"FINISHED"}:
            raise RuntimeError("USD export failed")
        stage = Usd.Stage.Open(str(raw))
        # Blender may mark a visible source object and the prototype scope as "over".
        visible = {obj.name for obj in bpy.context.view_layer.objects
                   if obj.type == "MESH" and obj.visible_get()}
        targets = {path for prim in stage.TraverseAll() if prim.IsA(UsdGeom.PointInstancer)
                   for path in UsdGeom.PointInstancer(prim).GetPrototypesRel().GetTargets()}
        refs = {ref.primPath for path in targets
                for ref in (stage.GetPrimAtPath(path).GetMetadata("references") or Sdf.ReferenceListOp()).GetAppliedItems()
                if not ref.assetPath}
        scopes = {path.GetParentPath() for path in targets}
        for p in list(stage.TraverseAll()):
            if p.GetSpecifier() == Sdf.SpecifierOver:
                name = p.GetAttribute("userProperties:blender:object_name").Get()
                if ((p.GetPath() in refs and p.IsA(UsdGeom.Xform) and name in visible)
                        or (p.GetPath() in scopes and p.GetParent().IsA(UsdGeom.PointInstancer))):
                    p.SetSpecifier(Sdf.SpecifierDef)
            if (p.IsA(UsdGeom.Mesh) and not p.GetAttribute("points").Get() and not p.GetAllChildren()
                    and p.GetPath() not in targets | refs and p.GetName().endswith("_base")
                    and any(c.IsA(UsdGeom.PointInstancer) for c in p.GetParent().GetChildren())):
                stage.RemovePrim(p.GetPath())
        mapped = []
        for prim in stage.TraverseAll():
            if not prim.IsA(UsdGeom.Mesh) or prim.IsInstanceProxy():
                continue
            geom = UsdGeom.Mesh(prim)
            if not geom.GetFaceVertexCountsAttr().Get():
                continue
            color = UsdGeom.PrimvarsAPI(prim).GetPrimvar(layer)
            if not color or not color.HasValue():
                raise ValueError(f"{prim.GetPath()}: missing RGBA layer {layer}")
            values = color.ComputeFlattened()
            if not values or len(values[0]) != 4 or color.GetInterpolation() not in ("vertex", "faceVarying"):
                raise ValueError(f"{prim.GetPath()}: expected vertex or faceVarying RGBA")
            for target, data in ((geom.GetDisplayColorPrimvar(), [tuple(c)[:3] for c in values]),
                                 (geom.GetDisplayOpacityPrimvar(), [c[3] for c in values])):
                if target.IsIndexed():
                    target.BlockIndices()
                if not target.SetInterpolation(color.GetInterpolation()) or not target.Set(data):
                    raise RuntimeError(f"Failed mapping {prim.GetPath()}")
            mapped.append(str(prim.GetPath()))
        if not mapped:
            raise ValueError("No polygon meshes")
        target = Path(tmp) / "mapped.usdc"
        if not stage.GetRootLayer().Export(str(target)):
            raise RuntimeError("Could not save mapped USD")
        target.rename(output)
        return mapped


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--layer", default="Paint")
    parser.add_argument("--materials", action="store_true")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    print(publish(args.output.resolve(), args.layer, materials=args.materials))
