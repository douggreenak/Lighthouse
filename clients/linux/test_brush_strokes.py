"""Separate brush strokes stay separate, and a mask feather reaches the engine and comes back (needs the engine)."""
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import local  # noqa: E402
from lighthouse_gtk import local_overlay as geo  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

a = local.new_adjustment([], "brush")
rect = (0, 0, 1000, 1000)
for x, y in ((100, 100), (120, 100), (140, 100)):
    geo.paint(a.shape, x, y, rect)
local.begin_stroke(a.shape)
for x, y in ((141, 100), (700, 700), (720, 700)):      # the first is right beside the last point of stroke one
    assert geo.paint(a.shape, x, y, rect) or x == 141 and False
assert [len(s) for s in local.strokes(a.shape)] == [3, 3], local.strokes(a.shape)
a.values["exposure.exposure"] = 1.0
a.feather = 0.4
m = a.entries()[0]["mask"]
assert len(m["shapes"]) == 2 and m["feather"] == 0.4 and "breaks" not in m["shapes"][0], m

# painting on and on never stops: a full stroke is carried on by the next, joined at a shared point
long = local.new_adjustment([], "brush")
for i in range(2500):
    assert geo.paint(long.shape, 100 + (i % 400) * 2, 100 + (i // 400) * 100 + (i % 7), rect), i
runs = local.strokes(long.shape)
assert [len(r) for r in runs] == [900, 900, 702], [len(r) for r in runs]
assert runs[0][-1] == runs[1][0] and runs[1][-1] == runs[2][0]
assert len(long.shape["cfg"]) == 3 and len(long.mask()["shapes"]) == 3, long.shape["cfg"]

tmp = tempfile.mkdtemp()
shutil.copy(sys.argv[2], os.path.join(tmp, "p.jpg"))
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp).result()
imgid = eng.call("list_images").result().json[0]["imgid"]
r = eng.call("render", input={"imgid": imgid}, width=64, height=64, stack=local.stack([a])).result(120)
assert not r.is_error, r.text
hist = eng.call("get_history", imgid=imgid).result().json
b = local.from_history(hist)
assert len(b) == 1, b
assert [len(s) for s in local.strokes(b[0].shape)] == [3, 3], b[0].shape
assert abs(b[0].feather - 0.4) < 0.02, b[0].feather
eng.close()
print("brush strokes ok")
