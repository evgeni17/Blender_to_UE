"""Publish the pilot through the installed operator and compare its routing with the reference."""
import json
from pathlib import Path
import resource
import sys
import time
import bpy
from bl_ext.user_default.b2ue_cameras import evaluated, motion

lab, reference = map(Path, sys.argv[-2:])
scene = bpy.context.scene
scene.frame_set(2053)
scene.b2ue.all_scenes = False
scene.b2ue.motion = scene.b2ue.world_bake = True
scene.b2ue.directory = str(lab / "publication")
moving = evaluated.moving


def check(*args):
    cache = moving(*args)
    rigs, _ = motion.partition()
    objects = set(cache).union(*rigs.values())
    expected = set(json.loads((reference / "dynamic.json").read_text()))
    assert {obj.name for obj in objects} == expected
    assert (len(objects), len(cache), len(rigs)) == (42, 29, 7)
    return cache


evaluated.moving = check
start = time.perf_counter()
assert bpy.ops.b2ue.publish_cameras(save_ids=True, include_geometry=True) == {'FINISHED'}
print("PASS", time.perf_counter() - start, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1048576)
