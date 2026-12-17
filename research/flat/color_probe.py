"""Integration check on the 4.1 chart, in a disposable Blender process."""
import json
from pathlib import Path
import sys

import bpy
import numpy as np
from pxr import Usd, UsdGeom

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "geometry"))
from export_color import export_mesh
from display_color import write_display

out = Path(sys.argv[-1])
obj = bpy.context.scene.objects["Calibration"]
mesh = obj.data
attrs = mesh.color_attributes
report = {}


def check(name, interpolation, expected, **options):
    path = out / (name + ".usdc")
    selection = list(bpy.context.selected_objects)
    info = export_mesh(obj, path, **options)
    assert selection == list(bpy.context.selected_objects)
    stage = Usd.Stage.Open(str(path))
    geom, = [UsdGeom.Mesh(p) for p in stage.Traverse() if p.IsA(UsdGeom.Mesh)]
    rgb, alpha = geom.GetDisplayColorPrimvar(), geom.GetDisplayOpacityPrimvar()
    assert str(rgb.GetTypeName()) == "color3f[]" and str(alpha.GetTypeName()) == "float[]"
    assert rgb.GetInterpolation() == alpha.GetInterpolation() == interpolation
    assert not rgb.IsIndexed() and not alpha.IsIndexed()
    actual = np.column_stack((rgb.ComputeFlattened(), alpha.ComputeFlattened()))
    expected = np.asarray(expected)
    assert actual.shape == expected.shape
    peak = np.max(np.abs(actual - expected), axis=0)
    assert max(peak) < 1e-6, (name, peak)
    if info["source"] not in ("OBJECT", "MATERIAL"):
        raw = UsdGeom.PrimvarsAPI(geom).GetPrimvar(info["source"])
        assert raw.GetInterpolation() == interpolation
        assert np.allclose(raw.ComputeFlattened(), expected, rtol=0, atol=1e-6)
    report[name] = dict(info, max_rgb=float(max(peak[:3])), max_alpha=float(peak[3]))
    return stage, geom


def reject(call, message):
    try:
        call()
    except ValueError as exc:
        assert message in str(exc), exc
    else:
        raise AssertionError(message)


paint = [tuple(item.color) for item in attrs["Paint"].data]
stage, geom = check("flat", "faceVarying", paint)
assert abs(paint[-1][3] - 0.4) < 1e-6
# Replacing an indexed display primvar must not retain its old lookup table.
for p in (geom.GetDisplayColorPrimvar(), geom.GetDisplayOpacityPrimvar()):
    p.SetIndices([0] * len(paint))
write_display(geom, obj)
assert not geom.GetDisplayColorPrimvar().IsIndexed() and not geom.GetDisplayOpacityPrimvar().IsIndexed()
indices = list(geom.GetFaceVertexIndicesAttr().Get())
indices[:2] = reversed(indices[:2])
geom.GetFaceVertexIndicesAttr().Set(indices)
reject(lambda: write_display(geom, obj), "topology differs")

for domain in ("POINT", "CORNER"):
    for kind in ("BYTE_COLOR", "FLOAT_COLOR"):
        key = domain + "_" + kind
        attr = attrs.new(key, kind, domain)
        for i, item in enumerate(attr.data):
            item.color = ((i % 7) / 6, 0.2, 0.5, (i % 11) / 10)
        values = [tuple(item.color) for item in attr.data]
        attrs.active_color = attrs["Paint"]
        check(key, "vertex" if domain == "POINT" else "faceVarying", values, layer=key)
        if kind == "BYTE_COLOR":
            assert abs(values[0][1] - .2015563) < 1e-6
            assert abs(values[0][2] - .5028865) < 1e-6
attrs.active_color = attrs["POINT_BYTE_COLOR"]
check("active", "vertex", [tuple(v.color) for v in attrs.active_color.data])
reject(lambda: export_mesh(obj, out / "missing.usdc", layer="Absent"), "existing color layer")
assert not (out / "missing.usdc").exists()
obj.color = (.23, .4, .71, .35)
obj.material_slots[1].link = 'OBJECT'
override = bpy.data.materials.new("Override")
override.diffuse_color = (.25, .6, .9, .7)
obj.material_slots[1].material = override
materials = [tuple(obj.material_slots[p.material_index].material.diffuse_color) for p in mesh.polygons]
check("object", "constant", [tuple(obj.color)], source="OBJECT")
check("material", "uniform", materials, source="MATERIAL")
while len(attrs):
    attrs.remove(attrs[0])
check("fallback_object", "constant", [tuple(obj.color)])
check("fallback_material", "uniform", materials, fallback="MATERIAL")
obj.material_slots[1].material = None
# Removing an object override reveals the underlying mesh material on evaluation.
check("released_override", "uniform",
      [tuple(mesh.materials[p.material_index].diffuse_color) for p in mesh.polygons], fallback="MATERIAL")
obj.material_slots[1].link = 'DATA'
mesh.materials[1] = None
check("empty_slot", "uniform", [tuple(obj.color) if p.material_index == 1 else rgba
                                for p, rgba in zip(mesh.polygons, materials)], fallback="MATERIAL")
mesh.materials[1] = mesh.materials[0]
check("one_material", "constant", [tuple(mesh.materials[0].diffuse_color)], fallback="MATERIAL")
mesh.materials.clear()
check("no_material", "constant", [tuple(obj.color)], fallback="MATERIAL")
(out / "colors.json").write_text(json.dumps(report, indent=2) + "\n")
print(f"PASS {len(report)} USD color checks")
