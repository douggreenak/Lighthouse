#!/usr/bin/env python3
"""Auto level: a tilted horizon and upright are found, turning by the answer straightens them, and a picture
without lines says so.

usage: test_level.py ENGINE_BINARY IMAGE
"""
import math
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401

import cairo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.develop import stack_for  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.makedirs(tmp + "/photos")


def picture(name, tilt):
    s = cairo.ImageSurface(cairo.FORMAT_RGB24, 1500, 1000)
    c = cairo.Context(s)
    c.set_source_rgb(0.55, 0.65, 0.8)
    c.paint()
    if tilt is not None:
        c.translate(750, 500)
        c.rotate(math.radians(tilt))          # positive turns the right end down
        c.set_source_rgb(0.15, 0.25, 0.1)
        c.rectangle(-1200, 60, 2400, 900)
        c.fill()
        c.rectangle(-300, -250, 80, 320)      # a post standing on the ground
        c.fill()
    s.write_to_png(tmp + "/photos/" + name)


picture("down.png", 3.0)
picture("up.png", -5.0)
picture("plain.png", None)
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)
ids = {os.path.basename(i["path"]): i["imgid"] for i in eng.call("list_images").result(30).json}


def level(name, stack=()):
    res = eng.call("detect_level", imgid=ids[name], stack=list(stack)).result(120)
    assert not res.is_error, res.text
    return res.json


for name, tilt in (("down.png", 3.0), ("up.png", -5.0)):
    found = level(name)
    assert found["found"] and abs(found["tilt"] - tilt) < 0.4, (name, found)
    turned = level(name, stack_for({"ashift.rotation": found["tilt"]}, set()))
    assert turned["found"] and abs(turned["tilt"]) < 0.5, (name, "after turning", turned)
assert not level("plain.png")["found"]
eng.close()
shutil.rmtree(tmp, ignore_errors=True)
print("level ok")
