#!/usr/bin/env python3
"""The dust view: a dark speck in a smooth picture shows as white on black, and nothing is edited.

usage: test_dust.py ENGINE_BINARY IMAGE
"""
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
sky = cairo.ImageSurface(cairo.FORMAT_RGB24, 1200, 800)
ctx = cairo.Context(sky)
ctx.set_source_rgb(0.5, 0.6, 0.8)
ctx.paint()
ctx.set_source_rgb(0.2, 0.2, 0.3)
ctx.arc(600, 400, 6, 0, 6.3)
ctx.fill()
sky.write_to_png(tmp + "/photos/sky.png")

eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)
imgid = eng.call("list_images").result(30).json[0]["imgid"]


def look(**more):
    res = eng.call("preview", imgid=imgid, size=600, **more).result(120)
    assert not res.is_error, res.text
    with open(tmp + "/x.png", "wb") as f:
        f.write(res.image_bytes)
    s = cairo.ImageSurface.create_from_png(tmp + "/x.png")
    data, stride = bytes(s.get_data()), s.get_stride()
    return lambda x, y: data[y * stride + x * 4 + 1]


dust = look(show_dust=True)
assert dust(300, 200) > 120, dust(300, 200)
assert dust(100, 100) < 20 and dust(500, 300) < 20
assert look()(100, 100) > 80, "the normal preview comes back"
eng.close()
shutil.rmtree(tmp, ignore_errors=True)
print("dust ok")
