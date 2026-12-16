"""Check landmark centroids in Movie Render Queue PNGs against Blender."""
import json
import math
from pathlib import Path
import struct
import subprocess
import sys


def centroid(pixels, width, height, point):
    cx, cy = point
    nearest = []
    for y in range(max(0, int(cy) - 25), min(height, int(cy) + 26)):
        row = y * width
        for x in range(max(0, int(cx) - 25), min(width, int(cx) + 26)):
            if pixels[row + x] > 128:
                nearest.append((x + 0.5, y + 0.5))
    if len(nearest) < 8:
        raise ValueError(f"No rendered landmark near ({cx:.2f}, {cy:.2f})")
    return [sum(axis) / len(nearest) for axis in zip(*nearest)]


def measure_frame(path, width, height, reference):
    with path.open("rb") as file:
        header = file.read(24)
    if header[:8] != b"\x89PNG\r\n\x1a\n" or struct.unpack(">2I", header[16:24]) != (width, height):
        raise ValueError(f"Unexpected PNG dimensions in {path}")
    pixels = subprocess.check_output(
        ["ffmpeg", "-v", "error", "-i", str(path), "-frames:v", "1",
         "-pix_fmt", "gray", "-f", "rawvideo", "pipe:1"]
    )
    if len(pixels) != width * height:
        raise ValueError(f"Unexpected image size in {path}")
    errors = []
    for x, y in reference:
        target = (x * width, y * height)
        errors.append(math.dist(centroid(pixels, width, height, target), target))
    return max(errors)


def run(root):
    results = {}
    imported = json.loads((root / "camera_import_results.json").read_text())
    for name, result in imported.items():
        data = json.loads((root / "fixture" / f"{name}.json").read_text())
        first = data["package"]["timeline"]["start_frame"]
        end = data["package"]["timeline"]["end_frame_exclusive"]
        images = {int(path.stem): path for path in (root / "renders" / name).glob("*.png")}
        if set(images) != set(range(first, end)):
            raise ValueError(f"{name} has rendered frames {sorted(images)}. Expected {first}–{end - 1}.")
        width, height = result["raster"]
        errors = {frame: measure_frame(images[frame], width, height, data["reference"][frame - first])
                  for frame in sorted(images)}
        results[name] = dict(frames=len(errors), raster=[width, height], peak_px=max(errors.values()),
                             frame_errors_px=errors)
    (root / "camera_render_results.json").write_text(json.dumps(results, indent=2) + "\n")
    for name, result in results.items():
        if result["peak_px"] > 0.5:
            raise ValueError(f"{name} exceeded 0.5 px: {result['peak_px']:.3f}")


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve())
