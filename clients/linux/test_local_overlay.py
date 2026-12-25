#!/usr/bin/env python3
"""Mask handles: fitting, grabbing and dragging (pure), and the geometry against the real engine (with ENGINE IMAGE).

usage: test_local_overlay.py [ENGINE_BINARY IMAGE]
"""
import math
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import local, local_overlay as ov  # noqa: E402


def near(a, b, tol=1e-6):
    return abs(a - b) < tol


def pure():
    r = ov.fit_rect(400, 400, 300, 200)                 # a 3:2 picture fitted into a square
    assert near(r[2], 400) and near(r[3], 400 * 200 / 300) and near(r[1], (400 - r[3]) / 2), r
    assert ov.fit_rect(0, 10, 3, 2) == (0.0, 0.0, 0.0, 0.0)
    rect = (0, 0, 300, 200)

    g = local.default_shape("gradient")
    h = ov.handles(g, rect)
    assert near(h["anchor"][0], 150) and near(h["anchor"][1], 100)
    assert near(h["rotate"][0], 150) and near(h["rotate"][1], 100 - ov.ROTATE_REACH), "rotation 0 is full toward the top"
    assert ov.hit(g, rect, 152, 98) == "anchor" and ov.hit(g, rect, 10, 10) is None
    n = ov.nudge(g, 1, 0)
    assert near(n["anchor"][0], g["anchor"][0] + ov.NUDGE) and n["anchor"][1] == g["anchor"][1] and g["anchor"][0] != n["anchor"][0]
    assert near(ov.nudge(g, 1, 0, fine=True)["anchor"][0], g["anchor"][0] + ov.NUDGE / 5)
    assert ov.nudge(g, -1, 0, resize=True)["rotation"] == (g["rotation"] - ov.TURN) % 360
    assert ov.nudge(ov.nudge(g, -1, 0), -1, 0)["anchor"][0] >= 0
    edge = dict(g, anchor=[0.999, 0.5]); assert ov.nudge(edge, 1, 0)["anchor"][0] == 1.0, "stays on the picture"
    rad = local.default_shape("ellipse")
    big = ov.nudge(rad, 0, -1, resize=True)
    assert big["radius"][0] > rad["radius"][0] and big["radius"][1] > rad["radius"][1]
    assert ov.nudge(rad, 0, 1, resize=True)["radius"][0] < rad["radius"][0]
    br = local.default_shape("brush")
    assert ov.nudge(br, 1, 0) == br
    moved = ov.drag(g, "anchor", 30, 50, rect)
    assert near(moved["anchor"][0], 0.1) and near(moved["anchor"][1], 0.25) and g["anchor"] == [0.5, 0.5]
    assert ov.drag(g, "anchor", -50, 900, rect)["anchor"] == [0.0, 1.0], "clamped to the picture"
    turned = ov.drag(g, "rotate", 150 - 50, 100, rect)       # pointer to the left of the anchor: full toward the left
    assert near(turned["rotation"], 90), turned
    down = ov.drag(g, "rotate", 150, 100 + 50, rect)
    assert near(abs(down["rotation"]), 180), down

    e = local.default_shape("ellipse")                    # radius [0.25, 0.2], rotation 90
    h = ov.handles(e, rect)
    assert near(h["center"][0], 150)
    assert near(h["rx"][0], 150, 1e-4) and near(h["rx"][1], 100 + 0.25 * 200, 1e-4), "rotation 90: the first radius runs down"
    assert near(h["ry"][1], 100, 1e-4) and h["ry"][0] < 150, "the second radius runs across the first"
    big = ov.drag(e, "rx", 150, 100 + 80, rect)
    assert near(big["radius"][0], 0.4) and near(big["rotation"], 90), big
    tilt = ov.drag(e, "rx", 150 + 50, 100 + 50, rect)
    assert near(tilt["rotation"], 45), tilt
    wide = ov.drag(e, "ry", 150 + 60, 100, rect)
    assert near(wide["radius"][1], 0.3) or near(wide["radius"][1], 60 / 200), wide


def engine(binary, image):
    import shutil
    import tempfile
    from lighthouse_gtk.engine import Engine
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copy(image, os.path.join(tmp, "a.jpg"))
        eng = Engine(os.path.join(tmp, "cfg"), binary)
        try:
            eng.call("import_images", folder=tmp).result(120)
            imgid = eng.call("list_images").result(30).json[0]["imgid"]
            png = os.path.join(tmp, "p.png")

            def lit(shape, n=9):
                def grid(stack):
                    r = eng.call("preview", imgid=imgid, size=300, stack=stack).result(120)
                    open(png, "wb").write(r.image_bytes)
                    out = subprocess.check_output(["convert", png, "-colorspace", "Gray", "-scale", "%dx%d!" % (n, n),
                                                   "-depth", "8", "txt:-"]).decode()
                    v = [int(line.split("gray(")[1].split(")")[0]) for line in out.splitlines() if "gray(" in line]
                    return [v[i * n:(i + 1) * n] for i in range(n)]
                base = grid(None)
                lifted = grid([{"operation": "exposure", "multi_priority": 1, "create": True, "params": {"exposure": 3.0},
                                "mask": {"shapes": [shape], "opacity": 100}}])
                return [[b - a > 40 for a, b in zip(r0, r1)] for r0, r1 in zip(base, lifted)]

            # a gradient is full toward gradient_dir
            for rot in (0, 90, 180, 270):
                dx, dy = ov.gradient_dir(rot)
                m = lit({"type": "gradient", "anchor": [0.5, 0.5], "rotation": rot, "compression": 0.05, "curvature": 0.0})
                near_side = m[int(4 + dy * 3)][int(4 + dx * 3)]
                far_side = m[int(4 - dy * 3)][int(4 - dx * 3)]
                assert near_side and not far_side, (rot, m)
            # drawn from left to right: full where the drag began, gone where it ended
            shape = ov.draw_out(local.default_shape("gradient"), 60, 100, 240, 100, (0, 0, 300, 200))
            m = lit(shape)
            assert m[4][0] and not m[4][8], (shape, m)
            # an ellipse's first radius runs along ellipse_axes: lit cells lie along it
            for rot in (0, 90, 45):
                m = lit({"type": "ellipse", "center": [0.5, 0.5], "radius": [0.45, 0.08], "rotation": rot, "border": 0.01})
                (ux, uy), _v = ov.ellipse_axes(rot)
                assert m[int(round(4 + uy * 3))][int(round(4 + ux * 3))] or m[int(round(4 + uy * 2))][int(round(4 + ux * 2))], (rot, m)
                (vx, vy) = _v
                assert not m[int(round(4 + vy * 3))][int(round(4 + vx * 3))], (rot, m)
        finally:
            eng.close()


def drawn():
    box = (0, 0, 300, 200)
    new = local.default_shape("gradient")
    assert ov.unplaced(new) and ov.draw_out(new, 50, 50, 53, 50, box) == new, "a click is not a drag"
    g = ov.draw_out(new, 150, 20, 150, 120, box)
    assert g["rotation"] == 0 and g["anchor"] == [0.5, 0.35] and not ov.unplaced(g), g
    e = ov.draw_out(local.default_shape("ellipse"), 150, 100, 210, 140, box)
    assert e["center"] == [0.5, 0.5] and e["radius"] == [0.2, 0.3] and not ov.unplaced(e), e
    assert not ov.unplaced(local.default_shape("brush"))


if __name__ == "__main__":
    drawn()
    pure()
    if len(sys.argv) >= 3:
        engine(sys.argv[1], sys.argv[2])
    print("local overlay ok")
