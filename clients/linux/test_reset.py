#!/usr/bin/env python3
"""Reset puts a photo back exactly as imported, and the snapshot it returns brings every edit back: sliders, curve,
crop, mask and saved state.

usage: test_reset.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import develop, local  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

binary, image = sys.argv[1:3]
tmp = tempfile.mkdtemp()
shutil.copy(image, tmp + "/a.jpg")
eng = Engine(tmp + "/cfg", binary)


def call(tool, **args):
    r = eng.call(tool, **args).result(120)
    assert not r.is_error, (tool, r.text)
    return r


call("import_images", folder=tmp)
i = call("list_images").json[0]["imgid"]
call("commit_edit", imgid=i, stack=[])


def look():
    return call("preview", imgid=i, size=400, format="png", stack=[]).image_bytes


def history():
    return call("get_history", imgid=i).json


plain = look()
values = develop.neutral_values()
values.update({"exposure.exposure": 1.0, "colorbalancergb.contrast": 30.0, "crop.cw": 80.0})
a = local.Adjustment(1, local.default_shape("ellipse"), values={"shadhi.shadows": 60.0})
call("commit_edit", imgid=i, stack=develop.stack_for(values, ()) + local.stack([a]))
edited, before = look(), history()
assert edited != plain

snap = call("reset_history", imgid=i).json
assert look() == plain, "a reset photo looks as imported"
assert not [h for h in history() if h.get("multi_priority")], history()

call("reset_history", imgid=i, snapshot=snap["snapshot"], history_end=snap["history_end"])
assert look() == edited, "the edits are back exactly"
assert history() == before, (history(), before)

# twice over, and a photo with nothing to reset
snap = call("reset_history", imgid=i).json
empty = call("reset_history", imgid=i).json
call("reset_history", imgid=i, snapshot=empty["snapshot"], history_end=empty["history_end"])
assert look() == plain
call("reset_history", imgid=i, snapshot=snap["snapshot"], history_end=snap["history_end"])
assert look() == edited

# a snapshot that does not exist must not destroy anything
r = eng.call("reset_history", imgid=i, snapshot=999, history_end=3).result(120)
assert r.is_error and look() == edited, r.text
eng.close()
shutil.rmtree(tmp)
print("reset ok")
