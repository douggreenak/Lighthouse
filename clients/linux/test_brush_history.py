#!/usr/bin/env python3
"""Motion history samples that read wrong (zero, missing, not a number, far away) never reach the brush: they were clamped to the
photo's edge and drew a line from the stroke into the corner. Needs no display."""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk  # noqa: E402

from lighthouse_gtk.mask_overlay import history_points  # noqa: E402


class H:
    def __init__(self, x, y):
        self.axes = {Gdk.AxisUse.X: x, Gdk.AxisUse.Y: y}


good = [H(500, 400), H(510, 404), H(522, 410)]
assert history_points(good, 622, 510) == [(600, 500), (610, 504), (622, 510)] or \
    [tuple(round(v, 6) for v in p) for p in history_points(good, 622, 510)] == [(600.0, 500.0), (610.0, 504.0), (622.0, 510.0)]
# a sample that reads as zero (an unfilled axis), one that is not a number, one far off: left out, the real ones kept
for bad in (H(0.0, 0.0), H(float("nan"), 10.0), H(float("inf"), 3.0), H(5000, 4000)):
    got = history_points([good[0], bad, good[1], good[2]], 622, 510)
    assert all(0 < px < 700 and 0 < py < 600 for px, py in got), (bad.axes, got)
    assert got[-1] == (622, 510) and len(got) == 3, got
# no history, or a history that cannot be read: just the pointer
assert history_points(None, 5, 6) == [(5, 6)]
assert history_points([H(1, 2)], 5, 6) == [(5, 6)]
assert history_points([object(), object()], 5, 6) == [(5, 6)]
print("brush history ok")
