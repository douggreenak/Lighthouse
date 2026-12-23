#!/usr/bin/env python3
"""Collections: the names, and adding and removing photos through the real engine.

usage: test_collections.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import albums  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

assert albums.tag_name("  Best   of 2026 ") == "Collections|Best of 2026"
assert albums.tag_name("a|b") == "Collections|a/b" and albums.tag_name("  ") is None

base = tempfile.mkdtemp()
os.makedirs(base + "/photos")
shutil.copy(sys.argv[2], base + "/photos/a.jpg")
eng = Engine(base + "/cfg", sys.argv[1])
eng.call("import_images", folder=base + "/photos").result(120)
ids = [i["imgid"] for i in eng.call("list_images").result(30).json]
tag = albums.tag_name("Trip")
assert eng.call("tag_images", imgids=ids, tags=[tag]).result(30).json["changed"] == 1
assert [t["name"] for t in eng.call("list_tags").result(30).json] == [tag]
assert len(eng.call("list_images", tag=tag).result(30).json) == 1
assert eng.call("tag_images", imgids=ids, tags=[tag], remove=True).result(30).json["changed"] == 1
assert not eng.call("list_images", tag=tag).result(30).json
eng.close()
print("collections ok")
