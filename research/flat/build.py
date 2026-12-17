"""Generate the Flat reference in an isolated Blender process."""
import json
from math import degrees
from pathlib import Path
import sys

import bpy
from mathutils import Vector

if not bpy.app.background:
    raise RuntimeError("Run this fixture in background Blender only")
out = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
out.mkdir(parents=True, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
width, height = 1280, 800
render = scene.render
render.engine = 'BLENDER_WORKBENCH'
render.resolution_x, render.resolution_y, render.resolution_percentage = width, height, 100
render.film_transparent = False
render.dither_intensity = 0
render.image_settings.file_format = 'PNG'
render.image_settings.color_mode = 'RGB'
render.image_settings.color_depth = '8'
render.filepath = '//flat.png'
scene.display_settings.display_device = 'sRGB'
view = scene.view_settings
view.view_transform, view.look = 'Standard', 'None'
view.exposure, view.gamma = 0, 1
scene.display.render_aa = 'OFF'
shading = scene.display.shading
shading.light, shading.color_type = 'FLAT', 'VERTEX'
shading.show_shadows = shading.show_cavity = shading.show_object_outline = False
shading.show_specular_highlight = shading.show_xray = False
scene.world = bpy.data.worlds.new("Charcoal")
scene.world.color = (0.012, 0.016, 0.024)
camera = bpy.data.cameras.new("Chart")
camera.type = 'ORTHO'
camera.ortho_scale = width / 100
scene.camera = bpy.data.objects.new("Chart", camera)
scene.collection.objects.link(scene.camera)
scene.camera.location = (0, 0, 10)

# Pixel coordinates use top-left origin and half-open rectangles.
vertices, faces, colors, normals, slots, patches = [], [], [], [], [], []


def corners(rect):
    left, top, right, bottom = rect
    base = len(vertices)
    for x, y in [(left, bottom), (right, bottom), (right, top), (left, top)]:
        vertices.append(((x - width / 2) / 100, (height / 2 - y) / 100, 0))
    return list(range(base, base + 4))


def face(indices, rgba, slot, normal=(0, 0, 1)):
    faces.append(indices)
    colors.extend(rgba)
    normals.extend([normal] * len(indices))
    slots.append(slot)


def patch(name, rect, rgb):
    color = (*rgb, 1)
    face(corners(rect), [color] * 4, len(patches) % 2)
    patches.append(dict(name=name, rect=rect, linear_rgba=color))


palette = [
    (1, 0, 0), (1, .2, 0), (1, 1, 0), (0, 1, 0), (0, 1, 1), (0, .5, 1), (0, 0, 1), (1, 0, 1),
    (.65, .025, .04), (.95, .18, .04), (.96, .57, .025), (.24, .61, .045),
    (.01, .48, .34), (.015, .27, .61), (.15, .065, .54), (.52, .035, .29),
    (.94, .42, .37), (1, .58, .34), (.95, .79, .37), (.58, .83, .38),
    (.26, .79, .63), (.29, .64, .97), (.52, .42, .9), (.89, .36, .64),
]
for index, rgb in enumerate(palette):
    row, col = divmod(index, 8)
    x, y = 40 + col * 152, 40 + row * 152
    patch(f"C{index + 1:02d}", [x, y, x + 136, y + 136], rgb)
for index, value in enumerate([0, .0031308, .018, .05, .1, .18, .2, .5, .75, 1]):
    x = 40 + index * 92
    patch(f"G{index + 1:02d}", [x, 512, x + 76, 628], (value,) * 3)
ramp = [40, 644, 944, 760]
black, white = (0, 0, 0, 1), (1, 1, 1, 1)
face(corners(ramp), [black, white, white, black], 0)
split = [976, 512, 1240, 760]
a, b, c, d = corners(split)
face([a, b, c], [(1, .2, 0, 1)] * 3, 0, (.6, 0, .8))
face([a, c, d], [(0, .5, 1, .4)] * 3, 1, (0, .6, .8))
mesh = bpy.data.meshes.new("Calibration")
mesh.from_pydata(vertices, [], faces)
mesh.update()
obj = bpy.data.objects.new("Calibration", mesh)
scene.collection.objects.link(obj)
for name, diffuse in [("A", (.75, .1, .25, 1)), ("B", (.05, .6, .2, 1))]:
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = diffuse
    mesh.materials.append(mat)
for poly, slot in zip(mesh.polygons, slots):
    poly.material_index = slot
    poly.use_smooth = True
mesh.normals_split_custom_set(normals)
paint = mesh.color_attributes.new("Paint", "FLOAT_COLOR", "CORNER")
for item, color in zip(paint.data, colors):
    item.color = color
mesh.color_attributes.active_color = paint
mesh.color_attributes.render_color_index = 0
scene.view_layers[0].objects.active = obj
obj.select_set(True)
for area in bpy.context.screen.areas:
    if area.type == 'VIEW_3D':
        space = area.spaces.active
        space.region_3d.view_perspective = 'CAMERA'
        space.shading.light, space.shading.color_type = 'FLAT', 'VERTEX'
        space.shading.show_object_outline = False
        space.overlay.show_overlays = False

bpy.ops.wm.save_as_mainfile(filepath=str(out / "flat.blend"))
bpy.ops.render.render(write_still=True)
bpy.ops.wm.open_mainfile(filepath=str(out / "flat.blend"))
scene = bpy.context.scene
mesh = scene.objects["Calibration"].data
paint = mesh.color_attributes.active_color
assert paint.name == "Paint" and mesh.has_custom_normals
assert len(mesh.materials) == 2 and list(mesh.polygons[-2].vertices)[::2] == list(mesh.polygons[-1].vertices)[:2]
triangles = []
for poly in mesh.polygons[-2:]:
    loops = list(poly.loop_indices)
    triangles.append(dict(vertices=list(poly.vertices), material=mesh.materials[poly.material_index].name,
                          normals=[list(mesh.corner_normals[i].vector) for i in loops],
                          rgba=list(paint.data[loops[0]].color)))
angle = degrees(Vector(triangles[0]["normals"][0]).angle(Vector(triangles[1]["normals"][0])))
assert abs(angle - 50.208) < .02, angle
view = scene.view_settings
shading = scene.display.shading
settings = dict(blender=bpy.app.version_string, engine=scene.render.engine, size=[width, height],
                light=shading.light, color_type=shading.color_type, layer=[paint.name, paint.domain, paint.data_type],
                device=scene.display_settings.display_device, transform=view.view_transform, look=view.look,
                exposure=view.exposure, gamma=view.gamma, curves=view.use_curve_mapping,
                dither=scene.render.dither_intensity, aa=scene.display.render_aa,
                shadows=shading.show_shadows, cavity=shading.show_cavity, outline=shading.show_object_outline,
                pixel_origin="top left, exclusive right and bottom bounds")
record = dict(settings=settings, patches=patches, ramp=ramp, split=split, triangles=triangles, angle_deg=angle)
(out / "chart.json").write_text(json.dumps(record, indent=2) + "\n")
