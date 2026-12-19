"""Static viewport geometry grouped by evaluated prototype and optional spatial cell."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Matrix, Quaternion
from pxr import Gf, Sdf, Usd, UsdGeom

if __package__:
    from .display_color import read_colors
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from display_color import read_colors


def digest(value):
    return hashlib.sha256(json.dumps(value, allow_nan=False, sort_keys=True).encode()).hexdigest()


def identity(item):
    def key(obj):
        return str(obj.original.get("b2ue_id") or obj.original.name_full)
    source = [key(item.object)]
    if item.is_instance:
        source += [key(item.parent), list(item.persistent_id)]
    return int(digest(source)[:15], 16)


def split_transform(matrix, radius):
    linear = matrix.to_3x3()
    if abs(linear.determinant()) < 1e-10:
        raise ValueError("Singular transform")
    scale = linear.to_scale()
    q = linear.to_quaternion()
    half = Gf.Quath(*q)
    rounded = Quaternion((half.GetReal(), *half.GetImaginary()))
    # PointInstancer can compose the stored half quaternion without normalizing
    # it. The resulting matrix also changes scale. Bound both interpretations.
    rotation = rounded.normalized().to_matrix()
    unit = Matrix.Identity(3)
    raw = unit + (rotation - unit) * rounded.dot(rounded)
    diagonal = Matrix.Diagonal(scale)
    bound = radius * max(math.sqrt(sum(x*x for row in linear - r @ diagonal for x in row))
                         for r in (rotation, raw))
    # USD orientations are half precision. Bake if the error bound exceeds 0.05 cm.
    shear = any(abs(linear.col[i].normalized().dot(linear.col[j].normalized())) > 1e-6
                for i, j in ((0, 1), (0, 2), (1, 2)))
    if shear or linear.determinant() < 0 or bound > .0005:
        return linear, Gf.Quath(1), (1, 1, 1)
    return Matrix.Identity(3), half, tuple(scale)


def prototype(obj, bake, layer, slots, fallback="OBJECT"):
    mesh = obj.data
    normal = bake.inverted().transposed()
    loops = [list(p.loop_indices) for p in mesh.polygons]
    if bake.determinant() < 0:
        loops = [face[::-1] for face in loops]
    order = [i for face in loops for i in face]
    indices = [mesh.loops[i].vertex_index for i in order]
    rgba, domain, _ = read_colors(obj, layer=layer, fallback=fallback)
    color_indices = {"vertex": indices, "faceVarying": order, "uniform": [i for i, face in enumerate(loops) for _ in face],
                     "constant": [0]*len(order)}[domain]
    return dict(points=[tuple(bake @ v.co) for v in mesh.vertices],
                counts=list(map(len, loops)), indices=indices,
                normals=[tuple((normal @ mesh.corner_normals[i].vector).normalized()) for i in order],
                colors=rgba[color_indices].tolist(),
                uv=[(uv.name, [tuple(uv.data[i].uv) for i in order]) for uv in mesh.uv_layers],
                slots=slots, materials=[p.material_index for p in mesh.polygons])


def author(stage, path, data, rows):
    pi = UsdGeom.PointInstancer.Define(stage, path)
    tile = UsdGeom.Mesh.Define(stage, path + "/Mesh")
    tile.CreatePointsAttr(data["points"])
    tile.CreateFaceVertexCountsAttr(data["counts"])
    tile.CreateFaceVertexIndicesAttr(data["indices"])
    tile.CreateSubdivisionSchemeAttr("none")
    tile.CreateNormalsAttr(data["normals"])
    tile.SetNormalsInterpolation("faceVarying")
    tile.CreateDisplayColorPrimvar("faceVarying").Set([c[:3] for c in data["colors"]])
    tile.CreateDisplayOpacityPrimvar("faceVarying").Set([c[3] for c in data["colors"]])
    for i, (_, values) in enumerate(data["uv"]):
        UsdGeom.PrimvarsAPI(tile).CreatePrimvar("st" if not i else f"st{i}",
            Sdf.ValueTypeNames.TexCoord2fArray, "faceVarying").Set(values)
    tile.GetPrim().SetCustomDataByKey("b2ueMaterialSlots", json.dumps(data["slots"]))
    UsdGeom.PrimvarsAPI(tile).CreatePrimvar("b2ueMaterialIndex", Sdf.ValueTypeNames.IntArray,
                                           "uniform").Set(data["materials"])
    pi.CreatePrototypesRel().SetTargets([tile.GetPath()])
    pi.CreateProtoIndicesAttr([0]*len(rows))
    pi.CreateIdsAttr([r[0] for r in rows])
    pi.CreatePositionsAttr([r[1] for r in rows])
    pi.CreateOrientationsAttr([r[2] for r in rows])
    pi.CreateScalesAttr([r[3] for r in rows])


def publish(output, layer=None, cell=0, *, exclude=(), fallback="OBJECT", slot_name=str):
    output = Path(output).resolve()
    if bpy.context.mode != "OBJECT":
        raise RuntimeError("Switch to Object Mode")
    if output.exists() or output.suffix != ".usdc" or cell < 0:
        raise ValueError("Choose a new .usdc file and nonnegative cell size")
    if bpy.context.scene.unit_settings.scale_length != 1:
        raise ValueError("Expected one metre per Blender unit")
    radii = {}
    groups, meshes, cache, seen = {}, {}, {}, set()
    for item in bpy.context.evaluated_depsgraph_get().object_instances:
        obj = item.object
        if obj.type != "MESH" or not obj.data.polygons or not item.show_self:
            continue
        if not item.is_instance and obj.original in exclude:
            continue
        uid = identity(item)
        if uid in seen:
            raise ValueError(f"Duplicate placement ID for {obj.name_full}")
        seen.add(uid)
        pos = tuple(item.matrix_world.translation)
        pointer = obj.data.as_pointer()
        if pointer not in radii:
            radii[pointer] = max(v.co.length for v in obj.data.vertices)
        bake, rotation, scale = split_transform(item.matrix_world, radii[pointer])
        slots = tuple(slot_name(s.material.name_full) if s.material else None for s in obj.material_slots)
        key = (pointer, tuple(obj.color), slots, tuple(map(tuple, bake)))
        if key not in cache:
            data = prototype(obj, bake, layer, slots, fallback)
            cache[key] = digest(data)
            meshes[cache[key]] = data
        block = tuple(math.floor(x/cell) for x in pos) if cell else ()
        groups.setdefault((cache[key], block), []).append((uid, pos, rotation, scale))
    if not groups and not exclude:
        raise ValueError("No polygon meshes")
    output.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        target = Path(tmp) / "packed.usdc"
        stage = Usd.Stage.CreateNew(str(target))
        UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
        UsdGeom.SetStageMetersPerUnit(stage, 1)
        stage.SetDefaultPrim(UsdGeom.Xform.Define(stage, "/World").GetPrim())
        for i, ((key, block), rows) in enumerate(sorted(groups.items())):
            author(stage, f"/World/Group_{i}", meshes[key], sorted(rows))
        scene_id = bpy.context.scene.get("b2ue_scene_id")
        if scene_id:
            stage.GetRootLayer().customLayerData = {"b2ue_scene_id": str(scene_id)}
        if exclude:
            with (output.parent / "Motion/motion.json").open("rb") as stream:
                checksum = hashlib.file_digest(stream, "sha256").hexdigest()
            root = stage.GetRootLayer()
            root.customLayerData = dict(root.customLayerData, b2ue_motion=checksum)
        stage.GetRootLayer().Save()
        target.rename(output)
    return len(groups), len(seen)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output")
    parser.add_argument("--layer")
    parser.add_argument("--cell", type=float, default=0, help="Spatial cell width in metres, zero disables")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    print(publish(args.output, args.layer, args.cell))
