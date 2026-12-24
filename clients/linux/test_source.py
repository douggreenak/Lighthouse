#!/usr/bin/env python3
"""Looking at a card before importing: the list, which photos are already there, their pictures, importing some.

usage: test_source.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402

tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.makedirs(tmp + "/card/DCIM")
os.makedirs(tmp + "/out")
for name in ("a.jpg", "b.jpg", "c.jpg"):
    shutil.copy(sys.argv[2], tmp + "/card/DCIM/" + name)
eng = Engine(tmp + "/cfg", sys.argv[1])


def call(tool, **args):
    res = eng.call(tool, **args).result(120)
    assert not res.is_error, res.text
    return res


listed = call("source_files", folder=tmp + "/card").json
assert [os.path.basename(f["path"]) for f in listed] == ["a.jpg", "b.jpg", "c.jpg"], listed
assert not any(f["in_library"] for f in listed)
picture = call("source_thumbnail", path=listed[0]["path"], size=200).image_bytes
assert picture[:2] == b"\xff\xd8" and len(picture) > 1000
call("ingest_images", paths=[listed[0]["path"]], destination=tmp + "/out")
assert sorted(os.listdir(tmp + "/out")) and len(call("list_images").json) == 1
again = call("source_files", folder=tmp + "/card").json
assert again[0]["in_library"], again
assert eng.call("source_thumbnail", path=tmp + "/none.jpg").result(30).is_error
eng.close()
shutil.rmtree(tmp, ignore_errors=True)
print("source ok")
