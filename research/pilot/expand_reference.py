"""Independent world-space checks for the cache in the source scene."""
import bpy
import json
import numpy as np
from pathlib import Path
import sys

lab = Path(sys.argv[-1])
scene = bpy.context.scene
objects = [bpy.data.objects[n] for n in json.loads((lab/"dynamic.json").read_text())]
cached = [o for o in objects if not any(m.type == "ARMATURE" and
          all(b.bbone_segments == 1 for b in m.object.data.bones) for m in o.modifiers)]
assert len(cached) == 29
refs = {}
for key in json.loads((lab/"skin_reference.json").read_text()):
    scene.frame_set(int(key))
    deps = bpy.context.evaluated_depsgraph_get()
    points = []
    for obj in cached:
        ev = obj.evaluated_get(deps)
        verts = ev.data.vertices
        for index in np.linspace(0,len(verts)-1,10,dtype=int):
            v = ev.matrix_world @ verts[int(index)].co
            points.append([v.x*100,-v.y*100,v.z*100])
    refs[key] = points
(lab/"cache_reference.json").write_text(json.dumps(refs))
