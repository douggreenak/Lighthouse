#!/usr/bin/env python3
"""Brush masks through a real engine: a stroke lifts only the part of the picture it covers, and reads back.

usage: test_brush_engine.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402
from test_masks_engine import halves  # noqa: E402


def preview(eng, imgid, stack=None):
    r = eng.call("preview", imgid=imgid, size=400, **({"stack": stack} if stack else {})).result(120)
    assert not r.is_error, r.text
    return halves(r.image_bytes)


def main(binary, image):
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copy(image, os.path.join(tmp, "a.jpg"))
        eng = Engine(os.path.join(tmp, "cfg"), binary)
        try:
            eng.call("import_images", folder=tmp).result(120)
            imgid = eng.call("list_images").result(30).json[0]["imgid"]
            top0, bottom0 = preview(eng, imgid)
            stroke = {"type": "brush", "points": [[0.1, 0.1], [0.5, 0.12], [0.9, 0.1]],
                      "size": 0.1, "hardness": 0.8, "density": 1.0}
            local = {"operation": "exposure", "multi_priority": 1, "create": True, "params": {"exposure": 2.0},
                     "mask": {"shapes": [stroke], "opacity": 100}}
            top1, bottom1 = preview(eng, imgid, [local])
            print("top %.1f -> %.1f, bottom %.1f -> %.1f" % (top0, top1, bottom0, bottom1))
            assert top1 - top0 > 8 and abs(bottom1 - bottom0) < 2, "the stroke lights only the top"
            # a single dab is allowed too
            dab = dict(local, mask={"shapes": [dict(stroke, points=[[0.5, 0.1]])], "opacity": 100})
            top2, bottom2 = preview(eng, imgid, [dab])
            assert top2 - top0 > 2 and abs(bottom2 - bottom0) < 2, (top2, bottom2)
            bad = dict(local, mask={"shapes": [dict(stroke, points=[])], "opacity": 100})
            r = eng.call("preview", imgid=imgid, size=64, stack=[bad]).result(60)
            assert r.is_error, "an empty stroke is refused"
            eng.call("render", input={"imgid": imgid}, width=64, height=64, stack=[local]).result(120)
            hist = eng.call("get_history", imgid=imgid).result(30).json
            inst = [h for h in hist if h["operation"] == "exposure" and h.get("multi_priority") == 1 and "mask" in h]
            assert inst, hist
            sh = inst[-1]["mask"]["shapes"][0]
            assert sh["type"] == "brush" and len(sh["points"]) == 3, sh
            assert abs(sh["points"][1][0] - 0.5) < 1e-5 and abs(sh["size"] - 0.1) < 1e-5, sh
            assert abs(sh["hardness"] - 0.8) < 1e-5, sh
        finally:
            eng.close()
    print("brush ok")


if __name__ == "__main__":
    main(*sys.argv[1:3])
