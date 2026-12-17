"""Frame-sampled rigid tracks, including single-source GN emitters with explicit IDs."""
from fractions import Fraction
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
from mathutils import Matrix
from pxr import Gf, Usd, UsdGeom

from .export_packed import author, digest, prototype


def key(obj):
    return str(obj.get("b2ue_id") or obj.name_full)


def instances(emitter, source, deps):
    geo = emitter.evaluated_geometry()
    cloud = geo.instances_pointcloud()
    result = {}
    if cloud and len(cloud.points):
        ids = cloud.attributes.get("b2ue_id")
        if not ids or ids.data_type != "INT":
            raise ValueError(f"{emitter.name}: expected integer b2ue_id on instances")
        for i, transform in enumerate(cloud.attributes["instance_transform"].data):
            uid = ids.data[i].value
            if uid in result:
                raise ValueError(f"{emitter.name}: duplicate b2ue_id {uid}")
            result[uid] = emitter.matrix_world @ transform.value
    # Reject nested offsets or multiple sources instead of guessing identity by proximity.
    def signature(matrix):
        return tuple(round(v, 5) for row in matrix for v in row)
    actual = []
    for item in deps.object_instances:
        if item.is_instance and item.parent.original == emitter.original and item.object.type == "MESH":
            if item.object.original != source.original:
                raise ValueError("Multiple GN sources")
            actual.append(signature(item.matrix_world))
    if sorted(actual) != sorted(map(signature, result.values())):
        raise ValueError("GN instance transforms differ from evaluated mesh placements")
    return result


def sample(matrix):
    pos, q, scale = matrix.decompose()
    if min(scale) <= 0 or any(abs(x) > 1e-5 for row in matrix - Matrix.LocRotScale(pos, q, scale) for x in row):
        raise ValueError("Animated shear, reflection or singular transform")
    def axes(v):
        return [v.x, -v.y, v.z]
    r = q.to_matrix()
    return dict(position_cm=axes(pos*100), forward=axes(r.col[0]), right=axes(-r.col[1]),
                up=axes(r.col[2]), scale=list(scale))


def publish(output, objects, emitters):
    scene = bpy.context.scene
    if not bpy.app.background or scene.unit_settings.scale_length != 1:
        raise ValueError("Expected background Blender with metre units")
    output = Path(output)
    if output.exists():
        raise FileExistsError(output)
    rate = Fraction(scene.render.fps) / Fraction(f"{scene.render.fps_base:.7g}")
    fps = dict(numerator=rate.numerator, denominator=rate.denominator)
    names = [key(obj).casefold() for obj in [*objects, *emitters]]
    if len(set(names)) != len(names):
        raise ValueError("Duplicate motion source ID")
    start, stop = scene.frame_start, scene.frame_end + 1
    tracks, meshes = {}, {}
    previous = scene.frame_current, scene.frame_subframe
    try:
        for frame in range(start, stop):
            scene.frame_set(frame)
            deps = bpy.context.evaluated_depsgraph_get()
            def record(uid, obj, matrix, visible):
                slots = tuple(s.material.name_full if s.material else None for s in obj.material_slots)
                data = prototype(obj, Matrix.Identity(3), None, slots)
                mesh = digest(data)
                meshes.setdefault(mesh, data)
                track = tracks.setdefault(uid, dict(mesh=mesh, frames={}))
                if track["mesh"] != mesh or frame in track["frames"]:
                    raise ValueError(f"{uid}: changed geometry or duplicate ID at {frame}")
                track["frames"][frame] = dict(visible=visible, **sample(matrix))
            for obj in objects:
                ev = obj.evaluated_get(deps)
                record("object/" + key(obj), ev, ev.matrix_world, not ev.hide_render)
            for emitter, source in emitters.items():
                ev, src = emitter.evaluated_get(deps), source.evaluated_get(deps)
                if ev.data.polygons:
                    raise ValueError("Mixed GN output requires a separate mesh track")
                for i, matrix in instances(ev, src, deps).items():
                    record(f"gn/{key(emitter)}/{i}", src, matrix, not ev.hide_render)
    finally:
        scene.frame_set(previous[0], subframe=previous[1])
    if not tracks:
        raise ValueError("No motion tracks")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        path = Path(tmp) / "motion"
        path.mkdir()
        stage = Usd.Stage.CreateNew(str(path / "prototypes.usdc"))
        UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
        UsdGeom.SetStageMetersPerUnit(stage, 1)
        stage.SetDefaultPrim(UsdGeom.Xform.Define(stage, "/World").GetPrim())
        for mesh, data in meshes.items():
            author(stage, "/World/P" + mesh, data, [(0, (0, 0, 0), Gf.Quath(1), (1, 1, 1))])
        stage.GetRootLayer().Save()
        (path / "motion.json").write_text(json.dumps(dict(start=start, stop=stop, fps=fps, tracks=tracks),
                                                    allow_nan=False, sort_keys=True))
        path.rename(output)
