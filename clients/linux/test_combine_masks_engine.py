#!/usr/bin/env python3
"""Masks combined with each other: every pair of kinds is added, taken away and overlapped, the brightened spots are
where they belong, and the mask reads back from the history as it was saved.

usage: test_combine_masks_engine.py ENGINE_BINARY
"""
import io
import os
import random
import sys
import tempfile
import tmpclean  # noqa: F401

import cairo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import local  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

W, H = 900, 600
# left half, top half, and a disc around the middle: four spots tell them apart
LEFT = {"type": "raster", "matte": "left.png"}
TOP = {"type": "gradient", "anchor": [0.5, 0.5], "rotation": 0, "compression": 0.02, "curvature": 0.0}
DISC = {"type": "ellipse", "center": [0.5, 0.5], "radius": [0.2, 0.2], "rotation": 90.0, "border": 0.01}
STROKE = {"type": "brush", "points": [[0.1, 0.5], [0.9, 0.5]], "size": 0.08, "hardness": 1.0, "density": 1.0}
INSIDE = {
    "left": lambda x, y: x < 0.5,
    "top": lambda x, y: y < 0.5,
    "disc": lambda x, y: (x - 0.5) ** 2 + ((y - 0.5) * H / W) ** 2 < 0.13 ** 2,
    "stroke": lambda x, y: 0.1 <= x <= 0.9 and abs(y - 0.5) * H / W < 0.08,
}
SHAPES = {"left": LEFT, "top": TOP, "disc": DISC, "stroke": STROKE}
SPOTS = [(x, y) for x in (0.04, 0.3, 0.46, 0.54, 0.7, 0.96) for y in (0.05, 0.25, 0.46, 0.54, 0.75, 0.95)]


def expected(parts, x, y):
    on = False
    for i, (name, op) in enumerate(parts):
        here = INSIDE[name](x, y)
        on = here if i == 0 else on or here if op is None else on and not here if op == "subtract" else on and here
    return on


def shapes(parts):
    return [dict(SHAPES[name], **({"op": op} if op else {})) for name, op in parts]


def light(png):
    s = cairo.ImageSurface.create_from_png(io.BytesIO(png))
    data, stride, w, h = s.get_data(), s.get_stride(), s.get_width(), s.get_height()
    return [data[int(y * h) * stride + int(x * w) * 4 + 1] for x, y in SPOTS]


def entry(parts, **mask):
    return {"operation": "exposure", "multi_priority": 1, "create": True, "params": {"exposure": 1.5},
            "mask": dict({"shapes": shapes(parts), "opacity": 100}, **mask)}


def main(binary):
    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(tmp + "/photos")
        gray = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H)
        c = cairo.Context(gray)
        c.set_source_rgb(0.4, 0.4, 0.4)
        c.paint()
        gray.write_to_png(tmp + "/photos/gray.png")
        eng = Engine(tmp + "/cfg", binary)
        try:
            eng.call("import_images", folder=tmp + "/photos").result(120)
            imgid = eng.call("list_images").result(30).json[0]["imgid"]
            os.makedirs(tmp + "/cfg/lighthouse-mattes", exist_ok=True)
            matte = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H)
            c = cairo.Context(matte)
            c.set_source_rgb(1, 1, 1)
            c.rectangle(0, 0, W / 2, H)
            c.fill()
            matte.write_to_png(tmp + "/cfg/lighthouse-mattes/left.png")

            def look(parts, **mask):
                r = eng.call("preview", imgid=imgid, size=W, stack=[entry(parts, **mask)]).result(120)
                assert not r.is_error, (parts, r.text)
                return light(r.image_bytes)
            dark = light(eng.call("preview", imgid=imgid, size=W).result(120).image_bytes)[0]
            cases = [[(a, None), (b, op)] for a in SHAPES for b in SHAPES if a != b for op in (None, "subtract", "intersect")]
            cases += [[("left", None), ("top", "intersect"), ("stroke", "subtract"), ("disc", None)],
                      [("top", None), ("disc", "subtract"), ("left", "intersect")],
                      [("disc", None), ("left", None), ("top", "intersect")]]
            # more turns than groups may nest: painting and erasing by turns, and all three by chance
            rnd = random.Random(262)
            cases += [[("left", None)] + [(rnd.choice(list(SHAPES)), rnd.choice(ops)) for _ in range(n)]
                      for n in (9, 12, 24, 39) for ops in ((None, "subtract"), (None, None, "subtract", "intersect"))]
            cases += [[("stroke", None if n % 2 == 0 else "subtract") for n in range(40)], [("top", None if n % 2 else "subtract") for n in range(1, 20)]]
            bad = []
            for parts in cases:
                for invert in (False, True):
                    got = look(parts, invert=invert)
                    for (x, y), v in zip(SPOTS, got):
                        if (v > dark + 25) != (expected(parts, x, y) != invert):
                            bad.append((parts, invert, (x, y), v))
            for b in bad[:12]:
                print("wrong:", b)
            assert not bad, "%d spots wrong" % len(bad)

            # as saved, so read back
            for parts in cases[-13:] + [c for c in cases if c[0][0] == "left"]:
                r = eng.call("commit_edit", imgid=imgid, stack=[entry(parts)]).result(120)
                assert not r.is_error, r.text
                hist = eng.call("get_history", imgid=imgid).result(30).json
                hist = hist["history"] if isinstance(hist, dict) else hist
                mask = [h for h in hist if h["operation"] == "exposure" and h.get("multi_priority") == 1][-1]["mask"]
                back = [(s["type"], s.get("op")) for s in mask["shapes"]]
                assert back == [(SHAPES[n]["type"], op) for n, op in parts], (parts, back)
                saved = light(eng.call("preview", imgid=imgid, size=W).result(120).image_bytes)
                again = light(eng.call("preview", imgid=imgid, size=W, stack=[dict(entry(parts), mask=mask)]).result(120).image_bytes)
                assert max(abs(a - b) for a, b in zip(saved, again)) <= 1, (parts, saved, again)

            # the same through the app's own model: what is saved is what loads, and the brush erases from a selection
            made = local.Adjustment(1, dict(LEFT), values={"exposure.exposure": 1.5}, invert=True)
            assert made.combine("add", DISC) and made.combine("subtract", TOP)
            painted = made.combine("add", local.default_shape("brush")).shape
            for y in (0.2, 0.3):
                local.begin_stroke(painted)
                painted["points"] += [[0.6, y], [0.8, y]]
            local.begin_stroke(made.eraser().shape)
            made.eraser().shape["points"] += [[0.1, 0.8], [0.3, 0.8]]
            made.refine = dict(local.default_shape("luminance"), range=[0.0, 1.0], op="intersect")
            assert made.combine("add", TOP) and made.combine("add", TOP) is None, "four at most"
            made.parts.pop()
            r = eng.call("commit_edit", imgid=imgid, stack=local.stack([made])).result(120)
            assert not r.is_error, r.text
            (back,) = local.from_history(eng.call("get_history", imgid=imgid).result(30).json)
            assert (back.kind, back.invert, back.refine["op"]) == ("raster", True, "intersect"), back
            assert [(p.op, p.kind) for p in back.parts] == [("add", "ellipse"), ("subtract", "gradient"), ("add", "brush")], back.parts
            assert len(local.strokes(back.parts[2].shape)) == 2 and len(local.strokes(back.erase)) == 1, back
            sent, again = (light(eng.call("preview", imgid=imgid, size=W, stack=local.stack([a])).result(120).image_bytes)
                           for a in (made, back))
            assert max(abs(a - b) for a, b in zip(sent, again)) <= 1, (sent, again)

            hole = local.Adjustment(1, dict(LEFT), values={"exposure.exposure": 1.5})
            brush = hole.eraser().shape
            brush.update(size=0.1, hardness=1.0)
            local.begin_stroke(brush)
            brush["points"] += [[0.3, 0.25], [0.31, 0.25]]
            got = dict(zip(SPOTS, light(eng.call("preview", imgid=imgid, size=W, stack=local.stack([hole])).result(120).image_bytes)))
            assert got[(0.3, 0.25)] < dark + 5 and got[(0.3, 0.75)] > dark + 25, got
        finally:
            eng.close()
    print("combine masks ok: %d combinations" % len(cases))


if __name__ == "__main__":
    main(sys.argv[1])
