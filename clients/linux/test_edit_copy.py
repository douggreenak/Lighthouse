#!/usr/bin/env python3
"""Edit in another app: a TIFF that looks like the edited photo joins the library, and when the other program
saves over it, its thumbnail follows (engine only).

usage: test_edit_copy.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile
import time
import tmpclean  # noqa: F401

import cairo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import develop  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.makedirs(tmp + "/photos")
shutil.copy(sys.argv[2], tmp + "/photos/a.jpg")
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)
imgid = eng.call("list_images").result(30).json[0]["imgid"]


def call(tool, **args):
    res = eng.call(tool, **args).result(120)
    assert not res.is_error, res.text
    return res


def mean(image_id):
    path = tmp + "/t.png"
    with open(path, "wb") as f:
        f.write(call("thumbnail", imgid=image_id, size=256).image_bytes)
    s = cairo.ImageSurface.create_from_png(path)
    data = bytes(s.get_data())
    return sum(data[1::4]) / (len(data) // 4)


plain = mean(imgid)
values = develop.neutral_values()
values["exposure.exposure"] = 1.0
call("commit_edit", imgid=imgid, stack=develop.stack_for(values, ()))
edited = mean(imgid)
assert edited > plain + 10, (plain, edited)

copy = call("edit_copy", imgid=imgid).json
assert copy["path"] == tmp + "/photos/a-edit.tif" and os.path.getsize(copy["path"]) > 1_000_000, copy
assert len(call("list_images").json) == 2
assert abs(mean(copy["imgid"]) - edited) < 6, "the copy looks like the edited photo, once: %s %s" % (mean(copy["imgid"]), edited)
assert call("edit_copy", imgid=imgid).json["path"].endswith("a-edit-2.tif")

# the other program saves a black picture over the copy
black = cairo.ImageSurface(cairo.FORMAT_RGB24, 600, 400)
c = cairo.Context(black)
c.set_source_rgb(0, 0, 0)
c.paint()
black.write_to_png(tmp + "/black.png")
call("export_images", input={"path": tmp + "/black.png"}, out_path=tmp + "/black.tif", format="tiff")
time.sleep(1.1)
shutil.copy(tmp + "/black.tif", copy["path"])
os.utime(copy["path"])
now = mean(copy["imgid"])
assert now < 10, "the thumbnail still shows the old file: %s" % now
eng.close()
shutil.rmtree(tmp, ignore_errors=True)
print("edit copy ok")
