"""The part of a photo in view is drawn as the whole photo is: same pixels, in the right place, also for the modules
that measure the whole picture (haze removal) or seed a pattern from its size (grain).
Usage: test_region_preview.py ENGINE IMAGE"""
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
dec = lambda r: cv2.imdecode(np.frombuffer(r.image_bytes, np.uint8), 1).astype(int)
M = 12      # filters see less at the rim of a part; the apps ask for a little more than they show
for key, mean_limit in ((None, 0), ("exposure.exposure", 0), ("vignette.brightness", 0), ("grain.strength", 0),
                        ("colorbalancergb.vibrance", 0), ("sharpen.amount", 0.1), ("hazeremoval.strength", 1.0),
                        ("ashift.rotation", 0.05)):
    v = develop.neutral_values()
    if key:
        s = [x for x in develop.ALL if x.key == key][0]
        v[key] = min(s.neutral + (s.hi - s.lo) * 0.3, s.hi)
    st = develop.stack_for(v)
    size = L // 2 if key and key.startswith("ashift") else L     # rotated, the photo is smaller than its file
    part = e.call("preview", imgid=i, size=size, format="png", stack=st, region=[0.4, 0.3, 0.3, 0.35]).result(120)
    assert not part.is_error, part.text
    x, y, pw, ph, fw, fh = part.raw["place"]
    p = dec(part)
    assert p.shape[:2] == (ph, pw), (key, p.shape, part.raw["place"])
    whole = dec(e.call("preview", imgid=i, size=size, format="png", stack=st).result(120))
    assert whole.shape[:2] == (fh, fw), (key, whole.shape, part.raw["place"])
    d = np.abs(whole[y:y + ph, x:x + pw] - p)[M:-M, M:-M]
    assert d.mean() <= mean_limit, "%s: a part is off by %.3f (at most %d)" % (key, d.mean(), d.max())
for bad in ([1, 2], [0, 0, 0, 1], ["a", 0, 1, 1], [0, 0, 1, None], "x"):
    r = e.call("preview", imgid=i, size=800, format="jpeg", stack=[], region=bad).result(60)
    assert r.is_error, bad
r = e.call("preview", imgid=i, size=L, format="jpeg", stack=[], region=[0.9, 0.9, 0.5, 0.5]).result(60)
x, y, pw, ph, fw, fh = r.raw["place"]
assert x + pw == fw and y + ph == fh, r.raw["place"]        # past the edge: up to the edge
assert "place" not in e.call("preview", imgid=i, size=800, format="jpeg", stack=[]).result(60).raw
# the photo's own size at 100%, as it is turned and cropped: what the apps call 100%
assert e.call("preview", imgid=i, size=800, format="jpeg", stack=[]).result(60).raw["photo"] == [w, h]
v = develop.neutral_values(); v["crop.cw"] = [s for s in develop.ALL if s.key == "crop.cw"][0].hi / 2
half = e.call("preview", imgid=i, size=800, format="jpeg", stack=develop.stack_for(v)).result(60).raw["photo"]
assert abs(half[0] - w / 2) < 8 and abs(half[1] - h) < 8, half
e.close(); shutil.rmtree(t, ignore_errors=True)
print("region preview ok")
