"""Measure the Blender reference against linear input encoded to sRGB."""
import json
from pathlib import Path
import sys

from PIL import Image


def srgb(value):
    encoded = 12.92 * value if value <= 0.0031308 else 1.055 * value ** (1 / 2.4) - 0.055
    return round(255 * encoded)


def measure(image, rect, linear):
    x, y, right, bottom = rect
    bounds = (x + 2, y + 2, right - 2, bottom - 2)
    extrema = image.crop(bounds).getextrema()
    return max(abs(limit - srgb(value)) for channel, value in zip(extrema, linear)
               for limit in channel)


def main(root):
    chart = json.loads((root / "chart.json").read_text())
    image = Image.open(root / "flat.png")
    assert image.mode == "RGB" and list(image.size) == chart["settings"]["size"]
    assert len(chart["patches"]) == 34
    patches = {p["name"]: measure(image, p["rect"], p["linear_rgba"]) for p in chart["patches"]}
    left, top, right, bottom = chart["ramp"]
    ramp = [image.getpixel((x, (top + bottom) // 2)) for x in range(left, right)]
    assert all(r == g == b for r, g, b in ramp)
    assert all(a <= b for a, b in zip(ramp, ramp[1:]))
    gradient = max(abs(rgb[0] - srgb((i + 0.5) / len(ramp))) for i, rgb in enumerate(ramp))
    left, top, right, bottom = chart["split"]
    triangles = chart["triangles"]
    assert [t["material"] for t in triangles] == ["A", "B"]
    assert abs(triangles[1]["rgba"][3] - 0.4) < 1e-6
    split = [measure(image, rect, t["rgba"]) for t, rect in zip(triangles, [
        (right - 100, bottom - 90, right, bottom), (left, top, left + 100, top + 90)])]
    result = dict(patch_max_8bit=max(patches.values()), ramp_max_8bit=gradient,
                  split_max_8bit=split, angle_deg=chart["angle_deg"], patch_count=len(patches))
    print(result)
    assert max(*patches.values(), gradient, *split) <= 1, result
    (root / "measurements.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
