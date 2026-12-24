#!/usr/bin/env python3
"""Luminance and color range masks, subtract and intersect, checked on the pixels (engine only).

usage: test_range_masks.py ENGINE_BINARY
"""
import io
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401

import cairo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402

tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.makedirs(tmp + "/photos")
# six blocks: black, gray, white on top; red, green, blue below
W, H = 600, 400
COLORS = [(0.08,) * 3, (0.45,) * 3, (0.92,) * 3, (0.8, 0.1, 0.1), (0.1, 0.65, 0.1), (0.1, 0.15, 0.8)]
surface = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H)
c = cairo.Context(surface)
for i, rgb in enumerate(COLORS):
    c.set_source_rgb(*rgb)
    c.rectangle(200 * (i % 3), 200 * (i // 3), 200, 200)
    c.fill()
surface.write_to_png(tmp + "/photos/blocks.png")

eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)
imgid = eng.call("list_images").result(30).json[0]["imgid"]


def blocks(stack):
    res = eng.call("preview", imgid=imgid, size=600, stack=stack).result(120)
    assert not res.is_error, res.text
    data = res.image_bytes
    if data[:4] != b"\x89PNG":
        import gi
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf
        loader = GdkPixbuf.PixbufLoader()
        loader.write(data)
        loader.close()
        _ok, data = loader.get_pixbuf().save_to_bufferv("png", [], [])
    img = cairo.ImageSurface.create_from_png(io.BytesIO(bytes(data)))
    buf, stride, w, h = img.get_data(), img.get_stride(), img.get_width(), img.get_height()
    out = []
    for i in range(6):
        x, y = w * (2 * (i % 3) + 1) // 6, h * (2 * (i // 3) + 1) // 4
        b, g, r = buf[y * stride + 4 * x: y * stride + 4 * x + 3]
        out.append((r, g, b))
    return out


def changed(shapes, op="exposure", params=None, invert=False):
    """Which blocks an adjustment behind this mask alters."""
    entry = {"operation": op, "multi_priority": 1, "create": True, "params": params or {"exposure": -2.0},
             "mask": {"shapes": shapes, "invert": invert}}
    now = blocks([entry])
    return "".join("x" if sum(abs(a - b) for a, b in zip(p, q)) > 8 else "." for p, q in zip(plain, now))


plain = blocks([])
bright = {"type": "luminance", "range": [0.7, 1.0], "feather": 0.05}
dark = {"type": "luminance", "range": [0.0, 0.25], "feather": 0.05}
red = {"type": "color", "hue": 0, "width": 50}
green = {"type": "color", "hue": 120, "width": 50}
top = {"type": "gradient", "anchor": [0.5, 0.5], "rotation": 0, "compression": 0.01}
results = {
    "bright": changed([bright]),
    "dark": changed([dark]),
    "red": changed([red]),
    "green": changed([green]),
    "top": changed([top]),
    "red and green": changed([red, green]),
    "top and bright": changed([top, dict(bright, op="intersect")]),
    "top less bright": changed([top, dict(bright, op="subtract")]),
}
for name, got in results.items():
    print("%-16s %s" % (name, got))
assert results["bright"][:3] == "..x" and results["dark"][0] == "x" and results["dark"][1:3] == "..", results
assert results["red"] == "...x..", results
assert results["green"] == "....x.", results
assert results["red and green"] == "...xx.", results
assert results["top"] == "xxx...", results
assert results["top and bright"] == "..x...", results
assert results["top less bright"][:3] == "xx.", results

# the mask reads back as it was given
entry = {"operation": "exposure", "multi_priority": 1, "create": True, "params": {"exposure": -1.0},
         "mask": {"shapes": [top, dict(bright, op="intersect"), dict(red, op="subtract")]}}
res = eng.call("render", input={"imgid": imgid}, width=64, height=64, stack=[entry]).result(120)
assert not res.is_error, res.text
history = eng.call("get_history", imgid=imgid).result(30).json
mask = [h for h in history if h.get("mask")][-1]["mask"]
got = [(s["type"], s.get("op", "add")) for s in mask["shapes"]]
assert got == [("gradient", "add"), ("luminance", "intersect"), ("color", "subtract")], got
assert [round(v, 3) for v in mask["shapes"][1]["range"]] == [0.7, 1.0]
assert round(mask["shapes"][2]["hue"]) == 0 and round(mask["shapes"][2]["width"]) == 50
eng.close()
shutil.rmtree(tmp, ignore_errors=True)
print("range masks ok")
