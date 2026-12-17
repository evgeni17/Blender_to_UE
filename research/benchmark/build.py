"""Generate identical linked grids for both USD representations."""
from pathlib import Path
import sys
import time

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from geometry.export_mapped import publish as mapped
from geometry.export_packed import publish as packed

lab = Path(sys.argv[-1])
for n, columns in [(1000, 40), (10000, 125)]:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mesh = bpy.data.meshes.new("Tile")
    mesh.from_pydata([(-.4,-.4,0),(.4,-.4,0),(.4,.4,0),(-.4,.4,0)], [], [(0,1,2),(0,2,3)])
    mesh.update()
    paint = mesh.color_attributes.new("Paint", "FLOAT_COLOR", "CORNER")
    for value in paint.data:
        value.color = (.8,.4,.1,1)
    for i in range(n):
        obj = bpy.data.objects.new(f"Tile{i:05}",mesh)
        bpy.context.scene.collection.objects.link(obj)
        obj.location = (i%columns-columns/2+.5, i//columns-n//columns/2+.5, 0)
    for revision in range(2):
        obj.location.z = revision
        bpy.context.view_layer.update()
        for export in (packed, mapped):
            name = export.__module__.split("_")[-1]
            path = lab / f"{name}_{n}_{revision}.usdc"
            start = time.perf_counter()
            export(path, "Paint")
            print(path, time.perf_counter()-start, flush=True)
