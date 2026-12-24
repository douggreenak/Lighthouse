#!/usr/bin/env python3
"""Red eye: the glow under the click goes dark and gray, the skin around it stays.

usage: test_eye.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401

import cairo
import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import local  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
surface = cairo.ImageSurface(cairo.FORMAT_RGB24, 600, 400)
cr = cairo.Context(surface)
cr.set_source_rgb(0.80, 0.62, 0.50)      # skin
cr.paint()
cr.set_source_rgb(0.85, 0.08, 0.10)      # a red pupil
cr.arc(300, 200, 18, 0, 6.3)
cr.fill()
surface.write_to_png(tmp + "/eye.png")
eng = Engine(tmp + "/cfg", sys.argv[1])


def call(tool, **args):
    res = eng.call(tool, **args).result(120)
    assert not res.is_error, res.text
    return res


call("import_images", paths=[tmp + "/eye.png"])
imgid = call("list_images").json[0]["imgid"]


def pixels(stack):
    data = call("preview", imgid=imgid, stack=stack, size=600).image_bytes
    loader = GdkPixbuf.PixbufLoader()
    loader.write(data)
    loader.close()
    shot = loader.get_pixbuf()
    raw, stride, n = shot.get_pixels(), shot.get_rowstride(), shot.get_n_channels()
    at = lambda x, y: tuple(raw[y * stride + x * n + c] / 255 for c in range(3))
    w, h = shot.get_width(), shot.get_height()
    return at(w // 2, h // 2), at(w // 2 + int(w * 0.047), h // 2), at(w // 8, h // 8)


pupil, ring, skin = pixels([])
a = local.new_adjustment([], "ellipse", local.eye_shape(0.5, 0.5, 0.07))
local.fix_eye(a, *pupil)
assert a.refine and (a.refine["hue"] < 20 or a.refine["hue"] > 340), a.refine
fixed, ring_after, skin_after = pixels(a.entries())
assert max(fixed) < 0.45 and max(fixed) - min(fixed) < 0.1, (pupil, fixed)
assert max(abs(x - y) for x, y in zip(skin, skin_after)) < 0.03, (skin, skin_after)
assert max(abs(x - y) for x, y in zip(ring, ring_after)) < 0.08, (ring, ring_after)
eng.close()
shutil.rmtree(tmp, ignore_errors=True)
print("eye ok")
