#!/usr/bin/env python3
"""A watched folder: finished photos are added, one still arriving waits, and a removed photo does not come back.

usage: test_watch.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile
import time
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402

tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
drop = tmp + "/drop"
os.makedirs(drop)
eng = Engine(tmp + "/cfg", sys.argv[1])


def look():
    res = eng.call("watch_folder", folder=drop).result(120)
    assert not res.is_error, res.text
    return res.json


def old(path):
    then = time.time() - 60
    os.utime(path, (then, then))


assert look() == {"imported": [], "waiting": 0}
shutil.copyfile(sys.argv[2], drop + "/a.jpg")
assert look() == {"imported": [], "waiting": 1}, "just written: wait"
old(drop + "/a.jpg")
got = look()
assert len(got["imported"]) == 1, got
assert look() == {"imported": [], "waiting": 0}, "only once"
res = eng.call("remove_images", imgids=got["imported"]).result(120)
assert not res.is_error, res.text
assert look()["imported"] == [] and os.path.exists(drop + "/a.jpg"), "removed stays removed"
eng.close()
shutil.rmtree(tmp, ignore_errors=True)
print("watch ok")
