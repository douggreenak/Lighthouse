#!/usr/bin/env python3
"""Keywords: rename (with what is below), merge into an existing one, and delete.

usage: test_change_tag.py ENGINE_BINARY IMAGE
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
shutil.copy(sys.argv[2], tmp + "/photos/a.jpg")
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)
imgid = eng.call("list_images").result(30).json[0]["imgid"]


def call(tool, **args):
    res = eng.call(tool, **args).result(30)
    assert not res.is_error, res.text
    return res


def words():
    return call("get_info", imgids=[imgid]).json["keywords"]


call("tag_images", imgids=[imgid], tags=["Places|Alaska", "Trip", "Dog"])
call("change_tag", name="Places", to="Where")
assert words() == ["Dog", "Trip", "Where|Alaska"], words()
call("change_tag", name="Dog", to="Trip")        # merged
assert words() == ["Trip", "Where|Alaska"], words()
call("change_tag", name="Where")
assert words() == ["Trip"], words()
assert eng.call("change_tag", name="Lighthouse|Flagged").result(30).is_error
assert eng.call("change_tag", name="nothing").result(30).is_error
eng.close()
shutil.rmtree(tmp, ignore_errors=True)
print("change tag ok")
