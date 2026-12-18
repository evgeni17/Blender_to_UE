"""Round-trip Alembic without invoking GeometryScript on multi-material caches."""
import bpy
import json
from pathlib import Path
import numpy as np
import sys

lab = Path(sys.argv[-1])
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.fps = 24
assert bpy.ops.wm.alembic_import(filepath=str(lab/"Complex.abc"),as_background_job=False) == {"FINISHED"}
for key in json.loads((lab/"cache_reference.json").read_text()):
    scene.frame_set(int(key))
    deps = bpy.context.evaluated_depsgraph_get()
    chunks = []
    for obj in scene.objects:
        if obj.type != "MESH":
            continue
        ev = obj.evaluated_get(deps)
        mat = np.array(ev.matrix_world)
        vertices = np.empty(len(ev.data.vertices)*3,dtype=np.float32)
        ev.data.vertices.foreach_get("co",vertices)
        chunks.append((vertices.reshape(-1,3) @ mat[:3,:3].T + mat[:3,3])*[1,-1,1])
    assert len(chunks) == 29,len(chunks)
    np.concatenate(chunks).astype("f").tofile(lab/("cache"+key+".bin"))
