"""Measure nearest vertex distances in centimetres, using Blender's KDTree."""
from pathlib import Path
import csv
import json
import sys
import numpy as np
from mathutils.kdtree import KDTree

lab = Path(sys.argv[-1])
ticks = np.array(json.loads((lab/"ticks.json").read_text()))
assert len(ticks) == 417
out = dict(median_ms=float(np.median(ticks)),p95_ms=float(np.percentile(ticks,95)),
           max_ms=float(max(ticks)), over_budget=int(sum(ticks>1000/24)))
checks = json.loads((lab/"checks.json").read_text())
out["cache_time_error_frames"] = max(abs(float(key)-2019-t["time"]*24) for key,t in checks.items())
for prefix in ("cache","skin"):
    errors = {}
    refs = json.loads((lab/(prefix+"_reference.json")).read_text())
    for key, samples in refs.items():
        vertices = np.fromfile(lab/(prefix+key+".bin"),dtype=np.float32).reshape(-1,3)
        tree = KDTree(len(vertices))
        for i,v in enumerate(vertices):
            tree.insert(v,i)
        tree.balance()
        errors[key] = [tree.find(v)[2] for v in samples]
    data = np.array(list(errors.values()))
    out[prefix] = dict(points=int(data.size),max_cm=float(data.max()),
                       p95_cm=float(np.percentile(data,95)),median_cm=float(np.median(data)),
                       maxima={key:max(values) for key,values in errors.items()})
profile = max((lab/"verify/Saved/Profiling/CSV").glob("*.csv"),key=lambda p:p.stat().st_mtime)
with profile.open(encoding="utf-8-sig") as file:
    rows = list(csv.DictReader(file))[10:427]
assert len(rows) == 417
for key in ("FrameTime","GPU/Basepass","GPUSceneInstanceCount","RHI/DrawCalls"):
    series = np.array([float(r[key]) for r in rows])
    out[key] = dict(min=float(series.min()),median=float(np.median(series)),
                    p95=float(np.percentile(series,95)), max=float(series.max()))
assert out["cache_time_error_frames"] < .01
assert out["skin"]["max_cm"] < .1 and out["cache"]["max_cm"] < .1, out
print(json.dumps(out))
(lab/"measured.json").write_text(json.dumps(out,indent=2))
