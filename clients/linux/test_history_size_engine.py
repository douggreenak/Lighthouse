#!/usr/bin/env python3
"""Saving the same stack again and again adds no steps or masks, and every earlier step still gives its own picture
(needs the engine).

usage: test_history_size_engine.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sqlite3
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402

tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.makedirs(tmp + "/photos")
shutil.copy(sys.argv[2], tmp + "/photos/a.jpg")
eng = Engine(tmp + "/cfg", sys.argv[1])
assert not eng.call("import_images", folder=tmp + "/photos").result(120).is_error


def ask(tool, **args):
    res = eng.call(tool, **args).result(120)
    assert not res.is_error, res.text
    return res


def picture():
    return ask("render", input={"imgid": 1}, width=500, height=500).image_bytes


def rows():
    con = sqlite3.connect(tmp + "/cfg/library.db")
    try:
        return con.execute("SELECT (SELECT COUNT(*) FROM history WHERE imgid = 1),"
                           " (SELECT COUNT(*) FROM masks_history WHERE imgid = 1)").fetchone()
    finally:
        con.close()


def local(op, mp, params, shapes):
    return {"operation": op, "multi_priority": mp, "create": True, "enabled": True, "params": params,
            "mask": {"shapes": shapes}}


ELLIPSE = {"type": "ellipse", "center": [0.5, 0.5], "radius": [0.2, 0.2]}
BRUSH = {"type": "brush", "points": [[0.2, 0.2], [0.5, 0.4], [0.8, 0.5]], "size": 0.05}


def stack(light=0.5, sky=-1.0, spot=0.3):
    return [
        {"operation": "exposure", "enabled": True, "params": {"exposure": light}},
        {"operation": "retouch", "enabled": True,
         "spots": [{"target": [spot, 0.3], "source": [0.6, 0.6], "radius": 0.05}]},
        local("exposure", 1, {"exposure": sky}, [ELLIPSE, dict(BRUSH, op="subtract")]),
        local("exposure", 2, {"exposure": 1.0}, [BRUSH, dict(ELLIPSE, op="intersect")]),
    ]


ask("commit_edit", imgid=1, stack=stack())
first, start = picture(), rows()
for _ in range(6):
    ask("commit_edit", imgid=1, stack=stack())
assert rows() == start, (start, rows())
assert picture() == first

# one slider of one mask: one step more, and only its own
ask("commit_edit", imgid=1, stack=stack(sky=-2.0))
second = picture()
assert rows()[0] == start[0] + 1, (start, rows())
ask("commit_edit", imgid=1, stack=stack(sky=-2.0, spot=0.7))
third = picture()
assert rows()[0] == start[0] + 2, (start, rows())
assert len({first, second, third}) == 3
shapes = rows()[1]
for i in range(8):
    ask("commit_edit", imgid=1, stack=stack(light=0.6 + i / 10, sky=-2.0, spot=0.7))
assert rows()[1] == shapes, "a step without a mask of its own stores none"

# the later steps are all there to go back to
steps = ask("list_history", imgid=1).json["steps"]
# four at first, one per changed mask or spot, and the light slider's moves in a row as one
assert len(steps) == 7, (steps, rows())
base = start[0]
for end, want in ((base, first), (base + 1, second), (base + 2, third)):
    ask("change_history", imgid=1, action="go", end=end)
    assert picture() == want, "step %d" % end
print("history size ok:", start, rows())
eng.close()
