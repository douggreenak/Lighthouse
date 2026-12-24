#!/usr/bin/env python3
"""Before: no edits, but the crop and rotation kept, and the photo's own history untouched (engine only).

usage: test_before_view.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import struct
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402


def size(png):
    return struct.unpack(">II", png[16:24])


tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.makedirs(tmp + "/photos")
shutil.copy(sys.argv[2], tmp + "/photos/a" + os.path.splitext(sys.argv[2])[1])
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)
imgid = eng.call("list_images").result(30).json[0]["imgid"]


def render(**kw):
    res = eng.call("render", input={"imgid": imgid}, width=600, height=600, **kw).result(120)
    assert not res.is_error, res.text
    return res.image_bytes


plain = render()
res = eng.call("render", input={"imgid": imgid}, width=64, height=64, commit=True, stack=[
    {"operation": "crop", "params": {"cx": 0.0, "cy": 0.0, "cw": 0.5, "ch": 1.0}},
    {"operation": "exposure", "params": {"exposure": 2.0}}]).result(120)
assert not res.is_error, res.text
history = eng.call("get_history", imgid=imgid).result(30).text
edited = render()
before = render(unedited=True)
assert size(before) == size(edited) != size(plain), (size(before), size(edited), size(plain))
assert before != edited, "the exposure lift must be gone"
assert eng.call("get_history", imgid=imgid).result(30).text == history, "the photo's edits must be left alone"
assert len(eng.call("list_images").result(30).json) == 1, "no scratch copy left behind"
eng.close()
shutil.rmtree(tmp, ignore_errors=True)
print("before view ok")
