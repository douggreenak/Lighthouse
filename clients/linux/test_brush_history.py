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


# GTK's history holds only the positions before the event's own, here (522, 410); the pointer is at (622, 510) in the widget
HERE = (522, 410)
good = [H(500, 400), H(510, 404)]
assert history_points(good, 622, 510, HERE) == [(600, 500), (610, 504), (622, 510)]
# a sample that reads as zero (an unfilled axis), one that is not a number, one far off: left out, the real ones kept
for bad in (H(0.0, 0.0), H(float("nan"), 10.0), H(float("inf"), 3.0), H(5000, 4000)):
    got = history_points([good[0], bad, good[1]], 622, 510, HERE)
    assert got == [(600, 500), (610, 504), (622, 510)], (bad.axes, got)
# no history, or a history that cannot be read: just the pointer
assert history_points(None, 5, 6, HERE) == [(5, 6)]
assert history_points([], 5, 6, HERE) == [(5, 6)]
assert history_points([object(), object()], 5, 6, HERE) == [(5, 6)]
# only one axis unfilled reads as a point above the photo: the line to the top edge
for bad in (H(505, 0.0), H(0.0, 402)):
    got = history_points([good[0], bad, good[1]], 622, 510, HERE)
    assert got == [(600, 500), (610, 504), (622, 510)], (bad.axes, got)
# a reading well off the way from the last position to the pointer is left out; one along the way is kept
got = history_points([good[0], H(505, 120), good[1]], 622, 510, HERE, last=(590, 495))
assert got == [(600, 500), (610, 504), (622, 510)], got
assert history_points([H(510, 400)], 622, 510, HERE, last=(590, 495))[0] == (610, 500)
print("brush history ok")
