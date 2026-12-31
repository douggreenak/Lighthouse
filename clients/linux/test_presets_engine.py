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
from lighthouse_gtk.presets import parse_list, revert_call  # noqa: E402


def data_folder_elsewhere(binary, tmp):
    """The data folder of a Mac app is not in the share folder the engine was built for: its presets must still be found."""
    data = os.path.realpath(os.path.join(os.path.dirname(os.path.realpath(binary)), "..", "share", "darktable"))
    own = os.path.join(tmp, "data")
    os.makedirs(os.path.join(own, "styles"))
    for n in os.listdir(data):
        if n != "styles":
            os.symlink(os.path.join(data, n), os.path.join(own, n))
    one = "darktable_examples_colors_sepia.dtstyle"
    src = os.path.join(data, "styles", one)
    if not os.path.exists(src):
        src = next(os.path.join(data, "styles", n) for n in sorted(os.listdir(os.path.join(data, "styles"))) if n.endswith(".dtstyle"))
    shutil.copy(src, os.path.join(own, "styles", one))
    eng = Engine(os.path.join(tmp, "cfg2"), binary, ("--datadir", own))
    try:
        assert eng.call("list_styles").result(60).json["total"] == 1, "the presets were read from another data folder"
    finally:
        eng.close()


def main(binary, image):
    with tempfile.TemporaryDirectory() as tmp:
        data_folder_elsewhere(binary, tmp)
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

            # adjusted, undone and adjusted again, a preset holds what the photo looks like now, once (issue 324)
            eng.call("reset_history", imgid=a).result(60)
            for ev, contrast in ((0.3, 0), (0.3, 0.2), (0.5, 0.2), (0.5, -0.1), (0.6, -0.1)):
                v = neutral_values()
                v["exposure.exposure"], v["colorbalancergb.contrast"] = ev, contrast * 100
                assert not eng.call("commit_edit", imgid=a, stack=stack_for(v, set())).result(60).is_error
            assert not eng.call("save_style", name="Lighthouse once", description="", imgid=a).result(30).is_error
            eng.call("reset_history", imgid=b).result(60)
            assert not eng.call("apply_style", name="Lighthouse once", imgids=[b]).result(60).is_error
            history = eng.call("get_history", imgid=b).result(30).json
            instances = [(m["operation"], m.get("multi_priority", 0)) for m in history]
            assert {i for i in instances if i[0] in ("exposure", "colorbalancergb")} \
                == {("exposure", 0), ("colorbalancergb", 0)}, instances
            got = values_from_history(history)
            assert abs(got["exposure.exposure"] - 0.6) < 0.01 and abs(got["colorbalancergb.contrast"] + 10) < 0.5, got
            eng.call("reset_history", imgid=b).result(60)
            assert not eng.call("apply_style", name="Lighthouse test look", imgids=[b]).result(60).is_error
            got = values_from_history(eng.call("get_history", imgid=b).result(30).json)

            # a built-in style adds modules that have no slider; reverting must remove them
            n = len(eng.call("get_history", imgid=b).result(30).json)
            built = next(p for p in presets if p.built_in)
            assert not eng.call("apply_style", name=built.name, imgids=[b]).result(60).is_error
            grown = len(eng.call("get_history", imgid=b).result(30).json)
            assert grown > n, "the built-in style added nothing to test with"
            stack = stack_for(got, {"exposure"})
            tool, args = revert_call(n, stack)
            args["input"] = {"imgid": b}
            assert not eng.call(tool, **args).result(60).is_error
            after = len(eng.call("get_history", imgid=b).result(30).json)
            # the stack itself may be written back as an entry or two, so not exactly n
            assert n <= after < grown, (n, grown, after, stack)
            assert values_from_history(eng.call("get_history", imgid=b).result(30).json)[
                "exposure.exposure"] > 0.9
        finally:
            eng.close()
    print("presets engine test ok")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
