"""Override the USD material in the UE-local root only."""
from pathlib import Path
from pxr import Sdf, Usd, UsdGeom
import sys

lab = Path(sys.argv[-1])
stage = Usd.Stage.Open(str(lab/"project/Content/Expanded/Source/World.usda"))
for prim in stage.Traverse():
    if prim.IsA(UsdGeom.Mesh):
        prim.CreateAttribute("unrealMaterial",Sdf.ValueTypeNames.String).Set(
            "/Game/Expanded/Preview/M_World.M_World")
stage.GetRootLayer().Save()
