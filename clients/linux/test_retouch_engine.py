#!/usr/bin/env python3
"""Spot removal through a real engine: a clone spot copies the source over the target, and reads back from the history.

usage: test_retouch_engine.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402
from test_masks_engine import rows  # noqa: E402


def band(eng, imgid, lo, hi, stack=None):
    r = eng.call("preview", imgid=imgid, size=400, **({"stack": stack} if stack else {})).result(120)
    assert not r.is_error, r.text
    v = rows(r.image_bytes)
    a, b = int(len(v) * lo), int(len(v) * hi)
    return sum(v[a:b]) / (b - a)


def main(binary, image):
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copy(image, os.path.join(tmp, "a.jpg"))
        eng = Engine(os.path.join(tmp, "cfg"), binary)
        try:
            eng.call("import_images", folder=tmp).result(120)
            imgid = eng.call("list_images").result(30).json[0]["imgid"]
            low0, top0 = band(eng, imgid, 0.7, 0.9), band(eng, imgid, 0.05, 0.25)
            spot = {"target": [0.5, 0.8], "source": [0.5, 0.15], "radius": 0.18, "feather": 0.02, "algo": "clone"}
            entry = {"operation": "retouch", "spots": [spot]}
            low1, top1 = band(eng, imgid, 0.7, 0.9, [entry]), band(eng, imgid, 0.05, 0.25, [entry])
            print("low %.1f -> %.1f, top %.1f -> %.1f" % (low0, low1, top0, top1))
            assert low1 - low0 > 8, "the cloned bright patch lands on the target"
            assert abs(top1 - top0) < 2, "the source is left alone"
            bad = {"operation": "retouch", "spots": [{"target": [0.5, 0.8], "algo": "clone"}]}
            r = eng.call("preview", imgid=imgid, size=64, stack=[bad]).result(60)
            assert r.is_error, "a clone without a source is refused"
            eng.call("render", input={"imgid": imgid}, width=64, height=64, stack=[entry]).result(120)
            hist = eng.call("get_history", imgid=imgid).result(30).json
            rt = [h for h in hist if h["operation"] == "retouch" and h.get("enabled") and h.get("spots")]
            assert rt, hist
            back = rt[-1]["spots"][0]
            assert back["algo"] == "clone" and abs(back["source"][1] - 0.15) < 1e-5 and abs(back["target"][0] - 0.5) < 1e-5, back
            assert abs(back["radius"] - 0.18) < 1e-5, back
            heal = dict(entry, spots=[dict(spot, algo="heal")])
            low2 = band(eng, imgid, 0.7, 0.9, [heal])
            print("heal %.1f (clone %.1f, none %.1f)" % (low2, low1, low0))
            assert low1 - low2 > 5, "healing blends into the surroundings instead of pasting the bright source"
        finally:
            eng.close()
    print("retouch ok")


if __name__ == "__main__":
    main(*sys.argv[1:3])
