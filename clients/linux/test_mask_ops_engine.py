#!/usr/bin/env python3
"""Brush masks through a real engine: a stroke marked "op": "subtract" takes away what was painted before it, "strengthen"
makes overlapping strokes add up, and both come back from the history.

usage: test_mask_ops_engine.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402
from test_masks_engine import rows  # noqa: E402  (its decoder: mean brightness per row)


def stroke(x0, x1, y, size, op="add", density=1.0):
    pts = [[x0 + (x1 - x0) * i / 20, y] for i in range(21)]
    s = {"type": "brush", "points": pts, "size": size, "hardness": 1.0, "density": density}
    if op != "add":
        s["op"] = op
    return s


def entry(shapes, strengthen=False):
    m = {"shapes": shapes, "opacity": 100}
    if strengthen:
        m["strengthen"] = True
    return {"operation": "exposure", "multi_priority": 1, "create": True, "params": {"exposure": 2.0}, "mask": m}


def main(binary, image):
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copy(image, os.path.join(tmp, "a.jpg"))
        eng = Engine(os.path.join(tmp, "cfg"), binary)
        try:
            eng.call("import_images", folder=tmp).result(120)
            imgid = eng.call("list_images").result(30).json[0]["imgid"]

            def lum(stack):
                r = eng.call("preview", imgid=imgid, size=400, format="png", stack=stack).result(120)
                assert not r.is_error, r.text
                return rows(r.image_bytes)

            base = lum(None)
            n = len(base)
            band = range(int(n * 0.45), int(n * 0.55))
            mean = lambda r: sum(r[i] for i in band) / len(band)
            # painting a band changes its rows, and only them
            added = lum([entry([stroke(0.1, 0.9, 0.5, 0.05)])])
            assert mean(added) - mean(base) > 8, (mean(added), mean(base))
            away = [i for i in range(n) if abs(i - n / 2) > n * 0.2]
            assert max(abs(added[i] - base[i]) for i in away) < 3, "only the band changes"
            # a subtract stroke across the whole band takes it away again
            gone = lum([entry([stroke(0.1, 0.9, 0.5, 0.05), stroke(0.05, 0.95, 0.5, 0.2, "subtract")])])
            print("base %.1f added %.1f gone %.1f" % (mean(base), mean(added), mean(gone)), flush=True)
            assert abs(mean(gone) - mean(base)) < 5, (mean(gone), mean(base))
            # a subtract stroke painted first has nothing to take from; one painted after an add is not undone by a later add
            first = lum([entry([stroke(0.05, 0.95, 0.5, 0.2, "subtract"), stroke(0.1, 0.9, 0.5, 0.05)])])
            assert mean(first) - mean(base) > 8, "erasing before painting changes nothing"
            again = lum([entry([stroke(0.1, 0.9, 0.5, 0.05), stroke(0.05, 0.95, 0.5, 0.2, "subtract"),
                                stroke(0.1, 0.9, 0.5, 0.05)])])
            assert mean(again) - mean(base) > 8, "painting after erasing paints again"
            # overlapping strokes: the stronger of the two by default, their sum when strengthened
            half = [stroke(0.1, 0.9, 0.5, 0.05, density=0.5)]
            once = mean(lum([entry(half)])) - mean(base)
            twice = mean(lum([entry(half + half)])) - mean(base)
            strong = mean(lum([entry(half + half, strengthen=True)])) - mean(base)
            assert abs(twice - once) < 1.5, (once, twice)
            assert strong > once * 1.15, (once, strong)

            # the history gives back both
            eng.call("render", input={"imgid": imgid}, width=64, height=64,
                     stack=[entry([stroke(0.1, 0.9, 0.5, 0.05), stroke(0.4, 0.6, 0.5, 0.1, "subtract")], True)]).result(120)
            hist = eng.call("get_history", imgid=imgid).result(30).json
            m = [h for h in hist if h["operation"] == "exposure" and h.get("multi_priority") == 1 and "mask" in h][-1]["mask"]
            assert [s.get("op", "add") for s in m["shapes"]] == ["add", "subtract"], m["shapes"]
            assert m.get("strengthen") is True, m
        finally:
            eng.close()
    print("mask ops ok")


if __name__ == "__main__":
    main(*sys.argv[1:3])
