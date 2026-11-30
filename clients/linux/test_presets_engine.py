#!/usr/bin/env python3
"""Presets through a real engine: save one from an edited photo, apply it to another.

usage: test_presets_engine.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.develop import neutral_values, stack_for, values_from_history  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402
from lighthouse_gtk.presets import parse_list  # noqa: E402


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
            listed = eng.call("list_styles", limit=2000).result(30).json
            presets = parse_list(listed["styles"])
            assert presets and any(p.built_in for p in presets)

            values = neutral_values()
            values["exposure.exposure"] = 1.0
            stack = stack_for(values, set())
            assert eng.call("render", input={"imgid": a}, width=64, height=64,
                            stack=stack).result(60).is_error is False
            res = eng.call("save_style", name="Lighthouse test look", description="",
                           imgid=a).result(30)
            assert not res.is_error, res.text
            names = [p.name for p in parse_list(
                eng.call("list_styles", limit=2000).result(30).json["styles"])]
            assert "Lighthouse test look" in names

            assert values_from_history(eng.call("get_history", imgid=b).result(30).json) \
                == neutral_values()
            res = eng.call("apply_style", name="Lighthouse test look", imgids=[b]).result(60)
            assert not res.is_error, res.text
            got = values_from_history(eng.call("get_history", imgid=b).result(30).json)
            assert abs(got["exposure.exposure"] - 1.0) < 0.01, got["exposure.exposure"]
        finally:
            eng.close()
    print("presets engine test ok")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
