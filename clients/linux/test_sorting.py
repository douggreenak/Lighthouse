#!/usr/bin/env python3
"""Sorting by date taken, last edit and file type: list_images gives what the order needs.

usage: test_sorting.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile
import time
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402
from lighthouse_gtk.filters import LibraryFilter  # noqa: E402

tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.makedirs(tmp + "/photos")
for n in ("a", "b", "c"):
    shutil.copy(sys.argv[2], "%s/photos/%s.jpg" % (tmp, n))
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)


def listing():
    return eng.call("list_images").result(30).json


ids = {os.path.basename(im["path"]): im["imgid"] for im in listing()}
assert set(ids) == {"a.jpg", "b.jpg", "c.jpg"}, listing()
for name in ("b.jpg", "c.jpg"):
    res = eng.call("render", input={"imgid": ids[name]}, width=64, height=64, commit=True,
                   stack=[{"operation": "exposure", "params": {"exposure": 0.5}}]).result(120)
    assert not res.is_error, res.text
    time.sleep(1.2)
assert len(LibraryFilter(sort="taken").order(listing())) == 3
assert [os.path.basename(im["path"]) for im in LibraryFilter(sort="type").order(listing())] == ["a.jpg", "b.jpg", "c.jpg"]
# the times first: without any, the list keeps the order the folder was read in, which on some disks looks sorted
changed = {os.path.basename(im["path"]): im.get("changed", 0) for im in listing()}
assert changed["a.jpg"] == 0 < changed["b.jpg"] < changed["c.jpg"], ("no edit time", changed)
names = [os.path.basename(im["path"]) for im in LibraryFilter(sort="edited").order(listing())]
assert names == ["c.jpg", "b.jpg", "a.jpg"], (names, listing())
eng.close()
shutil.rmtree(tmp, ignore_errors=True)
print("sorting ok")
