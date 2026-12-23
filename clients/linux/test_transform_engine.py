#!/usr/bin/env python3
"""Turning and mirroring photos, with a crop that has to follow.

usage: test_transform_engine.py ENGINE_BINARY IMAGE
"""
import io
import os
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, GLib  # noqa: E402

from lighthouse_gtk.engine import Engine  # noqa: E402

COLORS = {"red": (220, 30, 30), "green": (30, 200, 30), "blue": (30, 30, 220), "white": (235, 235, 235)}


def quadrants():
    """A 120 x 80 picture with a color in each corner: red green / blue white."""
    w, h = 120, 80
    rows = bytearray()
    for y in range(h):
        for x in range(w):
            top, left = y < h / 2, x < w / 2
            rows += bytes(COLORS["red" if top and left else "green" if top else "blue" if left else "white"])
    return GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(bytes(rows)), GdkPixbuf.Colorspace.RGB, False, 8, w, h, w * 3)


tmp = tempfile.mkdtemp()
os.mkdir(tmp + "/p")
quadrants().savev(tmp + "/p/q.png", "png", [], [])
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp + "/p").result(60)
imgid = eng.call("list_images").result(30).json[0]["imgid"]


def corners():
    r = eng.call("preview", imgid=imgid, size=120, format="png").result(60)
    loader = GdkPixbuf.PixbufLoader()
    loader.write(r.image_bytes)
    loader.close()
    pb = loader.get_pixbuf()
    data, n, stride = pb.get_pixels(), pb.get_n_channels(), pb.get_rowstride()

    def name(x, y):
        o = y * stride + x * n
        px = data[o:o + 3]
        return min(COLORS, key=lambda c: sum((a - b) ** 2 for a, b in zip(px, COLORS[c])))

    w, h = pb.get_width(), pb.get_height()
    return (w > h, [name(3, 3), name(w - 4, 3), name(3, h - 4), name(w - 4, h - 4)])


def do(op):
    r = eng.call("transform_images", imgids=[imgid], op=op).result(60)
    assert not r.is_error and r.json["changed"] == [imgid], r.text
    return corners()


start = (True, ["red", "green", "blue", "white"])
assert corners() == start, corners()
assert do("rotate_right") == (False, ["blue", "red", "white", "green"]), corners()
assert do("rotate_left") == start, corners()
assert do("rotate_left") == (False, ["green", "white", "red", "blue"]), corners()
# mirrored as shown, also while the photo lies on its side
assert do("flip_horizontal") == (False, ["white", "green", "blue", "red"]), corners()
assert do("flip_horizontal") == (False, ["green", "white", "red", "blue"]), corners()
assert do("flip_vertical") == (False, ["red", "blue", "green", "white"]), corners()
assert do("flip_vertical") == (False, ["green", "white", "red", "blue"]), corners()
assert do("rotate_right") == start, corners()

# the left half is kept; after a quarter turn clockwise that is the top half
eng.call("commit_edit", imgid=imgid, stack=[{"operation": "crop", "params": {"cx": 0.0, "cy": 0.0, "cw": 0.5, "ch": 1.0}}]).result(60)
assert corners() == (False, ["red", "red", "blue", "blue"]), corners()
assert do("rotate_right") == (True, ["blue", "red", "blue", "red"]), corners()
assert do("flip_horizontal") == (True, ["red", "blue", "red", "blue"]), corners()
assert do("rotate_left") == (False, ["blue", "blue", "red", "red"]), corners()
assert eng.call("transform_images", imgids=[imgid], op="sideways").result(30).is_error
eng.close()
print("transform ok")
