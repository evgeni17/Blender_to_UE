"""Sample a pilot cut on a private copy. Keep camera data and frames local."""
import json
from pathlib import Path
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from camera.export_blender import build_publication

root = Path(sys.argv[-1])
scene = bpy.context.scene
layer = bpy.context.view_layer
render = scene.render
assert bpy.app.background and render.engine == "BLENDER_WORKBENCH"
assert (render.resolution_x, render.resolution_y, render.resolution_percentage) == (2560, 1080, 100)
assert scene.unit_settings.scale_length == 1
first, cut, last = 2019, 2088, 2089
keys = [first, (first + cut - 1) // 2, cut - 1, cut, last]
branches = list(layer.layer_collection.children)
heavy = max((c for c in bpy.data.collections if not c.children),
            key=lambda c: sum(len(o.data.polygons) for o in c.objects if o.type == "MESH"))
assert sum(len(o.data.polygons) for o in heavy.objects if o.type == "MESH") == 6300162
heavy_meshes = {o for o in heavy.objects if o.type == "MESH"}
layout = next(a.spaces.active.shading for a in bpy.context.screen.areas if a.type == "VIEW_3D")
assert (layout.type, layout.color_type, layout.light) == ("SOLID", "MATERIAL", "STUDIO")
assert not layout.show_cavity and not layout.show_shadows
assert scene.display.shading.show_cavity
frames = root / "reference"
frames.mkdir()
render.image_settings.media_type = "IMAGE"
render.image_settings.file_format = "PNG"
render.use_file_extension = True
render.use_stamp = False
render.use_compositing = False
render.use_sequencer = False


def write(filename, data):
    (root / filename).write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n")


def sample_points(cam, deps):
    # Ray hits are frozen in world space. No surface or character is exported.
    corners = cam.data.view_frame(scene=scene)
    lo, hi = [op(c.x for c in corners) for op in (min, max)]
    low, high = [op(c.y for c in corners) for op in (min, max)]
    points = []
    for u in (.12, .32, .5, .68, .88):
        for v in (.2, .5, .8):
            ray = Vector((lo + u*(hi-lo), low + v*(high-low), corners[0].z))
            direction = cam.matrix_world.to_quaternion() @ ray.normalized()
            hit, pos, _, _, obj, _ = scene.ray_cast(deps, cam.matrix_world.translation, direction,
                                                    distance=cam.data.clip_end)
            if hit:
                points.append(dict(xyz=list(pos), heavy=obj.original in heavy_meshes))
    return points


points, views = [], {}
for f in keys:
    scene.frame_set(f)
    deps = bpy.context.evaluated_depsgraph_get()
    camera = scene.camera.evaluated_get(deps)
    hits = sample_points(camera, deps)
    views[f] = dict(camera=scene.camera.name, hits=len(hits), heavy_hits=sum(p["heavy"] for p in hits),
                    heavy_visible=sum(o.visible_get() for o in heavy_meshes),
                    branches={b.name:dict(excluded=b.exclude,
                              visible=sum(o.visible_get() for o in b.collection.all_objects))
                              for b in branches})
    points.extend(hits)
    print("PILOT", f, scene.camera.name, len(hits), views[f]["heavy_hits"], flush=True)
write("visibility.json", dict(collection=heavy.name, frames=views))
assert len(points) >= 5
write("points.json", points)
reference = {}
for f in range(first, last+1):
    scene.frame_set(f)
    camera = scene.camera.evaluated_get(bpy.context.evaluated_depsgraph_get())
    coords = {}
    for i, point in enumerate(points):
        x, y, z = world_to_camera_view(scene, camera, Vector(point["xyz"]))
        if camera.data.clip_start < z < camera.data.clip_end and 0 <= x <= 1 and 0 <= y <= 1:
            coords[i] = [x, 1-y]
    reference[f] = dict(camera=scene.camera.name, coords=coords)
write("projection.json", reference)
package, _ = build_publication(scene, frame_range=(first, last))
write("cameras.json", package)
for f in keys:
    scene.frame_set(f)
    render.filepath = str(frames / f"{f}.png")
    assert bpy.ops.render.render(write_still=True) == {"FINISHED"}
