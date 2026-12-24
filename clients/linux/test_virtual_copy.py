#!/usr/bin/env python3
"""A virtual copy starts with the original's edits and is edited on its own (engine only).

usage: test_virtual_copy.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.develop import neutral_values, stack_for, values_from_history  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.makedirs(tmp + "/photos")
shutil.copy(sys.argv[2], tmp + "/photos/a.jpg")
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)
imgid = eng.call("list_images").result(30).json[0]["imgid"]
values = neutral_values()
values["exposure.exposure"] = 1.5
eng.call("render", input={"imgid": imgid}, width=64, height=64, stack=stack_for(values)).result(120)


def exposure(i):
    return values_from_history(eng.call("get_history", imgid=i).result(30).json)["exposure.exposure"]


copy = eng.call("duplicate_image", imgid=imgid, copy_edits=True).result(60).json
assert copy["version"] > 0 and exposure(copy["imgid"]) == exposure(imgid) == 1.5, "the copy starts where the original is"
values["exposure.exposure"] = -1.0
eng.call("render", input={"imgid": copy["imgid"]}, width=64, height=64, stack=stack_for(values)).result(120)
assert (exposure(imgid), exposure(copy["imgid"])) == (1.5, -1.0), "and each is edited on its own"
bare = eng.call("duplicate_image", imgid=imgid).result(60).json
assert exposure(bare["imgid"]) == 0, "without copy_edits the history is empty, as the Lightroom import needs"
assert sorted(i.get("version", 0) for i in eng.call("list_images").result(30).json) == [0, 1, 2]
eng.close()
shutil.rmtree(tmp, ignore_errors=True)
print("virtual copy ok")
