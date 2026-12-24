#!/usr/bin/env python3
"""Copy originals with edits, import the folder into another library: edits, rating, keyword and a virtual copy
come along. usage: test_copy_edits.py ENGINE_BINARY IMAGE"""
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402

tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.makedirs(tmp + "/one")
os.makedirs(tmp + "/two")
shutil.copy(sys.argv[2], tmp + "/one/a.jpg")
shutil.copy(sys.argv[2], tmp + "/two/a.jpg")        # the same name from another folder


def open_library(name):
    eng = Engine(tmp + "/" + name, sys.argv[1])

    def call(tool, **args):
        res = eng.call(tool, **args).result(120)
        assert not res.is_error, res.text
        return res
    return eng, call


eng, call = open_library("cfg1")
call("import_images", paths=[tmp + "/one/a.jpg", tmp + "/two/a.jpg"])
first, second = sorted(i["imgid"] for i in call("list_images").json)
call("render", input={"imgid": first}, width=64, height=64, stack=[{"operation": "exposure", "params": {"exposure": 1.25}}])
call("set_rating", imgids=[first], rating=4)
call("tag_images", imgids=[first], tags=["holiday"])
call("duplicate_image", imgid=first)
ids = [i["imgid"] for i in call("list_images").json]
got = call("copy_with_edits", imgids=ids, destination=tmp + "/out").json
assert got["photos"] == 2 and got["edit_files"] == 3 and got["missing"] == 0, got
assert sorted(os.listdir(tmp + "/out")) == ["a-2.jpg", "a-2.jpg.xmp", "a.jpg", "a.jpg.xmp", "a_01.jpg.xmp"], os.listdir(tmp + "/out")
assert not os.path.exists(tmp + "/one/a.jpg.xmp")          # nothing is written beside the originals
eng.close()

eng, call = open_library("cfg2")
call("import_images", folder=tmp + "/out")
images = call("list_images").json
assert len(images) == 3, images
rated = [i for i in images if i.get("rating") == 4]
assert len(rated) == 2, images
history = call("get_history", imgid=rated[0]["imgid"]).json
assert any(h["operation"] == "exposure" and abs(h["fields"]["exposure"] - 1.25) < 0.01 for h in history), history
assert any(t["name"] == "holiday" for t in call("list_tags").json)
eng.close()
shutil.rmtree(tmp, ignore_errors=True)
print("copy with edits ok")
