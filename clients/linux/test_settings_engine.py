#!/usr/bin/env python3
"""Copy settings from one photo and paste them onto another, through a real engine.

usage: test_settings_engine.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import curve  # noqa: E402
from lighthouse_gtk.develop import neutral_values, stack_for, values_from_history  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402
from lighthouse_gtk.settings import stack_from_history  # noqa: E402


def main(binary, image):
    with tempfile.TemporaryDirectory() as tmp:
        photos = os.path.join(tmp, "p")
        os.makedirs(photos)
        for n in ("a.jpg", "b.jpg"):
            shutil.copy(image, os.path.join(photos, n))
        eng = Engine(os.path.join(tmp, "cfg"), binary)
        try:
            eng.call("import_images", folder=photos).result(120)
            a, b = [i["imgid"] for i in eng.call("list_images").result(30).json][:2]
            values = neutral_values()
            values["exposure.exposure"] = 0.8
            values["colorequal.hue_red"] = 15
            assert not eng.call("render", input={"imgid": a}, width=64, height=64,
                                stack=stack_for(values, set())).result(60).is_error
            stack = stack_from_history(eng.call("get_history", imgid=a).result(30).json)
            ops = {e["operation"] for e in stack}
            assert "exposure" in ops, ops
            assert not ops & {"colorin", "colorout", "gamma", "flip"}, ops
            assert not eng.call("render", input={"imgid": b}, width=64, height=64,
                                stack=stack).result(60).is_error
            got = values_from_history(eng.call("get_history", imgid=b).result(30).json)
            assert abs(got["exposure.exposure"] - 0.8) < 0.01, got["exposure.exposure"]
            assert abs(got["colorequal.hue_red"] - 15) < 0.5, got["colorequal.hue_red"]

            # a source with a vignette, a tone curve and a healed spot used to get the whole paste refused (issue 325)
            eng.call("reset_history", imgid=b).result(60)
            extra = [{"operation": "vignette", "params": {"brightness": -0.5, "center.x": 0.2}, "enabled": True},
                     curve.entry([[0, 0], [0.4, 0.6], [1, 1]]),
                     curve.channels_entry({"red": ([[0, 0], [0.5, 0.3], [1, 1]], "monotone")}),
                     {"operation": "retouch", "params": {}, "enabled": True,
                      "spots": [{"target": [0.3, 0.3], "source": [0.5, 0.5], "radius": 0.03, "feather": 0.01, "algo": "heal"}]},
                     {"operation": "borders", "params": {}, "enabled": True}]
            r = eng.call("commit_edit", imgid=a, stack=extra).result(60)
            assert not r.is_error, r.text
            source = eng.call("get_history", imgid=a).result(30).json
            stack = stack_from_history(source)
            assert "retouch" not in {e["operation"] for e in stack}, "spots stay on their own photo"
            r = eng.call("commit_edit", imgid=b, stack=stack).result(60)
            assert not r.is_error, r.text
            there = eng.call("get_history", imgid=b).result(30).json

            def last(history, op, instance=0):
                return [m for m in history if m["operation"] == op and m.get("multi_priority", 0) == instance][-1]
            assert abs(last(there, "vignette")["fields"]["center.x"] - 0.2) < 1e-4, last(there, "vignette")
            for instance in (0, curve.CHANNEL_INSTANCE):
                assert last(there, "rgbcurve", instance)["curves"] == last(source, "rgbcurve", instance)["curves"]
            assert abs(values_from_history(there)["exposure.exposure"] - 0.8) < 0.01
        finally:
            eng.close()
    print("settings engine test ok")


if __name__ == "__main__":
    main(*sys.argv[1:3])
