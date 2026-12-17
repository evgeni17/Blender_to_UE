"""Verify USD group and instance order against actual UE Render Data."""
import json
import math
from pathlib import Path
import unreal as u

lab = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir()))
world = u.get_editor_subsystem(u.UnrealEditorSubsystem).get_editor_world()
actors = u.get_editor_subsystem(u.EditorActorSubsystem)


def xyz(v):
    return [v.x, v.y, v.z]


def angle(a, b):
    cosine = sum(x*y for x, y in zip(a, b)) / (math.hypot(*a)*math.hypot(*b))
    return math.degrees(math.acos(max(-1, min(1, cosine))))


def read(asset, label):
    mesh = u.DynamicMesh()
    result = u.GeometryScript_AssetUtils.copy_mesh_from_static_mesh(
        asset, mesh, u.GeometryScriptCopyMeshFromAssetOptions(),
        u.GeometryScriptMeshReadLOD(lod_type=u.GeometryScriptLODType.RENDER_DATA))
    assert result[-1] == u.GeometryScriptOutcomePins.SUCCESS
    query = u.GeometryScript_MeshQueries
    corners = []
    for i in range(mesh.get_triangle_count()):
        valid, *points = query.get_triangle_positions(mesh, i)
        _, *normals, ok = query.get_triangle_normals(mesh, i)
        assert valid and ok and len(points) == len(normals) == 3
        # Reflection of the Y axis changes the relation of winding to normal.
        a, b, d = points
        x, y, z = xyz(b-a)
        r, s, t = xyz(d-a)
        cross = (y*t-z*s, z*r-x*t, x*s-y*r)
        assert angle(cross, xyz(normals[0])) > 90, label
        if label == "Green":
            _, *colors, painted = query.get_triangle_vertex_colors(mesh, i)
            assert painted and all((v.r, v.g, v.b) == (0, 1, 0) for v in colors)
        if label == "UV":
            *uvs, valid = query.get_triangle_u_vs(mesh, 0, i)
            assert valid and all((v.x, v.y) == (.25, .25) for v in uvs)
        corners.extend(zip(points, normals))
    return corners


def check(name):
    data = json.loads((lab / (name + ".json")).read_text())
    before = set(u.GameplayStatics.get_all_actors_of_class(world, u.Actor))
    stage = actors.spawn_actor_from_class(u.UsdStageActor, u.Vector(), transient=True)
    stage.set_use_prim_kinds_for_collapsing(False)
    stage.set_root_layer(str(lab / (name + ".usdc")))
    created = set(u.GameplayStatics.get_all_actors_of_class(world, u.Actor)) - before
    seen, groups = set(), set()
    distance, deviation = 0, 0
    details = {}
    for actor in created:
        for c in actor.get_components_by_class(u.StaticMeshComponent):
            assert c.static_mesh and isinstance(c, u.InstancedStaticMeshComponent)
            path = stage.get_source_prim_path(c.get_attach_parent())
            assert path in data["groups"] and path not in groups, (path, c.get_path_name())
            groups.add(path)
            ids = data["groups"][path]
            assert len(ids) == c.get_instance_count()
            corners = read(c.static_mesh, data["expected"][str(ids[0])]["name"])
            for i, uid in enumerate(ids):
                assert uid not in seen
                seen.add(uid)
                ref = data["expected"][str(uid)]
                remaining = ref["corners"].copy()
                t = c.get_instance_transform(i, True)
                sx, sy, sz = xyz(t.scale3d)
                assert min(sx, sy, sz) > 0
                errors = []
                for p, n in corners:
                    pos = xyz(u.MathLibrary.transform_location(t, p))
                    normal = xyz(u.MathLibrary.transform_direction(t, u.Vector(n.x/sx, n.y/sy, n.z/sz)))
                    best = min(remaining, key=lambda pair: math.dist(pos, pair[0]) + angle(normal, pair[1]))
                    remaining.remove(best)
                    errors.append((math.dist(pos, best[0]), angle(normal, best[1])))
                assert not remaining
                d, a = map(max, zip(*errors))
                assert d <= .1 and a <= 1, (name, path, i, ref["name"], d, a)
                distance, deviation = max(distance, d), max(deviation, a)
                if name == "variants":
                    details[ref["name"]] = dict(group=path, cm=round(d, 6), degrees=round(a, 6))
    assert groups == data["groups"].keys() and seen == set(map(int, data["expected"]))
    return dict(components=len(groups), placements=len(seen), max_cm=round(distance, 6),
                max_degrees=round(deviation, 6), details=details)


report = {key: check(key) for key in ("tiles", "moved", "variants")}
details = report["variants"]["details"]
common = details["Rotated"]["group"]
assert common == details["Scaled"]["group"] == details["Nested"]["group"]
assert len({common} | {details[key]["group"] for key in
                      ("Far", "Mirror", "Shear", "Override", "Green", "UV")}) == 7
(lab / "results.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
