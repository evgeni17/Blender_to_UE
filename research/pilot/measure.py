"""Measure isolated control centers in the actual UE raster, including the cut."""
import json
import math
from pathlib import Path
import struct
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from research.camera_render_measure import centroid

lab = Path(sys.argv[1])
ref = json.loads((lab / "projection.json").read_text())
report = json.loads((lab / "reopen.json").read_text())
width, height = report["raster"]
images = {p.stem:p for p in (lab / "renders").glob("*.png")}
assert images.keys() == ref.keys()
results = {}
for frame, record in ref.items():
    path = images[frame]
    with path.open("rb") as stream:
        assert struct.unpack(">2I", stream.read(24)[16:24]) == (width, height)
    pixels = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(path), "-frames:v", "1",
                                      "-pix_fmt", "gray", "-f", "rawvideo", "pipe:1"])
    assert len(pixels) == width * height
    points = [(x*width, y*height) for x, y in record["coords"].values()]
    errors = []
    for i, (x, y) in enumerate(points):
        if min(x, y, width-x, height-y) < 30:
            continue
        if any(math.dist((x, y), p) < 55 for j, p in enumerate(points) if i != j):
            continue
        actual = centroid(pixels, width, height, (x, y))
        errors.append(math.dist(actual, (x, y)))
    assert len(errors) >= 5, frame
    results[frame] = dict(count=len(errors), max_px=max(errors))
(lab / "raster_frames.json").write_text(json.dumps(results, indent=2) + "\n")
report["mrq"] = dict(frames=len(images), projections=sum(r["count"] for r in results.values()),
                     max_px=max(r["max_px"] for r in results.values()),
                     key_frames={f:results[f] for f in report["key_frames"]})
print(report["mrq"])
assert report["mrq"]["max_px"] < .5
(lab / "results.json").write_text(json.dumps(report, indent=2) + "\n")
