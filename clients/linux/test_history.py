#!/usr/bin/env python3
"""History steps by name, going back to one and forward again, and named saved versions (engine only).

usage: test_history.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import develop  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.makedirs(tmp + "/photos")
shutil.copy(sys.argv[2], tmp + "/photos/a.jpg")
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)
imgid = eng.call("list_images").result(30).json[0]["imgid"]


def call(tool, **args):
    res = eng.call(tool, imgid=imgid, **args).result(60)
    assert not res.is_error, res.text
    return res.json


def look():
    return develop.values_from_history(call("get_history"))


values = develop.neutral_values()
for key, value in (("exposure.exposure", 1.0), ("colorbalancergb.contrast", 0.2), ("shadhi.shadows", 60)):
    values[key] = value
    call("commit_edit", stack=develop.stack_for(values, ()))
log = call("list_history")
names = [s["name"] for s in log["steps"]]
assert names == ["Exposure", "Color and contrast", "Highlights and shadows"], names
assert log["current"] == 2 and log["versions"] == [], log
call("change_history", action="save", name="all three")

back = call("change_history", action="go", end=log["steps"][0]["end"])
assert abs(look()["exposure.exposure"] - 1.0) < 0.01 and look()["shadhi.shadows"] == 0, look()
assert call("list_history")["current"] == 0
assert len(call("list_history")["steps"]) == 3, "the later steps must still be there to go forward to"
call("change_history", action="go", end=log["steps"][2]["end"])
assert look()["shadhi.shadows"] == 60, look()

# what "go" answers puts it back, as undo does
call("change_history", action="go", end=log["steps"][0]["end"])
call("reset_history", snapshot=back["snapshot"], history_end=back["history_end"])
assert look()["shadhi.shadows"] == 60, look()

# a mark follows the edits, so that undoing a change to many photos can tell which were edited since (issue 332)
def mark():
    res = eng.call("history_marks", imgids=[imgid]).result(60)
    assert not res.is_error, res.text
    return res.json[0]["mark"]


was = mark()
assert was and mark() == was
kept = eng.call("keep_history", imgids=[imgid]).result(60).json[0]
values["shadhi.shadows"] = 30
call("commit_edit", stack=develop.stack_for(values, ()))
assert mark() != was, "an edit changes the mark"
eng.call("reset_history", **kept).result(60)
assert mark() == was, "putting the edits back puts the mark back, so the change before can be undone too"

call("reset_history")
assert look()["shadhi.shadows"] == 0
call("change_history", action="restore", name="all three")
got = look()
assert abs(got["exposure.exposure"] - 1.0) < 0.01 and got["shadhi.shadows"] == 60, got
assert call("list_history")["versions"] == ["all three"]
assert eng.call("change_history", imgid=imgid, action="save", name="../x").result(30).is_error
call("change_history", action="delete", name="all three")
assert call("list_history")["versions"] == []
eng.close()
shutil.rmtree(tmp, ignore_errors=True)
print("history ok")
