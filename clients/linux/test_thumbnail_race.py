#!/usr/bin/env python3
"""Thumbnails of masked photos while their history is read: the engine must not crash (engine only).

Thumbnail workers run beside other calls, and once shared the pipeline used to convert mask coordinates.

usage: test_thumbnail_race.py ENGINE_BINARY IMAGE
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
for i in range(4):
    shutil.copy(sys.argv[2], "%s/photos/%d%s" % (tmp, i, os.path.splitext(sys.argv[2])[1]))
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)
ids = [p["imgid"] for p in eng.call("list_images").result(30).json]
mask = {"shapes": [{"type": "gradient", "anchor": [0.5, 0.5], "rotation": 0, "compression": 0.3}]}
for imgid in ids:
    res = eng.call("render", input={"imgid": imgid}, max_width=64, max_height=64, commit=True, stack=[
        {"operation": "exposure", "multi_priority": 1, "create": True, "params": {"exposure": 0.5}, "mask": mask}]).result(120)
    assert not res.is_error, res.text
for round_ in range(8):
    waits = [eng.call("thumbnail", imgid=imgid, size=200 + round_) for imgid in ids for _ in range(3)]
    waits += [eng.call("get_history", imgid=imgid) for imgid in ids for _ in range(3)]
    for w in waits:
        res = w.result(120)
        assert not res.is_error, res.text
eng.close()
shutil.rmtree(tmp, ignore_errors=True)
print("thumbnail race ok")
