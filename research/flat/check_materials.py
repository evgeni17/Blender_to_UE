"""Probe the material and alpha outputs in 8-bit MRQ PNGs over black."""
import json
from pathlib import Path
import sys
from PIL import Image

from verify import srgb


def check(root):
    results = {}
    for vertex in (True, False):
        for translucent in (False, True):
            name = ("Vertex" if vertex else "Constant") + ("_Alpha" if translucent else "")
            path, = (root / "renders").glob(name + "_[0-9]*.png")
            image = Image.open(path).convert("RGB")
            assert image.size == (1280, 800)
            assert image.getpixel((0, 0)) == (0, 0, 0)
            samples = {}
            for label, point, rgba in [
                ("orange", (1180, 720), (1, .2, 0, 1)),
                ("cyan", (1020, 550), (0, .5, 1, .4)),
                ("ramp_midpoint", (492, 700), (.5, .5, .5, 1)),
            ]:
                if not vertex:
                    rgba = (.2, .5, .8, .4)
                alpha = rgba[3] if translucent else 1
                expected = [srgb(x * alpha) for x in rgba[:3]]
                actual = image.getpixel(point)
                error = max(abs(a - b) for a, b in zip(expected, actual))
                assert error <= 2, (name, label, actual, expected)
                samples[label] = dict(expected=expected, actual=actual, max_error=error)
            results[name] = samples
    (root / "materials.json").write_text(json.dumps(results, indent=2) + "\n")
    print("PASS four Unlit variants and 12 color probes")


if __name__ == "__main__":
    check(Path(sys.argv[1]))
