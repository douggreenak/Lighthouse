"""The preview is the export: for edited photos the engine's full-size PNG preview and the exported PNG must be
identical pixel for pixel, and the JPEG preview (what the editor shows) must stay within JPEG rounding of it.
Usage: test_preview_accuracy.py ENGINE IMAGE"""
import os, shutil, sys, tempfile
import tmpclean  # noqa: F401
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cv2, numpy as np
from lighthouse_gtk.engine import Engine
from lighthouse_gtk import develop

binary, src = sys.argv[1], sys.argv[2]
t = tempfile.mkdtemp(); shutil.copy(src, t + "/p.jpg")
e = Engine(t + "/cfg", binary); e.call("import_images", folder=t).result(60)
i = e.call("list_images").result().json[0]["imgid"]
h, w = cv2.imread(src).shape[:2]; L = max(h, w)
dec = lambda b: cv2.imdecode(np.frombuffer(b, np.uint8), 1).astype(float)
ops = {s.op for s in develop.ALL}
for key in ("exposure.exposure", "colorbalancergb.global_C", "shadhi.shadows", "sharpen.amount"):
    s = [x for x in develop.ALL if x.key == key][0]
    v = develop.neutral_values(); v[key] = min(s.neutral + (s.hi - s.lo) * 0.35, s.hi)
    st = develop.stack_for(v, ops)
    png = dec(e.call("preview", imgid=i, size=L, format="png", stack=st).result(120).image_bytes)
    jpg = dec(e.call("preview", imgid=i, size=L, format="jpeg", stack=st).result(120).image_bytes)
    e.call("reset_history", imgid=i).result(60)
    e.call("commit_edit", imgid=i, stack=st).result(120)
    out = t + "/o.png"
    e.call("export_images", input={"imgid": i}, out_path=out, format="png").result(180)
    ex = cv2.imread(out).astype(float)
    assert ex.shape == png.shape, (key, ex.shape, png.shape)
    assert np.abs(ex - png).max() == 0, "%s: preview differs from export" % key
    assert np.abs(ex - jpg).mean() < 3.0, "%s: jpeg preview off by %.2f" % (key, np.abs(ex - jpg).mean())
    os.remove(out)
e.close(); shutil.rmtree(t, ignore_errors=True)
print("preview accuracy ok")
