#!/usr/bin/env python3
"""A blurred copy scores below the sharp original. usage: test_sharpness.py ENGINE_BINARY IMAGE"""
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401

import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402

tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
shutil.copy(sys.argv[2], tmp + "/sharp.jpg")
full = GdkPixbuf.Pixbuf.new_from_file(sys.argv[2])
w, h = full.get_width(), full.get_height()
small = full.scale_simple(w // 6, h // 6, GdkPixbuf.InterpType.BILINEAR)
small.scale_simple(w, h, GdkPixbuf.InterpType.BILINEAR).savev(tmp + "/soft.jpg", "jpeg", ["quality"], ["92"])
eng = Engine(tmp + "/cfg", sys.argv[1])


def call(tool, **args):
    res = eng.call(tool, **args).result(120)
    assert not res.is_error, res.text
    return res


call("import_images", paths=[tmp + "/soft.jpg", tmp + "/sharp.jpg"])
ids = {os.path.basename(i["path"]): i["imgid"] for i in call("list_images").json}
scores = {r["imgid"]: r["sharpness"] for r in call("score_sharpness", imgids=list(ids.values())).json}
assert scores[ids["sharp.jpg"]] > 2 * scores[ids["soft.jpg"]] > 0, (scores, ids)
assert call("score_sharpness", imgids=[99999]).json[0]["sharpness"] == -1
eng.close()
shutil.rmtree(tmp, ignore_errors=True)
print("sharpness ok")
