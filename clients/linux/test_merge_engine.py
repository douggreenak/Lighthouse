"""merge_images end to end: an exposure bracket becomes one HDR picture and overlapping pictures one panorama; the
sources are untouched and the results are new library pictures (needs the engine and lighthouse-merge beside it)."""
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cv2  # noqa: E402
import numpy as np  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

binary, brackets_src, wide_src = sys.argv[1:4]
tmp = tempfile.mkdtemp()
src = cv2.imread(brackets_src).astype(np.float32) / 255
for n, g in (("a", 0.35), ("b", 1.0), ("c", 2.6)):
    cv2.imwrite("%s/hdr_%s.jpg" % (tmp, n), (np.clip(src ** 2.2 * g, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8))
wide = cv2.imread(wide_src)
h, w = wide.shape[:2]
for k, x in enumerate((0, int(w * 0.22), int(w * 0.45))):
    cv2.imwrite("%s/pano_%d.jpg" % (tmp, k), wide[:, x:x + int(w * 0.55)])
eng = Engine(tmp + "/cfg", binary)
eng.call("import_images", folder=tmp).result(120)
ims = eng.call("list_images").result(30).json
by = {os.path.basename(i["path"]): i["imgid"] for i in ims}
assert len(by) == 6, by
before = len(ims)
r = eng.call("merge_images", imgids=[by["hdr_a.jpg"], by["hdr_b.jpg"], by["hdr_c.jpg"]], mode="hdr").result(180)
assert not r.is_error, r.text
j = r.json
assert j["mode"] == "hdr" and j["path"].endswith("hdr_a-HDR.jpg") and os.path.exists(j["path"]) and j["imgid"] > 0, j
assert j["width"] > 100, j
r = eng.call("merge_images", imgids=[by["pano_0.jpg"], by["pano_1.jpg"], by["pano_2.jpg"]], mode="panorama").result(240)
assert not r.is_error, r.text
p = r.json
assert p["path"].endswith("pano_0-Pano.jpg") and p["width"] > wide.shape[1] * 0.9, p
assert len(eng.call("list_images").result(30).json) == before + 2
# the same bracket again does not overwrite the first result
r = eng.call("merge_images", imgids=[by["hdr_a.jpg"], by["hdr_b.jpg"]], mode="hdr").result(180)
assert not r.is_error and r.json["path"].endswith("hdr_a-HDR-2.jpg"), r.text
# pictures with nothing in common cannot be stitched, and say so
r = eng.call("merge_images", imgids=[by["hdr_a.jpg"], by["pano_0.jpg"]], mode="panorama").result(120)
assert r.is_error and "overlap" in r.text.lower(), r.text
r = eng.call("merge_images", imgids=[by["hdr_a.jpg"]], mode="hdr").result(30)
assert r.is_error and "2 to" in r.text, r.text
eng.close()
shutil.rmtree(tmp, ignore_errors=True)
print("merge engine ok")
