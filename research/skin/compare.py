"""Measure unordered deformed points from UE against the evaluated Blender meshes."""
import json
from pathlib import Path
import math
import sys

lab = Path(sys.argv[1])


def read(name):
    data = json.loads((lab / (name+".json")).read_text())
    assert len(data) == 9
    return data


def distance(expected, actual):
    remaining = list(actual)
    assert len(expected) == len(remaining), (len(expected), len(remaining))
    errors = []
    for point in expected:
        closest = min(remaining, key=lambda x: math.dist(x, point))
        remaining.remove(closest)
        errors.append(math.dist(closest, point))
    return errors


ref = read("reference")
skin = read("skin")
report = {}
for name in ("skin","poses","Bend","Copies"):
    actual = read(name)
    errors = []
    for i, frame in enumerate(actual):
        coords = frame["points"] if name in ("skin","poses") else frame
        errors.append(distance(ref[i]["topology" if name == "Copies" else "points"], coords))
    report[name] = dict(counts=list(map(len, errors)), max_cm=max(map(max, errors)),
                        per_frame_cm=list(map(max, errors)))
report["bone_max_cm"] = max(math.dist(a,b) for src, dst in zip(ref,skin)
                            for a,b in zip(src["bones"],dst["bones"]))
weights = read("poses")[0]["weights"]
active = [sorted((i,w) for i,w in row if w>0) for row in weights]
mid = [row for row in active if len(row) == 2]
assert len(mid) == 2 and len(active) == 6
for row in mid:
    assert [i for i,w in row] == [1,2] and all(abs(w-.5) < 1e-4 for i,w in row)
report["joint_weights"] = mid[0]
assert report["Copies"]["counts"] == [6]*4 + [12]*5
assert report["bone_max_cm"] < .01
assert all(report[k]["max_cm"] < .1 for k in ("skin","poses","Bend","Copies")), report
(lab / "results.json").write_text(json.dumps(report,indent=2)+"\n")
print({k:v["max_cm"] for k,v in report.items() if isinstance(v,dict)})
