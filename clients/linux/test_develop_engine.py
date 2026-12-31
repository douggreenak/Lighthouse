#!/usr/bin/env python3
"""Every develop slider, driven through a real engine.

usage: test_develop_engine.py ENGINE_BINARY IMAGE

Each slider is moved away from neutral on its own; the engine must accept the
stack and the preview must differ from the untouched one. A slider that does
nothing, or an engine field that does not exist, fails here rather than
showing up as a dead control.
"""
import os
import sys
import tempfile
import shutil

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.develop import (ALL, neutral_values, stack_for,  # noqa: E402
                                    values_from_history, LOCAL_ONLY)
from lighthouse_gtk.engine import Engine  # noqa: E402


# sliders that only matter once another one in the module is away from neutral
DRIVER = {"sharpen.radius": "sharpen.amount",
          "nlmeans.chroma": "nlmeans.luma",
          "graduatednd.rotation": "graduatednd.density",
          "graduatednd.offset": "graduatednd.density",
          "graduatednd.hardness": "graduatednd.density",
          "vignette.scale": "vignette.brightness",
          "vignette.falloff_scale": "vignette.brightness",
          "sharpen.threshold": "sharpen.amount",
          "nlmeans.radius": "nlmeans.luma",
          "cacorrectrgb.radius": "cacorrectrgb.strength"}
# sharpening and noise reduction scale with the output size and skip small
# previews, so they are only visible at a large one
BIG = {"sharpen", "nlmeans"}


def far_value(s):
    # two thirds of the way to the far end from neutral, so a slider whose
    # neutral is at an end still moves
    far = s.hi if abs(s.hi - s.neutral) >= abs(s.neutral - s.lo) else s.lo
    return s.neutral + (far - s.neutral) * 0.66


def main(binary, image):
    with tempfile.TemporaryDirectory() as tmp:
        photos = os.path.join(tmp, "p")
        os.makedirs(photos)
        shutil.copy(image, os.path.join(photos, "a.jpg"))
        eng = Engine(os.path.join(tmp, "cfg"), binary)
        try:
            eng.call("import_images", folder=photos).result(120)
            imgid = eng.call("list_images").result(30).json[0]["imgid"]

            def preview(values, size):
                r = eng.call("preview", imgid=imgid, size=size,
                             stack=stack_for(values)).result(120)
                assert not r.is_error, r.text
                return r.image_bytes

            by_key = {s.key: s for s in ALL}
            dead = []
            for s in ALL:
                if s in LOCAL_ONLY:     # only a mask offers it: test_blur_mask.py
                    continue
                size = 1600 if s.op in BIG else 256
                base = neutral_values()
                if s.key in DRIVER:
                    d = by_key[DRIVER[s.key]]
                    base[d.key] = far_value(d)
                moved = dict(base)
                moved[s.key] = far_value(s)
                if preview(moved, size) == preview(base, size):
                    dead.append(s.key)
            assert not dead, "sliders with no visible effect: %s" % dead

            # what is committed must read back as the same slider positions,
            # or reopening a photo would show different values than were set
            want = {s.key: far_value(s) for s in ALL if s not in LOCAL_ONLY}
            r = eng.call("render", input={"imgid": imgid}, width=64, height=64,
                         stack=stack_for(want)).result(120)
            assert not r.is_error, r.text
            got = values_from_history(eng.call("get_history", imgid=imgid).result(30).json)
            off = {k: (want[k], got[k]) for k in want
                   if abs(want[k] - got[k]) > 1e-3 * max(1.0, abs(want[k]))}
            assert not off, "history did not read back (want, got): %s" % off

            # every end of every slider, and a step either side of its middle, must be something the engine saves: one
            # value out of a module's range gets the whole stack refused, and every other change with it (issue 380)
            refused = []
            for s in ALL:
                for v in (s.lo, s.hi, s.neutral - s.step, s.neutral + s.step):
                    if not s.lo <= v <= s.hi or s.is_neutral(v):
                        continue
                    stack = stack_for({s.key: v}) if s not in LOCAL_ONLY else \
                        [{"operation": s.op, "params": {s.field: s.engine(v)}}]
                    r = eng.call("commit_edit", imgid=imgid, stack=stack).result(120)
                    if r.is_error:
                        refused.append((s.key, v, r.text))
            assert not refused, "positions the engine refuses: %s" % refused
        finally:
            eng.close()
    print("develop sliders ok (%d)" % len(ALL))


if __name__ == "__main__":
    main(*sys.argv[1:3])
