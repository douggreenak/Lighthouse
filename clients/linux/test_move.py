#!/usr/bin/env python3
"""Moving photos to another folder: the files and virtual copies go, edits and rating stay, nothing is overwritten.

usage: test_move.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402

tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.makedirs(tmp + "/from")
os.makedirs(tmp + "/taken")
shutil.copy(sys.argv[2], tmp + "/from/a.jpg")
shutil.copy(sys.argv[2], tmp + "/from/b.jpg")
with open(tmp + "/taken/b.jpg", "w") as f:
    f.write("someone else's file")
eng = Engine(tmp + "/cfg", sys.argv[1])


def call(tool, **args):
    res = eng.call(tool, **args).result(120)
    assert not res.is_error, res.text
    return res


call("import_images", folder=tmp + "/from")
ids = {os.path.basename(i["path"]): i["imgid"] for i in call("list_images").json}
call("set_rating", imgids=[ids["a.jpg"]], rating=5)
call("duplicate_image", imgid=ids["a.jpg"])
everything = [i["imgid"] for i in call("list_images").json]
got = call("move_images", imgids=everything, folder=tmp + "/to").json
assert len(got["moved"]) == 3 and got["failed"] == 0, got
assert sorted(os.listdir(tmp + "/to")) == ["a.jpg", "b.jpg"] and os.listdir(tmp + "/from") == []
images = call("list_images").json
assert len(images) == 3 and all(os.path.dirname(i["path"]) == tmp + "/to" for i in images), images
assert sum(i.get("rating") == 5 for i in images) == 2, images
assert [r["folder"] for r in call("list_film_rolls").json] == [tmp + "/to"]
blocked = call("move_images", imgids=[ids["b.jpg"]], folder=tmp + "/taken").json
assert blocked["failed"] == 1 and os.path.exists(tmp + "/to/b.jpg"), blocked
with open(tmp + "/taken/b.jpg") as f:
    assert f.read() == "someone else's file"
assert [r["folder"] for r in call("list_film_rolls").json] == [tmp + "/to"]
eng.close()
shutil.rmtree(tmp, ignore_errors=True)
print("move ok")
