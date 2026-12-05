#!/usr/bin/env python3
"""Local adjustments (local.py) against a real engine: save, read back, edit, remove.

usage: test_local_engine.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import local  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402


def send(eng, imgid, adjustments):
    entries = local.stack(adjustments)
    r = eng.call("render", input={"imgid": imgid}, width=64, height=64, stack=entries).result(120)
    assert not r.is_error, r.text
    for a in adjustments:
        a.commit([e for e in entries if e["multi_priority"] == a.k])


def main(binary, image):
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copy(image, os.path.join(tmp, "a.jpg"))
        eng = Engine(os.path.join(tmp, "cfg"), binary)
        try:
            eng.call("import_images", folder=tmp).result(120)
            imgid = eng.call("list_images").result(30).json[0]["imgid"]
            assert local.from_history(eng.call("get_history", imgid=imgid).result(30).json) == []

            a = local.new_adjustment([], "gradient")
            a.values.update({"exposure.exposure": 1.5, "shadhi.shadows": 25.0})
            a.shape.update(rotation=180.0, anchor=[0.5, 0.4])
            b = local.new_adjustment([a], "ellipse")
            b.values["colorbalancergb.saturation_global"] = -40.0
            b.invert = True
            assert (a.k, b.k) == (1, 2)
            send(eng, imgid, [a, b])

            back = local.from_history(eng.call("get_history", imgid=imgid).result(30).json)
            assert [x.k for x in back] == [1, 2], back
            a2, b2 = back
            assert abs(a2.value("exposure.exposure") - 1.5) < 0.01 and abs(a2.value("shadhi.shadows") - 25) < 0.6, a2.values
            assert a2.kind == "gradient" and a2.shape["rotation"] == 180.0 and abs(a2.shape["anchor"][1] - 0.4) < 1e-6
            assert b2.kind == "ellipse" and b2.invert is True and abs(b2.value("colorbalancergb.saturation_global") + 40) < 0.6, b2
            assert abs(b2.shape["radius"][0] - 0.25) < 1e-6

            # edit one slider back to neutral: the module is switched off, the other adjustment is untouched
            a2.values["shadhi.shadows"] = 0.0
            send(eng, imgid, [a2, b2])
            again = local.from_history(eng.call("get_history", imgid=imgid).result(30).json)
            assert [x.k for x in again] == [1, 2] and "shadhi" not in again[0].active_ops, again

            # removing an adjustment takes it out of the picture and out of the list
            b2.removed = True
            send(eng, imgid, [a2, b2])
            final = local.from_history(eng.call("get_history", imgid=imgid).result(30).json)
            assert [x.k for x in final] == [1], final
            # the global sliders never see the local instances
            from lighthouse_gtk.develop import neutral_values, values_from_history
            assert values_from_history(eng.call("get_history", imgid=imgid).result(30).json) == neutral_values()
        finally:
            eng.close()
    print("local ok")


if __name__ == "__main__":
    main(*sys.argv[1:3])
