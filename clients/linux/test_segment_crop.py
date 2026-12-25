#!/usr/bin/env python3
"""Select subject finds the same thing whatever the crop, angle or rotation of the photo, and a prepared or second click
is quick (engine with AI and the models downloaded).

usage: test_segment_crop.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile
import time
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402

FLOWERS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../doc/sample-photos/Coneflowers.jpg")
X, Y = 0.52, 0.5                    # the flower in the middle, on the whole photo
tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.makedirs(tmp + "/photos")
shutil.copy(FLOWERS, tmp + "/photos/")
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)
models = eng.call("list_ai_models").result(30)
if models.is_error or not any(m.get("task") == "mask" and m.get("status") == "downloaded" for m in models.json):
    print("skipped: this engine has no AI, or the mask model is not downloaded")
    sys.stdout.flush()
    os._exit(0)


def call(tool, **args):
    r = eng.call(tool, imgid=1, **args).result(180)
    assert not r.is_error, r.text
    return r.json


def save(stack):
    r = eng.call("render", input={"imgid": 1}, stack=stack, width=64, height=64).result(60)
    assert not r.is_error, r.text


def click(x, y):
    t = time.monotonic()
    r = call("segment", points=[{"x": x, "y": y}])
    return r["matte"], r["area"], time.monotonic() - t


t = time.monotonic()
assert call("segment", prepare=True)["preparing"]
answered = time.monotonic() - t
t = time.monotonic()
eng.call("preview", imgid=1, size=400, format="jpeg", stack=[]).result(60)
drawn = time.monotonic() - t        # the engine is free for other things meanwhile
whole, area, first = click(X, Y)
assert 0.01 < area < 0.03, area
again, _a, second = click(X, Y)
assert again == whole and second < 0.6 * (first + drawn + answered), (first, second)

save([{"operation": "crop", "enabled": True, "params": {"cx": 0.3, "cy": 0.3, "cw": 0.8, "ch": 0.9}}])
matte, a, _t = click((X - 0.3) / 0.5, (Y - 0.3) / 0.6)
assert abs(a - area) < 0.002, ("cropped", a, area)

# from the start, with the crop, an angle and a turn in place: nothing kept from before
eng.close()
eng = Engine(tmp + "/cfg", sys.argv[1])
matte, a, _t = click((X - 0.3) / 0.5, (Y - 0.3) / 0.6)
assert abs(a - area) < 0.002, ("cropped, fresh", a, area)
save([{"operation": "crop", "enabled": False}, {"operation": "ashift", "enabled": True, "params": {"rotation": 4.0}}])
matte, a, _t = click(X, Y)          # close to the middle: the flower is still there
assert abs(a - area) < 0.002, ("straightened", a, area)
eng.close()
print("segment crop ok: prepared in %.2f s, first click %.1f s, second %.1f s" % (answered, first, second))
