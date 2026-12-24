#!/usr/bin/env python3
"""Stacks: made by hand or from bursts, listed with their top photo, and taken apart again.

usage: test_stacks.py ENGINE_BINARY IMAGE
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
for name in "abcd":
    shutil.copy(sys.argv[2], tmp + "/photos/%s.jpg" % name)
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)


def listed():
    return {os.path.basename(i["path"])[0]: i for i in eng.call("list_images").result(30).json}


def stack(**args):
    res = eng.call("stack_images", **args).result(30)
    assert not res.is_error, res.text
    return res.json


ids = {k: v["imgid"] for k, v in listed().items()}
stack(imgids=[ids["b"], ids["a"]])
assert [listed()[k].get("stack") for k in "abcd"] == [ids["b"], ids["b"], None, None]
# stacking a stack's top under another brings the whole stack
stack(imgids=[ids["c"], ids["b"]])
assert [listed()[k].get("stack") for k in "abcd"] == [ids["c"]] * 3 + [None]
stack(imgids=[ids["a"]], remove=True)
assert not any(i.get("stack") for i in listed().values())
# three shots a second apart are a burst, the fourth a minute later is not
for k, when in zip("abcd", ("10:00:00", "10:00:01", "10:00:02", "10:01:00")):
    res = eng.call("set_capture_time", imgids=[ids[k]], to="2026-05-01 " + when).result(30)
    assert not res.is_error, res.text
assert stack(imgids=list(ids.values()), burst_seconds=2)["stacks"] == 1
assert [listed()[k].get("stack") for k in "abcd"] == [ids["a"]] * 3 + [None]
assert stack(imgids=list(ids.values()), burst_seconds=2)["stacks"] == 0
eng.close()
shutil.rmtree(tmp, ignore_errors=True)
print("stacks ok")

from lighthouse_gtk import stacks  # noqa: E402

listed_now = [{"imgid": 1, "stack": 2}, {"imgid": 2, "stack": 2}, {"imgid": 3}, {"imgid": 4, "stack": 9}, {"imgid": 5, "stack": 9}]
shown, counts = stacks.collapse(listed_now, set())
assert [i["imgid"] for i in shown] == [2, 3, 4] and counts == {2: 2, 4: 2}, (shown, counts)
assert len(stacks.collapse(listed_now, {2})[0]) == 4
print("collapse ok")
