"""Write static Blender mesh colors to the corresponding USD mesh in linear space."""
import numpy as np
from pxr import UsdGeom, Vt


def _values(collection, field, size, dtype):
    values = np.empty(len(collection) * size, dtype=dtype)
    collection.foreach_get(field, values)
    return values.reshape(-1, size) if size > 1 else values


def _material_colors(obj):
    indices = _values(obj.data.polygons, "material_index", 1, np.int32)
    palette = [slot.material.diffuse_color if slot.material else obj.color for slot in obj.material_slots]
    if not palette:
        return np.array([obj.color], dtype=np.float32), "constant", "OBJECT"
    palette.append(obj.color)
    indices[(indices < 0) | (indices >= len(palette))] = len(palette) - 1
    rgba = np.asarray(palette, dtype=np.float32)[indices]
    if np.all(rgba == rgba[0]):
        return rgba[:1], "constant", "MATERIAL"
    return rgba, "uniform", "MATERIAL"


def read_colors(obj, *, source="ATTRIBUTE", layer=None, fallback="OBJECT"):
    """Read an evaluated mesh. Explicit layer names must match, even with a fallback."""
    mesh = obj.data
    if obj.type != "MESH" or not mesh.polygons:
        raise ValueError(f"{obj.name_full}: expected a mesh with faces")
    if layer is not None and source != "ATTRIBUTE":
        raise ValueError("A named layer requires ATTRIBUTE mode")
    if source == "ATTRIBUTE":
        attrs = mesh.color_attributes
        attr = attrs.active_color if layer is None else attrs.get(layer)
        if attr is not None:
            if attr.domain not in ("POINT", "CORNER") or attr.data_type not in ("BYTE_COLOR", "FLOAT_COLOR"):
                raise ValueError(f"{obj.name_full}: unsupported {attr.domain} / {attr.data_type}")
            interpolation = "vertex" if attr.domain == "POINT" else "faceVarying"
            # Blender's color accessor already decodes byte RGB. Alpha stays linear.
            return _values(attr.data, "color", 4, np.float32), interpolation, attr.name
        if layer is not None or len(attrs):
            raise ValueError(f"{obj.name_full}: choose an existing color layer (requested {layer!r})")
        source = fallback
    if source == "OBJECT":
        return np.array([obj.color], dtype=np.float32), "constant", "OBJECT"
    if source == "MATERIAL":
        return _material_colors(obj)
    raise ValueError(f"Unknown color source {source!r}")


def write_display(geom, obj, **options):
    """Map one evaluated Blender object to a static USD mesh with identical topology."""
    rgba, interpolation, source = read_colors(obj, **options)
    mesh = obj.data
    counts, indices, points = geom.GetFaceVertexCountsAttr(), geom.GetFaceVertexIndicesAttr(), geom.GetPointsAttr()
    if any(attr.GetNumTimeSamples() for attr in (points, counts, indices)):
        raise ValueError(f"{geom.GetPath()}: expected static geometry")
    if (len(points.Get() or []) != len(mesh.vertices)
            or not np.array_equal(counts.Get(), _values(mesh.polygons, "loop_total", 1, np.int32))
            or not np.array_equal(indices.Get(), _values(mesh.loops, "vertex_index", 1, np.int32))):
        raise ValueError(f"{geom.GetPath()}: topology differs from {obj.name_full}")
    expected = {"vertex": len(mesh.vertices), "faceVarying": len(mesh.loops),
                "uniform": len(mesh.polygons), "constant": 1}
    if rgba.shape != (expected[interpolation], 4) or not np.isfinite(rgba).all():
        raise ValueError(f"{obj.name_full}: invalid color count or non-finite RGBA")
    color, opacity = geom.GetDisplayColorPrimvar(), geom.GetDisplayOpacityPrimvar()
    if any(p.GetAttr().GetNumTimeSamples() for p in (color, opacity)):
        raise ValueError(f"{geom.GetPath()}: refusing to replace animated colors")
    for primvar, values in ((color, Vt.Vec3fArray.FromNumpy(np.ascontiguousarray(rgba[:, :3]))),
                            (opacity, Vt.FloatArray.FromNumpy(np.ascontiguousarray(rgba[:, 3])))):
        if primvar.IsIndexed():
            primvar.BlockIndices()
        if not primvar.SetInterpolation(interpolation) or not primvar.Set(values):
            raise RuntimeError(f"Failed writing {primvar.GetName()} on {geom.GetPath()}")
    return dict(source=source, interpolation=interpolation, count=len(rgba))
