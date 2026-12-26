"""AI Remove planning: circles cover the outline and sources avoid the object (no display or engine needed)."""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import ai_remove  # noqa: E402


def square_shape(x0, y0, x1, y1):
    pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return {"type": "path", "nodes": [[x, y, x, y, x, y, 0, 0] for x, y in pts]}


# a small object gets one circle that holds it
sh = square_shape(0.45, 0.45, 0.5, 0.5)
spots = ai_remove.plan(sh, 1.5)
assert len(spots) == 1 and spots[0].algo == "heal"
t, r = spots[0].target, spots[0].radius
for x, y in ((0.45, 0.45), (0.5, 0.5)):
    assert math.hypot((x - t[0]) * 1.5, y - t[1]) <= r + 1e-9

# a big one is tiled, and every outline corner and the middle are covered
sh = square_shape(0.2, 0.3, 0.5, 0.6)
spots = ai_remove.plan(sh, 1.0)
assert 2 < len(spots) <= ai_remove.MAX_SPOTS, len(spots)
poly = ai_remove.polygon(sh)
for x, y in [(0.2, 0.3), (0.5, 0.6), (0.35, 0.45), (0.2, 0.6), (0.5, 0.3)]:
    assert any(math.hypot(x - s.target[0], y - s.target[1]) <= s.radius * 1.001 for s in spots), (x, y)

# the source is chosen to match the surroundings: left half green, right half blue, object on the right
W = H = 100
rows = []
for y in range(H):
    rows.append(bytes([20, 200, 20] * 50 + [20, 20, 200] * 50))
sh = square_shape(0.7, 0.45, 0.75, 0.5)
(s,) = ai_remove.plan(sh, 1.0, (W, H, rows))
cx = (s.target[0], s.target[1])
assert s.source[0] > 0.5, ("source must come from the blue side", s.source)
assert not ai_remove._inside(ai_remove.polygon(sh), *s.source)
print("ai remove ok")

# an outline that is a third of the picture is background, not an object
assert ai_remove.plan(square_shape(0.1, 0.1, 0.7, 0.7), 1.0) == []
print("ai remove size guard ok")

# painting over an object: circles follow the stroke, and nothing is copied from what was painted
import math  # noqa: E402

line = [(0.3, 0.5), (0.5, 0.5)]
spots = ai_remove.plan_painted([line], 0.02, 1.0)
assert 3 < len(spots) <= ai_remove.MAX_SPOTS, len(spots)
for x in (0.3, 0.35, 0.4, 0.45, 0.5):
    assert any(math.hypot(s.target[0] - x, s.target[1] - 0.5) <= s.radius for s in spots), x
(s,) = ai_remove.plan_painted([[(0.6, 0.6)]], 0.03, 1.5)        # a dab is one circle
assert abs(s.target[0] - 0.6) < 1e-6 and s.radius >= 0.03
big = ai_remove.plan_painted([line], 0.12, 1.5)                 # a broad brush is tiled
assert 1 < len(big) <= ai_remove.MAX_SPOTS
assert ai_remove.plan_painted([[(0.0, y / 10), (1.0, y / 10)] for y in range(11)], 0.1, 1.0) == []   # everything: no
W, H = 200, 200
rows = [bytes(v for x in range(W) for v in ((x + y) % 256, 90, 90))
        for y in range(H)]
for s in ai_remove.plan_painted([line], 0.02, 1.0, (W, H, rows)):
    d = ai_remove._way_dist([line], *s.source)
    assert d > 0.02 * ai_remove.GROW, ("copies from the object", s.source, d)
print("painted removal ok")

