#!/usr/bin/env python3
"""Lens correction on and off for a set of photos, as the menus ask for it (engine only).

usage: test_lens_correction.py ENGINE_BINARY IMAGE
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
for n in ("a", "b"):
    shutil.copy(sys.argv[2], "%s/photos/%s.jpg" % (tmp, n))
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)
ids = [p["imgid"] for p in eng.call("list_images").result(30).json]
for op, on in (("lens_on", True), ("lens_off", False)):
    res = eng.call("transform_images", imgids=ids, op=op).result(120)
    assert not res.is_error and res.json["changed"] == ids and not res.json["failed"], res.text
    for imgid in ids:
        last = [h for h in eng.call("get_history", imgid=imgid).result(30).json if h["operation"] == "lens"][-1]
        assert last["enabled"] == on, (op, last)
eng.close()
shutil.rmtree(tmp, ignore_errors=True)
print("lens correction ok")
