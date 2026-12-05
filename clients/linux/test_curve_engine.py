#!/usr/bin/env python3
"""A tone curve through the engine: a lifted curve brightens, a bad curve is refused, and it reads back.

usage: test_curve_engine.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402


def stack(nodes, kind="monotone"):
    return [{"operation": "rgbcurve", "params": {}, "curve": {"channel": 0, "type": kind, "nodes": nodes}}]


def main(binary, image):
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copy(image, os.path.join(tmp, "a.jpg"))
        eng = Engine(os.path.join(tmp, "cfg"), binary)
        try:
            eng.call("import_images", folder=tmp).result(120)
            imgid = eng.call("list_images").result(30).json[0]["imgid"]

            def size_of(nodes):
                r = eng.call("preview", imgid=imgid, size=200, stack=stack(nodes)).result(120)
                assert not r.is_error, r.text
                return len(r.image_bytes)

            flat = size_of([[0, 0], [1, 1]])
            lifted = size_of([[0, 0], [0.5, 0.8], [1, 1]])
            assert flat != lifted, "the curve changed nothing"

            for bad in ([[0, 0]], [[0, 0], [0, 1]], [[0, 0], [1.5, 1]], [[0.6, 0], [0.4, 1]]):
                r = eng.call("render", input={"imgid": imgid}, width=64, height=64, stack=stack(bad)).result(60)
                assert r.is_error, bad

            r = eng.call("render", input={"imgid": imgid}, width=64, height=64,
                         stack=stack([[0, 0], [0.25, 0.4], [0.75, 0.7], [1, 1]], "catmull")).result(120)
            assert not r.is_error, r.text
            hist = eng.call("get_history", imgid=imgid).result(30).json
            curves = [h for h in hist if h["operation"] == "rgbcurve"][-1]["curves"]
            assert curves[0]["type"] == "catmull" and len(curves[0]["nodes"]) == 4, curves
            assert abs(curves[0]["nodes"][1][1] - 0.4) < 1e-6, curves

            # independent channels: a lifted red curve alone is not the same picture as the linked lift
            lift = [[0, 0], [0.5, 0.8], [1, 1]]
            red = [{"operation": "rgbcurve", "params": {}, "curve": [
                {"channel": 0, "mode": "independent", "nodes": lift}, {"channel": 1, "nodes": [[0, 0], [1, 1]]},
                {"channel": 2, "nodes": [[0, 0], [1, 1]]}]}]
            r1 = eng.call("preview", imgid=imgid, size=200, stack=red).result(120)
            assert not r1.is_error, r1.text
            assert len(r1.image_bytes) != lifted and r1.image_bytes != eng.call(
                "preview", imgid=imgid, size=200, stack=stack(lift)).result(120).image_bytes, "red-only equals linked"
            assert not eng.call("render", input={"imgid": imgid}, width=64, height=64, stack=red).result(120).is_error
            hist = eng.call("get_history", imgid=imgid).result(30).json
            curves = [h for h in hist if h["operation"] == "rgbcurve"][-1]["curves"]
            assert len(curves) == 3 and curves[0]["mode"] == "independent", curves
            # the client's own entry for the three channels is its own instance, read back by the client's parser
            from lighthouse_gtk import curve as cm
            ent = cm.channels_entry({"red": (lift, "monotone"), "green": (cm.IDENTITY, "monotone"),
                                     "blue": ([[0, 0], [0.5, 0.3], [1, 1]], "monotone")})
            assert not eng.call("render", input={"imgid": imgid}, width=64, height=64, stack=[ent]).result(120).is_error
            back = cm.channels_from_history(eng.call("get_history", imgid=imgid).result(30).json)
            assert abs(back["red"][0][1][1] - 0.8) < 1e-5 and abs(back["blue"][0][1][1] - 0.3) < 1e-5, back
            bad = [{"operation": "rgbcurve", "params": {}, "curve": {"mode": "sideways", "nodes": lift}}]
            assert eng.call("render", input={"imgid": imgid}, width=64, height=64, stack=bad).result(60).is_error
        finally:
            eng.close()
    print("curve ok")


if __name__ == "__main__":
    main(*sys.argv[1:3])
