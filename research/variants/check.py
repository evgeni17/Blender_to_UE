import json
from pathlib import Path
import unreal as u

lab = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir()))
world = u.get_editor_subsystem(u.UnrealEditorSubsystem).get_editor_world()
actors = u.get_editor_subsystem(u.EditorActorSubsystem)
before = set(u.GameplayStatics.get_all_actors_of_class(world, u.Actor))
stage = actors.spawn_actor_from_class(u.UsdStageActor, u.Vector(), transient=True)
stage.set_use_prim_kinds_for_collapsing(False)
stage.set_root_layer(str(lab / "variants.usdc"))
query = u.GeometryScript_MeshQueries
actual = []
for actor in set(u.GameplayStatics.get_all_actors_of_class(world, u.Actor)) - before:
    for c in actor.get_components_by_class(u.StaticMeshComponent):
        path = stage.get_source_prim_path(c)
        assert c.static_mesh, path
        ism = isinstance(c, u.InstancedStaticMeshComponent)
        transforms = ([c.get_instance_transform(i, True) for i in range(c.get_instance_count())]
                      if ism else [c.get_world_transform()])
        mesh = u.DynamicMesh()
        result = u.GeometryScript_AssetUtils.copy_mesh_from_static_mesh(
            c.static_mesh, mesh, u.GeometryScriptCopyMeshFromAssetOptions(),
            u.GeometryScriptMeshReadLOD(lod_type=u.GeometryScriptLODType.RENDER_DATA))
        assert result[-1] == u.GeometryScriptOutcomePins.SUCCESS
        for transform in transforms:
            for i in range(mesh.get_triangle_count()):
                valid, *points = query.get_triangle_positions(mesh, i)
                _, *colors, painted = query.get_triangle_vertex_colors(mesh, i)
                *uvs, textured = query.get_triangle_u_vs(mesh, 0, i)
                assert valid and painted and textured and len(points) == len(colors) == len(uvs) == 3, path
                corners = []
                for p, uv, rgb in zip(points, uvs, colors):
                    v = u.MathLibrary.transform_location(transform, p)
                    corners.append([v.x, v.y, v.z, uv.x, uv.y, rgb.r, rgb.g, rgb.b])
                actual.append(dict(path=path, ism=ism, material=c.get_material(0).get_name(),
                                   corners=sorted(corners)))
(lab / "actual.json").write_text(json.dumps(actual, indent=2))

# Positions alone cannot identify the three coincident witnesses.
expected = json.loads((lab / "expected.json").read_text())
remaining = actual.copy()
summary = {}
errors = [0.0] * 8
for item in expected:
    group = item["group"]
    matches = []
    for row in remaining:
        if not (row["path"].startswith(f"/root/{group}/") or (group == "Mixed" and row["ism"])):
            continue
        if not row["material"].startswith("MI_" + item["material"] + "_"):
            continue
        delta = [max(abs(a[i]-b[i]) for a, b in zip(row["corners"], item["corners"])) for i in range(8)]
        if max(delta[:3]) <= .1 and max(delta[3:]) < 1e-5:
            matches.append((row, delta))
    assert len(matches) == 1, (item, matches)
    row, delta = matches[0]
    remaining.remove(row)
    errors = list(map(max, errors, delta))
    counts = summary.setdefault(group, dict(triangles=0, instanced=0, material=item["material"]))
    counts["triangles"] += 1
    counts["instanced"] += int(row["ism"])
assert not remaining, remaining
assert summary["Mixed"]["instanced"] == 2 and summary["Realized"]["instanced"] == 0
report = dict(triangles=len(actual), corners=3*len(actual), groups=summary,
              max_axis_error_cm=max(errors[:3]), max_uv_error=max(errors[3:5]), max_rgb_error=max(errors[5:]))
(lab / "results.json").write_text(json.dumps(report, indent=2) + "\n")
