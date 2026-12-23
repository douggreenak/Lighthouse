#!/usr/bin/env python3
"""Edited: only photos that have edits, not ones that were just imported, viewed or reset.

usage: test_edited_filter.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import develop, filters, local  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

tmp = tempfile.mkdtemp()
for name in ("a.jpg", "b.jpg", "c.jpg"):
    shutil.copy(sys.argv[2], os.path.join(tmp, name))
eng = Engine(tmp + "/cfg", sys.argv[1])


def call(tool, **args):
    r = eng.call(tool, **args).result(120)
    assert not r.is_error, (tool, r.text)
    return r


call("import_images", folder=tmp)
ids = [r["imgid"] for r in call("list_images").json]


def edited():
    rows = call("list_images").json
    assert filters.view_counts(rows)["edited"] == len(filters.view_images(rows, "edited"))
    return [r["imgid"] for r in filters.view_images(rows, "edited")]


for i in ids:
    call("preview", imgid=i, size=128, stack=[])
    call("commit_edit", imgid=i, stack=[])
assert edited() == [], ("only imported and viewed", edited())

values = develop.neutral_values()
values["exposure.exposure"] = 1.0
call("commit_edit", imgid=ids[0], stack=develop.stack_for(values, ()))
a = local.Adjustment(1, local.default_shape("ellipse"), values={"exposure.exposure": 1.0})
call("commit_edit", imgid=ids[2], stack=local.stack([a]))
assert edited() == [ids[0], ids[2]], edited()
call("set_rating", imgids=[ids[1]], rating=4)
assert edited() == [ids[0], ids[2]], "a rating is not an edit"

snap = call("reset_history", imgid=ids[0]).json
assert edited() == [ids[2]], edited()
call("reset_history", imgid=ids[0], snapshot=snap["snapshot"], history_end=snap["history_end"])
assert edited() == [ids[0], ids[2]], "undoing the reset brings it back"
eng.close()
shutil.rmtree(tmp)
print("edited filter ok")
