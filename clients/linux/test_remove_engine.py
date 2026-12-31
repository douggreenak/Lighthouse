#!/usr/bin/env python3
"""Removing photos from the library: the files stay unless the trash is asked for, a file another version still uses is
kept, and nothing is deleted outright.

usage: test_remove_engine.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
base = tempfile.mkdtemp(dir=os.path.expanduser("~"), prefix=".lighthouse-test-")   # a trash needs a real disk
os.environ["XDG_DATA_HOME"] = base + "/data"                                        # and it is not the user's own
from lighthouse_gtk.engine import Engine  # noqa: E402

photos = base + "/photos"
os.makedirs(photos)
for n in "abc":
    shutil.copy(sys.argv[2], "%s/%s.jpg" % (photos, n))
eng = Engine(base + "/cfg", sys.argv[1])
eng.call("import_images", folder=photos).result(120)


def listed():
    return {os.path.basename(i["path"]) + ":%d" % i.get("version", 0): i["imgid"] for i in eng.call("list_images").result(30).json}


ids = listed()
dup = eng.call("duplicate_image", imgid=ids["c.jpg:0"]).result(30).json["imgid"]
eng.call("write_sidecars", imgids=[ids["b.jpg:0"]]).result(30)
assert os.path.exists(photos + "/b.jpg.xmp")

r = eng.call("remove_images", imgids=[ids["a.jpg:0"]]).result(30).json
assert r == {"removed": [ids["a.jpg:0"]], "failed": []}, r
assert os.path.exists(photos + "/a.jpg"), "removing from the library leaves the file"

r = eng.call("remove_images", imgids=[ids["b.jpg:0"]], trash=True).result(30).json
assert r["removed"] == [ids["b.jpg:0"]] and not r["failed"], r
assert not os.path.exists(photos + "/b.jpg") and not os.path.exists(photos + "/b.jpg.xmp"), "moved away with its sidecar"
trashed = []
for top, _dirs, files in os.walk(base):
    if os.path.basename(top) == "files":
        trashed += files
if sys.platform.startswith("linux"):   # the other systems keep their trash elsewhere
    assert "b.jpg" in trashed, "in the trash, not deleted: %r" % trashed

r = eng.call("remove_images", imgids=[ids["c.jpg:0"]], trash=True).result(30).json
assert r["removed"] == [ids["c.jpg:0"]], r
assert os.path.exists(photos + "/c.jpg"), "the other version still uses the file"
assert list(listed().values()) == [dup]
assert eng.call("remove_images", imgids=[999999]).result(30).is_error
assert eng.call("remove_images", imgids=[]).result(30).is_error
r = eng.call("remove_images", imgids=[dup], trash=True).result(30).json
assert not os.path.exists(photos + "/c.jpg") and not listed()
assert not eng.call("list_film_rolls").result(30).json, "an emptied folder is not kept in the sidebar"
eng.close()
shutil.rmtree(base, ignore_errors=True)
print("remove ok")
