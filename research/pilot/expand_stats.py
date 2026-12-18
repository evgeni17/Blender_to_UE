"""Summarize standalone game timing with startup reported separately."""
import csv
import itertools
import json
from pathlib import Path
from statistics import median
import sys

lab = Path(sys.argv[-1])
profile = max((lab/"game/Saved/Profiling/CSV").glob("*.csv"),key=lambda p:p.stat().st_mtime)
csv.field_size_limit(32000000)
with profile.open(encoding="utf-8-sig") as file:
    rows = list(itertools.islice(csv.DictReader(file),418))
cuts = [i for i,row in enumerate(rows) if "shot_" in row["EVENTS"]]
assert cuts == [0,69,213,309,351,357],cuts
assert len(rows) == 418
instances = [int(r["GPUSceneInstanceCount"]) for r in rows[11:]]
assert median(instances) >= 824
assert median(float(r["GPU/Basepass"]) for r in rows[11:]) > 0
times = [float(row["FrameTime"]) for row in rows]
def summary(values):
    return dict(count=len(values),median_ms=median(values),p95_ms=sorted(values)[int(.95*len(values))],
                max_ms=max(values),over_budget=sum(v>1000/24 for v in values))
result = dict(cuts=cuts, instances=median(instances), zero_instance_rows=instances.count(0), startup_ms=times[0], frames=summary(times[1:]), warm=summary(times[11:]))
print(result)
(lab/"game.json").write_text(json.dumps(result,indent=2))
