#!/usr/bin/env python3
"""A large object on a striped background is covered by one piece of the surroundings, moved along the stripes, so the
stripes carry on through it (needs neither a display nor an engine)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import ai_remove  # noqa: E402

W = H = 200
STRIPE = 10                                   # rows of each shade
rows = [bytes([200 if (y // STRIPE) % 2 else 60] * 3 * W) for y in range(H)]
pixels = (W, H, rows)

nodes = []
corners = [(0.40, 0.40), (0.60, 0.40), (0.60, 0.60), (0.40, 0.60)]
for x, y in corners:
    nodes.append([x, y, x, y, x, y])
spots = ai_remove.plan({"nodes": nodes}, 1.0, pixels)
assert len(spots) > 3, spots
shifts = {(round(s.source[0] - s.target[0], 6), round(s.source[1] - s.target[1], 6)) for s in spots}
assert len(shifts) == 1, "one shift for the whole object: %s" % shifts
(dx, dy), = shifts
period = 2 * STRIPE / H
assert abs(dy / period - round(dy / period)) * period < 1.0 / H, "the stripes carry on: dy %s" % dy
assert all(s.algo == "clone" for s in spots), "overlapping circles copy: healing would pull the object in"
small = [[x, y, x, y, x, y] for x, y in ((0.48, 0.48), (0.52, 0.48), (0.52, 0.52), (0.48, 0.52))]
one = ai_remove.plan({"nodes": small}, 1.0, pixels)
assert [s.algo for s in one] == ["heal"], "a single circle still heals: %s" % one
for s in spots:
    src = ai_remove._px(pixels, *s.source)
    assert src == ai_remove._px(pixels, *s.target), (s.source, s.target)
print("remove shift ok")
