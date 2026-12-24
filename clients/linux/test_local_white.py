#!/usr/bin/env python3
"""Temperature inside a mask: neutral changes nothing (no second white balance), warmer is warmer (engine only).

usage: test_local_white.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import local  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.makedirs(tmp + "/photos")
shutil.copy(sys.argv[2], tmp + "/photos/a.jpg")
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)
imgid = eng.call("list_images").result(30).json[0]["imgid"]


def stats(temp, tint=0.0):
    entry = {"operation": "channelmixerrgb", "multi_priority": 1, "create": True,
             "params": dict(local.FIXED["channelmixerrgb"], rel_temperature=temp, rel_tint=tint),
             "mask": {"shapes": [{"type": "gradient", "anchor": [0.5, 1.0], "rotation": 0, "compression": 0.01}]}}
    res = eng.call("image_stats", input={"imgid": imgid}, width=300, height=300, stack=[entry]).result(120)
    assert not res.is_error, res.text
    return res.json


def means(s):
    return [s["channels"][c]["mean"] for c in ("r", "g", "b")] if "channels" in s else s


off = eng.call("image_stats", input={"imgid": imgid}, width=300, height=300).result(120).json
neutral, warm, cool = stats(6500), stats(9000), stats(4500)
off, neutral, warm, cool = means(off), means(neutral), means(warm), means(cool)
assert all(abs(a - b) < 4 for a, b in zip(off, neutral)), (off, neutral)
assert warm[0] > neutral[0] + 5 and warm[2] < neutral[2] - 5, (neutral, warm)
assert cool[0] < neutral[0] - 5 and cool[2] > neutral[2] + 5, (neutral, cool)


def full(values):
    a = local.Adjustment(1, {"type": "ellipse", "center": [0.5, 0.5], "radius": [1.0, 1.0], "rotation": 90.0, "border": 0.01},
                         values=values)
    res = eng.call("render", input={"imgid": imgid}, width=2000, height=2000, stack=local.stack([a])).result(120)
    assert not res.is_error, res.text
    eng.call("reset_history", imgid=imgid).result(60)
    return res.image_bytes


eng.call("reset_history", imgid=imgid).result(60)
plain = eng.call("render", input={"imgid": imgid}, width=2000, height=2000).result(120).image_bytes
eng.call("reset_history", imgid=imgid).result(60)
for key, value in (("sharpen.amount", 150), ("nlmeans.luma", 100), ("nlmeans.chroma", 100)):
    assert full({key: value}) != plain, key + " has no effect inside a mask"
eng.close()
shutil.rmtree(tmp, ignore_errors=True)
print("local white balance ok")
