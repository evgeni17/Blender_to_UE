"""Measure the 4.1 chart, excluding the different backgrounds from RGB metrics."""
import json
import math
from pathlib import Path
import sys

from PIL import Image, ImageChops, ImageStat


def stats(delta, mask):
    hist = delta.histogram(mask)
    count = sum(hist)
    peak = max(i for i, n in enumerate(hist) if n)
    total = 0
    for p95, n in enumerate(hist):
        total += n
        if total >= count * .95:
            break
    return dict(pixels=count, within_3=sum(hist[:4]), fraction=sum(hist[:4]) / count, p95=p95, max=peak)


def compare_color(chart, ref, render):
    assert ref.size == render.size == tuple(chart["settings"]["size"])
    # Both PNGs use 8-bit sRGB. Score the worst RGB channel of each pixel.
    r, g, b = ImageChops.difference(ref, render).split()
    delta = ImageChops.lighter(r, ImageChops.lighter(g, b))
    masks = {key: Image.new("L", ref.size) for key in ("interior", "rim", "ramp", "diagonal", "triangles")}
    for patch in chart["patches"]:
        x, y, right, bottom = patch["rect"]
        inner = x + 2, y + 2, right - 2, bottom - 2
        masks["interior"].paste(255, inner)
        masks["rim"].paste(255, tuple(patch["rect"]))
        masks["rim"].paste(0, inner)
    masks["ramp"].paste(255, tuple(chart["ramp"]))
    x, y, right, bottom = chart["split"]
    masks["triangles"].paste(255, (x, y, right, bottom))
    w, h = right - x, bottom - y
    for j in range(y, bottom):
        for i in range(x, right):
            distance = abs((i + .5 - x) * h + (j + .5 - bottom) * w) / math.hypot(w, h)
            if distance <= 2:
                masks["diagonal"].putpixel((i, j), 255)
                masks["triangles"].putpixel((i, j), 0)
    return {name: stats(delta, mask) for name, mask in masks.items()}


def angle(a, b):
    dot = sum(x*y for x, y in zip(a, b)) / (math.hypot(*a) * math.hypot(*b))
    return math.degrees(math.acos(max(-1, min(1, dot))))


def keyed(triangles):
    # Match by geometry, not by triangle order, vertex ID or winding.
    lookup = {}
    for tri in triangles:
        pairs = {tuple(round(x, 3) for x in c["point"]): c["normal"] for c in tri}
        key = tuple(sorted(pairs))
        assert len(pairs) == 3 and key not in lookup
        lookup[key] = pairs
    return lookup


def compare_normals(root):
    sources = json.loads((root / "source_normals.json").read_text())
    sources.update(json.loads((root / "ue_normals.json").read_text()))
    ref = keyed(sources["Blender"])
    a, b = ref
    shared = sorted(set(a) & set(b))
    assert len(shared) == 2
    result = {}
    for name in ("Blender", "USD", "SOURCE_MODEL", "RENDER_DATA"):
        actual = keyed(sources[name])
        errors = [angle(ref[t][p], actual[t][p]) for t in ref for p in t]
        crease = [angle(actual[a][p], actual[b][p]) for p in shared]
        result[name] = dict(corner_errors_deg=[round(v, 6) for v in errors],
                            split_deg=[round(v, 6) for v in crease], max_error_deg=round(max(errors), 6))
    return result


def compare_light(root, rect):
    x, y, right, bottom = rect
    size = (right - x, bottom - y)
    proof = Image.new("RGB", (size[0] * 2 + 8, size[1]), "#181818")
    result = {}
    for index, axis in enumerate(("X", "Y")):
        tile = Image.open(root / "renders" / f"Light{axis}_0000.png").convert("RGB").crop(rect)
        proof.paste(tile, (index * (size[0] + 8), 0))
        gray = tile.convert("L")
        upper = ImageStat.Stat(gray.crop((40, 40, 100, 100))).mean[0]
        lower = ImageStat.Stat(gray.crop((size[0]-100, size[1]-100, size[0]-40, size[1]-40))).mean[0]
        result[axis] = dict(upper_left=round(upper, 2), lower_right=round(lower, 2))
    proof.save(root / "light_split.png")
    return result


if __name__ == "__main__":
    root = Path(sys.argv[1])
    source = Path(sys.argv[2])
    chart = json.loads((source / "chart.json").read_text())
    ref = Image.open(source / "flat.png").convert("RGB")
    rendered = Image.open(root / "renders/Vertex_0000.png").convert("RGB")
    color = compare_color(chart, ref, rendered)
    normals = compare_normals(root)
    light = compare_light(root, chart["split"])
    result = dict(srgb_8bit=color, normals=normals, light_gray_8bit=light)
    (root / "comparison.json").write_text(json.dumps(result, indent=2) + "\n")
    assert color["interior"]["fraction"] >= .95, color
    assert all(v["max_error_deg"] <= 1 for v in normals.values()), normals
    assert min(normals["RENDER_DATA"]["split_deg"]) > 48, normals
    assert light["X"]["lower_right"] > light["X"]["upper_left"] + 20, light
    assert light["Y"]["upper_left"] > light["Y"]["lower_right"] + 20, light
    print("PASS Flat color, split corner normals and directional light")
