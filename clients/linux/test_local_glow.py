#!/usr/bin/env python3
"""Glow inside a mask changes what is under it and leaves the rest. usage: test_local_glow.py ENGINE_BINARY IMAGE"""
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401

import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import local  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
shutil.copy(sys.argv[2], tmp + "/a.jpg")
eng = Engine(tmp + "/cfg", sys.argv[1])


def call(tool, **args):
    res = eng.call(tool, **args).result(120)
    assert not res.is_error, res.text
    return res


call("import_images", paths=[tmp + "/a.jpg"])
imgid = call("list_images").json[0]["imgid"]


def halves(stack):
    """Mean difference from the unedited picture in its top and bottom quarters."""
    out = []
    for st in ([], stack):
        loader = GdkPixbuf.PixbufLoader()
        loader.write(call("preview", imgid=imgid, stack=st, size=400).image_bytes)
        loader.close()
        out.append(loader.get_pixbuf())
    a, b = out[0].get_pixels(), out[1].get_pixels()
    stride, h = out[0].get_rowstride(), out[0].get_height()
    band = lambda y0, y1: sum(abs(x - y) for x, y in zip(a[y0 * stride:y1 * stride], b[y0 * stride:y1 * stride])) / ((y1 - y0) * stride)
    return band(0, h // 4), band(h * 3 // 4, h - 1)


adj = local.new_adjustment([], "gradient")
adj.set("soften.amount", 80.0)
top, bottom = halves(adj.entries())
assert max(top, bottom) > 1.0 and min(top, bottom) < max(top, bottom) / 3, (top, bottom)
eng.close()
shutil.rmtree(tmp, ignore_errors=True)
print("local glow ok")
