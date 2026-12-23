#!/usr/bin/env python3
"""Select subject on a small object: the outline hugs it instead of being a blob around it (engine with AI and the mask
model downloaded).

usage: test_segment_small.py ENGINE_BINARY
"""
import os
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cairo  # noqa: E402

from lighthouse_gtk.engine import Engine  # noqa: E402

W, H = 4000, 3000
tmp = tempfile.mkdtemp()
surf = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H)
cr = cairo.Context(surf)
g = cairo.LinearGradient(0, 0, 0, H)
g.add_color_stop_rgb(0, 0.27, 0.42, 0.35)
g.add_color_stop_rgb(1, 0.45, 0.55, 0.35)
cr.set_source(g)
cr.paint()
for i in range(300):                            # some texture
    x, y = (i * 977) % W, (i * 661) % H
    cr.set_source_rgb(0.23 + (i % 40) / 400, 0.4, 0.3 + (i % 30) / 300)
    cr.save()
    cr.translate(x, y)
    cr.scale(20, 12)
    cr.arc(0, 0, 1, 0, 6.2832)
    cr.restore()
    cr.fill()
cx, cy, rx, ry = 2600, 1500, 55, 35             # the small object: 110 x 70 px of 4000 x 3000
cr.set_source_rgb(0.86, 0.16, 0.12)
cr.save()
cr.translate(cx, cy)
cr.scale(rx, ry)
cr.arc(0, 0, 1, 0, 6.2832)
cr.restore()
cr.fill()
surf.write_to_png(tmp + "/p0.png")
eng = Engine(tmp + "/cfg", sys.argv[1], extra_core_args=["-d", "ai"] if os.environ.get("DEBUG_AI") else ())
eng.call("import_images", folder=tmp).result(120)
imgid = 1
models = eng.call("list_ai_models").result(30)
if models.is_error or not any(m.get("task") == "mask" and m.get("status") == "downloaded" for m in models.json):
    print("skipped: this engine has no AI, or the mask model is not downloaded")
    sys.stdout.flush()
    os._exit(0)
res = eng.call("segment", imgid=imgid, points=[{"x": cx / W, "y": cy / H}]).result(180)
assert not res.is_error, res.text
shape = res.json["shape"]
nodes = shape["nodes"]
xs, ys = [], []
for i, n in enumerate(nodes):                   # the curve itself: a cubic from each corner to the next
    m = nodes[(i + 1) % len(nodes)]
    for k in range(21):
        t = k / 20
        u = 1 - t
        xs.append((u ** 3 * n[0] + 3 * u * u * t * n[4] + 3 * u * t * t * m[2] + t ** 3 * m[0]) * W)
        ys.append((u ** 3 * n[1] + 3 * u * u * t * n[5] + 3 * u * t * t * m[3] + t ** 3 * m[1]) * H)
w, h = max(xs) - min(xs), max(ys) - min(ys)
print("\n".join(l for l in eng._errlines if "closer" in l)); print("outline %.0f x %.0f px at x %.0f..%.0f y %.0f..%.0f for an object of %d x %d at %d,%d" % (w, h, min(xs), max(xs), min(ys), max(ys), 2 * rx, 2 * ry, cx, cy))
assert 0.8 * 2 * rx < w < 1.25 * 2 * rx and 0.8 * 2 * ry < h < 1.25 * 2 * ry, "the outline fits the object"
assert abs((min(xs) + max(xs)) / 2 - cx) < 12 and abs((min(ys) + max(ys)) / 2 - cy) < 12
print("small segment ok")
eng.close()
sys.stdout.flush()
os._exit(0)
