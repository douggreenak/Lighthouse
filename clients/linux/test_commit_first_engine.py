#!/usr/bin/env python3
"""An edit is saved before pictures that were asked for earlier are drawn, and edits keep their order (needs the engine).

usage: test_commit_first_engine.py ENGINE_BINARY IMAGE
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
for i in range(7):
    shutil.copy(sys.argv[2], tmp + "/photos/%d.jpg" % i)
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)


def stack(ev):
    return [{"operation": "exposure", "enabled": True, "fields": {"exposure": ev}}]


done = []
waiting = []
for i in range(1, 7):                       # six different photos, so none replaces another
    waiting.append(eng.call("preview", imgid=i, size=1600, stack=stack(0.5)))
    waiting[-1].add_done_callback(lambda _f, i=i: done.append("picture %d" % i))
for ev in (1.0, 2.0):
    waiting.append(eng.call("commit_edit", imgid=7, stack=stack(ev)))
    waiting[-1].add_done_callback(lambda _f, ev=ev: done.append("saved %g" % ev))
for f in waiting:
    assert not f.result(120).is_error
assert done.index("saved 1") < done.index("saved 2") < done.index("picture 4"), done
history = eng.call("get_history", imgid=7).result(20).json
exposure = [h["fields"]["exposure"] for h in history if h["operation"] == "exposure"]
assert abs(exposure[-1] - 2.0) < 1e-6, exposure          # the later edit is the one that stays
print("commit first ok")
eng.close()
