#!/usr/bin/env python3
"""Every local adjustment slider and mask control, checked through a real engine.

usage: test_local_audit.py ENGINE_BINARY IMAGE

For an ellipse mask in the middle of the picture:
  * each of the seven sliders changes the picture inside the mask and leaves the outside alone;
  * the effect grows with the slider, and a signed slider works in both directions;
  * opacity scales the effect (0 none, 50 about half, 100 all);
  * invert swaps the inside and the outside;
  * feather softens the edge: pixels just outside the mask change when it is raised;
  * for a brush, the size and hardness decide what is covered, and an erase stroke takes its area out again.
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import importlib.util

spec = importlib.util.spec_from_file_location("audit", os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_slider_audit.py"))
audit = importlib.util.module_from_spec(spec)
_argv, sys.argv = sys.argv, ["x"]
spec.loader.exec_module(audit)
sys.argv = _argv
from lighthouse_gtk import develop, local  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

problems = []


def main(binary, image):
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copy(image, os.path.join(tmp, "a.jpg"))
        eng = Engine(os.path.join(tmp, "cfg"), binary)
        try:
            eng.call("import_images", folder=tmp).result(120)
            imgid = eng.call("list_images").result(30).json[0]["imgid"]

            def pic(adjs):
                entries = local.stack(adjs)
                r = eng.call("preview", imgid=imgid, size=256, stack=entries).result(120)
                assert not r.is_error, r.text
                return audit.Pic(r.image_bytes)

            def adj(kind="ellipse", **vals):
                a = local.Adjustment(1, local.default_shape(kind))
                if kind == "ellipse":
                    a.shape.update(center=[0.5, 0.5], radius=[0.2, 0.2], border=0.02)
                for k, v in vals.items():
                    a.values[k.replace("__", ".")] = v
                return a

            eng.call("commit_edit", imgid=imgid, stack=[]).result(120)   # develop it: an untouched photo's first small preview is a thumbnail
            base = pic([])
            w, h = base.w, base.h

            def region_diff(p, inside, ref=None):
                """Mean absolute difference from the untouched picture, inside or outside the mask's circle."""
                ref = ref or base
                cx, cy, r = w / 2, h / 2, 0.2 * min(w, h)
                tot = n = 0
                for y in range(h):
                    for x in range(w):
                        d = ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5
                        if (d < r * 0.8) if inside else (d > r * 1.6):
                            a, b = p.pixels[y * w + x], ref.pixels[y * w + x]
                            tot += abs(a[0] - b[0]) + abs(a[1] - b[1]) + abs(a[2] - b[2])
                            n += 1
                return tot / (3 * max(n, 1))

            # sliders: effect inside, none outside, growing, both directions
            for s in local.SLIDERS:
                ends = [s.hi] if s.neutral == s.lo else [s.lo, s.hi]
                for end in ends:
                    got = []
                    for t in (1 / 3, 2 / 3, 1.0):
                        v = s.neutral + (end - s.neutral) * t
                        a = adj(**{s.key.replace(".", "__"): v})
                        p = pic([a])
                        got.append((region_diff(p, True), region_diff(p, False)))
                    # sharpening and noise reduction are too fine to see in a preview this small: test_local_white.py
                    # checks them at full size
                    fine = s.op in ("sharpen", "nlmeans")
                    if not fine and got[-1][0] < (0.08 if s.key == "contrastntexture.gain_fine" else 0.3):     # texture is subtle at this size
                        problems.append("%s toward %g: no effect inside the mask (%.2f)" % (s.key, end, got[-1][0]))
                    if max(g[1] for g in got) > 0.3:
                        problems.append("%s toward %g: changes the picture outside the mask (%.2f)" % (s.key, end, max(g[1] for g in got)))
                    ins = [g[0] for g in got]
                    if not (ins[0] <= ins[1] * 1.05 + 0.05 and ins[1] <= ins[2] * 1.05 + 0.05):
                        problems.append("%s toward %g: the effect does not grow with the slider (%s)" % (s.key, end, ["%.2f" % i for i in ins]))

            # a mask over the whole picture does exactly what the same slider does without one, on screen and once saved
            def whole(entries):
                r = eng.call("preview", imgid=imgid, size=256, stack=entries).result(120)
                assert not r.is_error, r.text
                return audit.Pic(r.image_bytes)

            for s in local.SLIDERS:
                if s in develop.LOCAL_ONLY:         # there is no plain slider to compare with: test_blur_mask.py
                    continue
                v = s.neutral + (s.hi - s.neutral) * 0.6
                everywhere = local.Adjustment(1, {"type": "ellipse", "center": [0.5, 0.5], "radius": [1.0, 1.0],
                                                  "rotation": 90.0, "border": 0.01}, values={s.key: v})
                values = develop.neutral_values()
                values[s.key] = v
                want, got = whole(develop.stack_for(values, ())), whole(local.stack([everywhere]))
                if got.dist(want) > 0.2:
                    problems.append("%s: a full mask differs from the plain slider (%.2f)" % (s.key, got.dist(want)))
                eng.call("commit_edit", imgid=imgid, stack=local.stack([everywhere])).result(120)
                saved = whole([])
                eng.call("reset_history", imgid=imgid).result(120)
                eng.call("commit_edit", imgid=imgid, stack=[]).result(120)
                if saved.dist(want) > 0.2:
                    problems.append("%s: saved with a full mask differs from the plain slider (%.2f)" % (s.key, saved.dist(want)))

            # opacity, on exposure
            full = pic([adj(exposure__exposure=2.0)])
            e100 = region_diff(full, True)
            for op, lo_, hi_ in ((0, 0.0, 0.2), (50, 0.3, 0.8), (100, 0.95, 1.05)):
                a = adj(exposure__exposure=2.0)
                a.opacity = op
                frac = region_diff(pic([a]), True) / max(e100, 1e-9)
                if not lo_ <= frac <= hi_:
                    problems.append("opacity %d: effect is %.2f of the full one, expected %.2f to %.2f" % (op, frac, lo_, hi_))

            # invert swaps inside and outside
            a = adj(exposure__exposure=2.0)
            a.invert = True
            p = pic([a])
            if region_diff(p, True) > 0.5 or region_diff(p, False) < 1.0:
                problems.append("invert: inside %.2f outside %.2f; the effect should be outside only" % (region_diff(p, True), region_diff(p, False)))

            # feather: pixels just outside the circle start to change
            def ring(p):
                cx, cy, r = w / 2, h / 2, 0.2 * min(w, h)
                tot = n = 0
                for y in range(h):
                    for x in range(w):
                        d = ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5
                        if r * 1.05 < d < r * 1.5:
                            a_, b_ = p.pixels[y * w + x], base.pixels[y * w + x]
                            tot += abs(a_[0] - b_[0]) + abs(a_[1] - b_[1]) + abs(a_[2] - b_[2])
                            n += 1
                return tot / (3 * max(n, 1))
            hard = adj(exposure__exposure=2.0)
            soft = adj(exposure__exposure=2.0)
            soft.feather = 0.8
            if ring(pic([soft])) <= ring(pic([hard])) + 0.3:
                problems.append("feather: raising it does not soften the edge of the mask")

            # brush: bigger covers more, a hard brush covers more of its disc than a soft one, an erase takes it out
            def brush(size, hardness, erase_middle=False):
                a = local.Adjustment(1, local.default_shape("brush"))
                a.shape["size"], a.shape["hardness"] = size, hardness
                local.begin_stroke(a.shape, "add")
                a.shape["points"] += [[0.3 + 0.4 * i / 20, 0.5] for i in range(21)]
                if erase_middle:
                    a.shape["size"] = size * 0.8
                    local.begin_stroke(a.shape, "subtract")
                    a.shape["points"] += [[0.5, 0.5]]
                a.values["exposure.exposure"] = 2.0
                return pic([a])
            small, big = brush(0.03, 0.9), brush(0.08, 0.9)
            if big.dist(base) <= small.dist(base) * 1.3:
                problems.append("brush size: the bigger brush does not cover more (%.2f vs %.2f)" % (big.dist(base), small.dist(base)))
            hard_b, soft_b = brush(0.06, 1.0), brush(0.06, 0.0)
            if hard_b.dist(base) <= soft_b.dist(base):
                problems.append("brush hardness: a hard brush should cover more than a soft one (%.2f vs %.2f)" % (hard_b.dist(base), soft_b.dist(base)))
            plain, erased = brush(0.06, 0.9), brush(0.06, 0.9, erase_middle=True)
            cx, cy = w // 2, h // 2
            if erased.dist(base) >= plain.dist(base):
                problems.append("erase: taking a spot out of a stroke should reduce what it covers")
            else:
                a_, b_ = erased.pixels[cy * w + cx], base.pixels[cy * w + cx]
                if sum(abs(i - j) for i, j in zip(a_, b_)) > 20:
                    problems.append("erase: the erased spot is still changed")
        finally:
            eng.close()
    for p in problems:
        print("PROBLEM:", p)
    print("local audit: %d sliders, %d problems" % (len(local.SLIDERS), len(problems)))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
