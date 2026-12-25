#!/usr/bin/env python3
"""What the red wash shows is what the adjustment changes, and an outline lies on the thing clicked: on a cropped photo,
and on a raw file whose sensor has an unused border (engine with AI and the models downloaded).

usage: test_matte_place.py ENGINE_BINARY IMAGE [RAW X Y]      X Y is a point on its subject, as fractions
"""
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402
import gi  # noqa: E402
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, Gio, GLib  # noqa: E402

FLOWERS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../doc/sample-photos/Coneflowers.jpg")
CROP = {"operation": "crop", "enabled": True, "params": {"cx": 0.3, "cy": 0.3, "cw": 0.8, "ch": 0.9}}
SIZE = 600


def pixels(png):
    pb = GdkPixbuf.Pixbuf.new_from_stream(Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(png)))
    pb = pb.scale_simple(200, 200, GdkPixbuf.InterpType.BILINEAR)
    n, row, data = pb.get_n_channels(), pb.get_rowstride(), pb.get_pixels()
    return [[tuple(data[y * row + x * n:y * row + x * n + n]) for x in range(200)] for y in range(200)]


def middle(points):
    """The middle of the box around the points that are on the picture."""
    on = [(min(max(x, 0), 1), min(max(y, 0), 1)) for x, y in points]
    return [(min(p[k] for p in on) + max(p[k] for p in on)) / 2 for k in (0, 1)]


def check(name, photo, x, y, crop=None):
    tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
    os.makedirs(tmp + "/photos")
    shutil.copy(photo, tmp + "/photos/")
    eng = Engine(tmp + "/cfg", sys.argv[1])

    def call(tool, **args):
        r = eng.call(tool, **args).result(240)
        assert not r.is_error, r.text
        return r

    call("import_images", folder=tmp + "/photos")
    models = eng.call("list_ai_models").result(30)
    if models.is_error or not any(m.get("task") == "mask" and m.get("status") == "downloaded" for m in models.json):
        print("skipped: this engine has no AI, or the mask model is not downloaded")
        sys.stdout.flush()
        os._exit(0)
    if crop:
        call("render", input={"imgid": 1}, stack=[crop], width=64, height=64)
    base = [crop] if crop else []
    matte = call("segment", imgid=1, points=[{"x": x, "y": y}]).json["matte"]
    outline = call("segment", imgid=1, points=[{"x": x, "y": y}], target="outline").json["shape"]
    wash = pixels(call("matte_preview", imgid=1, matte=matte, size=SIZE).image_bytes)
    lit = {"operation": "exposure", "enabled": True, "params": {"exposure": 3.0}, "mask": {"shapes": [{"type": "raster", "matte": matte}]}}
    before = pixels(call("preview", imgid=1, size=SIZE, format="png", stack=base).image_bytes)
    after = pixels(call("preview", imgid=1, size=SIZE, format="png", stack=base + [lit]).image_bytes)
    gain = [[sum(after[j][i][:3]) - sum(before[j][i][:3]) for i in range(200)] for j in range(200)]
    red = middle([(i / 200, j / 200) for j in range(200) for i in range(200) if wash[j][i][3] > 60])

    # how much of the light falls on the red, and on the red moved a little: it fits best where it is
    def fit(dx, dy):
        return sum(1 for j in range(8, 192) for i in range(8, 192) if (gain[j][i] > 30) == (wash[j + dy][i + dx][3] > 40))
    best = max(((fit(dx, dy), -abs(dx) - abs(dy), dx, dy) for dx in range(-6, 7) for dy in range(-6, 7)))[2:]
    traced = middle([(n[0], n[1]) for n in outline["nodes"]])
    eng.close()
    print("%s: red around %.3f %.3f, off by %d %d of 200, outline around %.3f %.3f" % (name, *red, *best, *traced))
    assert max(abs(best[0]), abs(best[1])) <= 1, "the red is beside what is changed"
    assert abs(traced[0] - red[0]) < 0.06 and abs(traced[1] - red[1]) < 0.06, "the outline is somewhere else"


check("whole", FLOWERS, 0.52, 0.5)
check("cropped", FLOWERS, 0.22 / 0.5, 0.2 / 0.6, CROP)
check("turned", FLOWERS, 1 - 0.5, 0.52, {"operation": "flip", "enabled": True, "params": {"orientation": "ORIENTATION_ROTATE_CW_90_DEG"}})
# the same picture as a camera held upright writes it: turned by a tag, not in its pixels
with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as made:
    upright = made + "/upright.jpg"
    data = open(FLOWERS, "rb").read()
    tag = b"Exif\0\0MM\0*\0\0\0\x08\0\x01\x01\x12\0\x03\0\0\0\x01\0\x06\0\0\0\0\0\0"
    open(upright, "wb").write(data[:2] + b"\xff\xe1" + (len(tag) + 2).to_bytes(2, "big") + tag + data[2:])
    check("held upright", upright, 1 - 0.5, 0.52)
if len(sys.argv) > 5:
    check("raw", sys.argv[3], float(sys.argv[4]), float(sys.argv[5]))
print("matte place ok")
