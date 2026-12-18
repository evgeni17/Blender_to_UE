"""Check both routes against the same Blender data and collect public metrics."""
import json
from pathlib import Path
import sys

lab = Path(sys.argv[1])


def read(path):
    return json.loads((lab / path).read_text())


report = {}
assert read("mapped_reference.json") == read("packed_reference.json")
for mode in ("mapped", "packed"):
    build = read(mode + "_build.json")
    result = read(mode + "/results.json")
    details = read(mode + "/details.json")
    reference = read(mode + "_reference.json")
    assert result["placements"] == build["placements"] == 59
    assert result["triangles"] == build["faces"]
    assert details.keys() == reference.keys()
    for key, row in details.items():
        assert row["triangles"] == reference[key]["faces"]
        assert len(row["errors"]) == len(reference[key]["corners"])
    assert result["outside"] == [0, 0, 0], (mode, result)
    assert result["components"] == build["authored"]
    report[mode] = dict(blender=build, unreal=result)
assert read("update.json") == read("reopen.json")
report["marker"] = read("reopen.json")
report["camera_only"] = read("camera_update.json")
(lab / "results.json").write_text(json.dumps(report, indent=2)+"\n")
print(lab / "results.json")
