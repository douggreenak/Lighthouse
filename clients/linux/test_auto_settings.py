#!/usr/bin/env python3
"""Auto: it must not put a vignette-like ring on a sky, and working it out must leave the photo's edits and the library
as they were (needs a display for GdkPixbuf-free rendering checks and an engine).

usage: test_auto_settings.py ENGINE_BINARY IMAGE
"""
import os
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, GLib  # noqa: E402

from lighthouse_gtk import develop  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

binary = sys.argv[1]
tmp = tempfile.mkdtemp()
W, H = 900, 600


def sky(name, top, bottom):
    """A smooth sky, darker toward the corners the way a lens makes it."""
    data = bytearray()
    for y in range(H):
        for x in range(W):
            r2 = ((x - W / 2) ** 2 + (y - H / 2) ** 2) / ((W / 2) ** 2 + (H / 2) ** 2)
            fall = 1.0 - 0.1 * r2
            data += bytes(int((a + (b - a) * y / H) * fall) for a, b in zip(top, bottom))
    buf = GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(bytes(data)), GdkPixbuf.Colorspace.RGB, False, 8, W, H, W * 3)
    buf.savev(os.path.join(tmp, name), "jpeg", ["quality"], ["95"])


def corners(png):
    """Brightness of the upper corners against the middle of the top edge."""
    loader = GdkPixbuf.PixbufLoader()
    loader.write(png)
    loader.close()
    p = loader.get_pixbuf()
    px, stride, n = p.get_pixels(), p.get_rowstride(), p.get_n_channels()

    def mean(x0, x1):
        vals = [px[y * stride + x * n + c] for y in range(0, p.get_height() // 8, 2)
                for x in range(int(x0 * p.get_width()), int(x1 * p.get_width()), 2) for c in range(3)]
        return sum(vals) / len(vals)
    return (mean(0, 0.12) + mean(0.88, 1)) / 2 / mean(0.44, 0.56)


sky("sky_mid.jpg", (60, 90, 140), (160, 165, 170))
sky("sky_dusk.jpg", (30, 45, 80), (110, 105, 110))
sky("sky_bright.jpg", (120, 160, 220), (225, 232, 240))
eng = Engine(tmp + "/cfg", binary)
eng.call("import_images", folder=tmp).result(120)


def listed():
    return sorted((i["imgid"], i["path"], i.get("edited", False)) for i in eng.call("list_images").result(60).json)


def history(imgid):
    return eng.call("get_history", imgid=imgid).result(60).json


before_list = listed()
assert len(before_list) == 3
for imgid, path, _ in before_list:
    name = os.path.basename(path)
    base = corners(eng.call("render", input={"imgid": imgid}, width=480, height=480).result(120).image_bytes)
    first = eng.call("auto_settings", imgid=imgid).result(120).json
    values = develop.neutral_values()
    for key, v in first["values"].items():
        values[key] = v
    assert abs(values.get("exposure.black", 0)) <= 20 and abs(values.get("colorbalancergb.contrast", 0)) <= 15, (name, first)
    assert abs(values.get("exposure.exposure", 0)) <= 0.45, (name, "a sky is meant to be as bright as it is", first)
    stack = develop.stack_for(values)
    if stack:
        eng.call("commit_edit", imgid=imgid, stack=stack).result(120)
    after = corners(eng.call("render", input={"imgid": imgid}, width=480, height=480).result(120).image_bytes)
    assert after > base * 0.95, (name, "corners darkened", base, after, first)

    # asking again, now that the photo is edited, gives the same answer and leaves the edit alone
    saved = history(imgid)
    again = eng.call("auto_settings", imgid=imgid).result(120).json
    assert again == first, (name, first, again)
    assert history(imgid) == saved, (name, "auto changed the photo's history")
    print("  %s %s corners %.3f -> %.3f" % (name, first["values"], base, after))

assert [(i, p) for i, p, _ in listed()] == [(i, p) for i, p, _ in before_list], "a scratch copy was left in the library"
eng.close()
print("auto settings ok")
