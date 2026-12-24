#!/usr/bin/env python3
"""Erasing part of a drawn mask with the brush: the erased spot goes back to how it was, and it survives saving.

usage: test_erase.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401

import cairo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import local  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.makedirs(tmp + "/photos")
shutil.copy(sys.argv[2], tmp + "/photos/a.jpg")
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)
imgid = eng.call("list_images").result(30).json[0]["imgid"]


def look(stack):
    res = eng.call("preview", imgid=imgid, size=300, stack=stack).result(120)
    assert not res.is_error, res.text
    with open(tmp + "/x.png", "wb") as f:
        f.write(res.image_bytes)
    s = cairo.ImageSurface.create_from_png(tmp + "/x.png")
    data, stride, w, h = bytes(s.get_data()), s.get_stride(), s.get_width(), s.get_height()
    return lambda x, y: data[int(y * h) * stride + int(x * w) * 4 + 1]


plain = look([])
a = local.Adjustment(1, local.default_shape("ellipse"), values={"exposure.exposure": 2.0})
a.shape.update(radius=[0.4, 0.4], border=0.01)
lit = look(local.stack([a]))
brush = a.eraser().shape
brush.update(size=0.1, hardness=1.0)
local.begin_stroke(brush)
brush["points"] += [[0.5, 0.5], [0.52, 0.5]]
assert a.eraser() is a.eraser() and a.eraser().kind == "brush"
holed = look(local.stack([a]))
assert lit(0.5, 0.5) > plain(0.5, 0.5) + 30, "the mask lifts the middle"
assert abs(holed(0.5, 0.5) - plain(0.5, 0.5)) < 8, (holed(0.5, 0.5), plain(0.5, 0.5))
assert abs(holed(0.3, 0.5) - lit(0.3, 0.5)) < 8, "the rest of the mask stays"

res = eng.call("commit_edit", imgid=imgid, stack=local.stack([a])).result(120)
assert not res.is_error, res.text
(back,) = local.from_history(eng.call("get_history", imgid=imgid).result(30).json)
assert back.kind == "ellipse" and back.erase and len(local.strokes(back.erase)) == 1, back.erase
again = look(local.stack([back]))
assert abs(again(0.5, 0.5) - holed(0.5, 0.5)) < 8 and abs(again(0.3, 0.5) - holed(0.3, 0.5)) < 8
eng.close()
shutil.rmtree(tmp, ignore_errors=True)
print("erase ok")
