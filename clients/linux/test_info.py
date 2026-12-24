#!/usr/bin/env python3
"""Title, caption, creator, copyright and keywords: set, read back, shared between photos, exported (engine only).

usage: test_info.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402

tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.makedirs(tmp + "/photos")
for name in ("a.jpg", "b.jpg"):
    shutil.copy(sys.argv[2], tmp + "/photos/" + name)
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)
a, b = [i["imgid"] for i in eng.call("list_images").result(30).json]


def info(*ids):
    return eng.call("get_info", imgids=list(ids)).result(30).json


eng.call("set_info", imgids=[a, b], creator="A. Person", copyright="(c) 2026").result(30)
eng.call("set_info", imgids=[a], title="Peak", caption="From the air").result(30)
eng.call("tag_images", imgids=[a, b], tags=["mountain"]).result(30)
eng.call("tag_images", imgids=[a], tags=["Places|Oregon", "Lighthouse|Flagged"]).result(30)
one = info(a)
assert (one["title"], one["caption"], one["creator"], one["copyright"]) == ("Peak", "From the air", "A. Person", "(c) 2026")
assert one["keywords"] == ["Places|Oregon", "mountain"] and not one["mixed"], one
both = info(a, b)
assert both["creator"] == "A. Person" and both["title"] == "" and both["mixed"] == ["title", "caption"], both
assert both["keywords"] == ["mountain"], both
res = eng.call("export_images", imgids=[a], out_dir=tmp + "/out", format="jpeg", width=400, height=400).result(120)
data = open(res.json["paths"][0], "rb").read()
for want in (b"From the air", b"(c) 2026", b"mountain"):
    assert want in data, "the export carries %r" % want
eng.call("set_info", imgids=[a], title="").result(30)
assert info(a)["title"] == "" and info(a)["caption"] == "From the air"
eng.close()
shutil.rmtree(tmp, ignore_errors=True)
print("info ok")
