"""UE 5.8 Python commandlet. Use only in a disposable blank project."""
from collections import Counter
import json
import math
from pathlib import Path
import sys

import unreal as u

sys.path.insert(0, str(Path(__file__).resolve().parent))
from camera_sequence import build_sequence

folder = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())) / "fixture"
data = json.loads((folder / "shots.json").read_text())
actors = u.get_editor_subsystem(u.EditorActorSubsystem)
world = u.get_editor_subsystem(u.UnrealEditorSubsystem).get_editor_world()
report = {}


def save():
    (folder / "unreal.json").write_text(json.dumps(report, indent=2))


def read_mesh(asset, lod_type):
    mesh = u.DynamicMesh()
    options = u.GeometryScriptCopyMeshFromAssetOptions()
    result = u.GeometryScript_AssetUtils.copy_mesh_from_static_mesh(
        asset, mesh, options, u.GeometryScriptMeshReadLOD(lod_type=lod_type))
    query = u.GeometryScript_MeshQueries
    assert result[-1] == u.GeometryScriptOutcomePins.SUCCESS
    triangles = []
    for i in range(mesh.get_triangle_count()):
        _, *colors, valid_color = query.get_triangle_vertex_colors(mesh, i)
        _, *normals, valid_normal = query.get_triangle_normals(mesh, i)
        triangles.append(dict(
            colors=[[round(v, 6) for v in (c.r, c.g, c.b, c.a)] for c in colors] if valid_color else [],
            normals=[[round(v, 6) for v in (n.x, n.y, n.z)] for n in normals] if valid_normal else []))
    return triangles


def inspect_stage(name):
    before = set(u.GameplayStatics.get_all_actors_of_class(world, u.Actor))
    stage = actors.spawn_actor_from_class(u.UsdStageActor, u.Vector(), transient=True)
    stage.set_use_prim_kinds_for_collapsing(False)
    stage.set_root_layer(str(folder / name))
    new = set(u.GameplayStatics.get_all_actors_of_class(world, u.Actor)) - before
    counts = Counter()
    assets = {}
    locations = []
    for actor in new:
        for component in actor.get_components_by_class(u.StaticMeshComponent):
            counts[component.get_class().get_name()] += 1
            if component.static_mesh:
                assets[component.static_mesh.get_path_name()] = component.static_mesh
            if isinstance(component, u.InstancedStaticMeshComponent):
                for i in range(component.get_instance_count()):
                    locations.append(component.get_instance_transform(i, True).translation)
            else:
                locations.append(component.get_world_location())
    actual = Counter((round(v.x, 3), round(v.y, 3), round(v.z, 3)) for v in locations)
    target = Counter(tuple(v) for v in data["positions"])
    stats = dict(actors=len(new), components=counts, assets=len(assets), placements=len(locations),
                 matched=sum((actual & target).values()), extra=list((actual - target).elements())[:4])
    report[name] = stats
    save()
    for asset in list(assets.values())[:3]:
        for lod in [u.GeometryScriptLODType.SOURCE_MODEL, u.GeometryScriptLODType.RENDER_DATA]:
            stats.setdefault(lod.name, []).append(read_mesh(asset, lod))
    save()


for name in ["mapped.usdc", "refs.usdc", "packed.usdc", "flat.usdc"]:
    inspect_stage(name)


frames = data["frames"]
width, height = data["size"]
seq, cameras, cuts = build_sequence(data, "LS_Probe")
stats = dict(cuts=[], checks=[])
report["sequencer"] = stats
for section in cuts.get_sections():
    stats["cuts"].append([section.get_start_frame(), section.get_end_frame()])
for key, rate in [("rate", seq.get_display_rate()), ("tick", seq.get_tick_resolution())]:
    stats[key] = [rate.numerator, rate.denominator]
save()

player, owner = u.LevelSequencePlayer.create_level_sequence_player(
    world, seq, u.MovieSceneSequencePlaybackSettings())
for f in frames:
    params = u.MovieSceneSequencePlaybackParams()
    params.frame = u.FrameTime(frame_number=u.FrameNumber(f["frame"]))
    params.position_type = u.MovieScenePositionType.FRAME
    params.update_method = u.UpdatePositionMethod.JUMP
    player.set_playback_position(params)
    active = player.get_active_camera_component()
    component = cameras[f["name"]]
    position = component.get_world_location()
    focal_px = width / (2 * math.tan(math.radians(component.get_horizontal_field_of_view()) / 2))
    center_x = width * (1 - component.get_horizontal_projection_offset()) / 2
    center_y = height * (1 + component.get_vertical_projection_offset()) / 2
    errors = []
    for point, expected in zip(data["landmarks"], f["pixels"]):
        delta = u.Vector(*point) - position
        depth = delta.dot(component.get_forward_vector())
        x = center_x + focal_px * delta.dot(component.get_right_vector()) / depth
        y = center_y - focal_px * delta.dot(component.get_up_vector()) / depth
        errors.append(math.dist([x, y], expected))
    stats["checks"].append(dict(frame=f["frame"], name=f["name"], active=active == component,
                                 lens_mm=component.current_focal_length, max_px=max(errors),
                                 center=[center_x, center_y]))
    save()
player.stop()

assert stats["cuts"] == [[101, 106], [106, 110], [110, 113]]
assert stats["rate"] == data["rate"]
assert all(c["active"] and c["max_px"] < 0.01 for c in stats["checks"])
for filename in ["refs.usdc", "mapped.usdc", "packed.usdc"]:
    assert report[filename]["placements"] == report[filename]["matched"] == 272
assert report["packed.usdc"]["components"] == {"InstancedStaticMeshComponent": 1}
for filename in ["mapped.usdc", "packed.usdc"]:
    for triangles in report[filename]["RENDER_DATA"]:
        assert len(triangles) == 2
        for tri in triangles:
            assert len(tri["colors"]) == len(tri["normals"]) == 3
            for color, normal in zip(tri["colors"], tri["normals"]):
                red = color[0] > 0.5
                expected = [1, 0.48453, 0, 1] if red else [0, 0.73536, 1, 0.4]
                assert math.dist(color, expected) < 0.005
                assert math.dist(normal, [0.6, 0.8, 0] if red else [0, 0.8, 0.6]) < 0.01
        assert {tri["colors"][0][0] for tri in triangles} == {0, 1}
report["passed"] = True
save()
