#!/usr/bin/env python3
"""Importing a folder of many photos reports progress and brings every one in (engine only).

usage: test_import_many.py ENGINE_BINARY IMAGE"""
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402

tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.makedirs(tmp + "/shots/sub")
for i in range(60):
    shutil.copy(sys.argv[2], "%s/shots/%s/p%02d.jpg" % (tmp, "sub" if i % 2 else ".", i))
eng = Engine(tmp + "/cfg", sys.argv[1])
seen = []
eng.progress["import_images"] = lambda _id, f: seen.append(f)
t = time.time()
res = eng.call("import_images", folder=tmp + "/shots", recursive=True).result(300)
assert not res.is_error, res.text
assert res.json["imported"] == 60 and res.json["failed"] == 0, res.json
assert seen and all(0 <= f <= 1 for f in seen) and seen == sorted(seen), seen
again = eng.call("import_images", folder=tmp + "/shots", recursive=True).result(300)
assert again.json["imported"] == 0 and again.json["already"] == 60, again.json
one = eng.call("import_images", paths=[tmp + "/shots/p00.jpg", tmp + "/shots/sub/p01.jpg"]).result(60)
assert one.json["already"] == 2, one.json
print("imported 60 in %.1fs, %d progress notes; import many ok" % (time.time() - t, len(seen)))
eng.close()
shutil.rmtree(tmp, ignore_errors=True)
sys.stdout.flush()
os._exit(0)
