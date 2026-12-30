#!/usr/bin/env python3
"""The crop frame and spots from the keyboard: what the arrow keys do to them.

usage: test_keyboard_tools.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.cropmath import crop_nudge  # noqa: E402
from lighthouse_gtk.spots import Spot, SpotSet  # noqa: E402


def near(a, b):
    assert all(abs(x - y) < 1e-9 for x, y in zip(a, b)), (a, b)


near(crop_nudge((0.1, 0.2, 0.5, 0.6), 1, 0), (0.11, 0.2, 0.51, 0.6))
near(crop_nudge((0.0, 0.0, 0.5, 0.5), -1, 0), (0.0, 0.0, 0.5, 0.5))         # stays inside
near(crop_nudge((0.0, 0.0, 1.0, 1.0), 1, 0, resize=True), (0.0, 0.0, 1.0, 1.0))
l, t, r, b = crop_nudge((0.2, 0.2, 0.8, 0.5), -1, 0, resize=True)
assert r - l < 0.6 and abs((r - l) / (b - t) - 2.0) < 1e-9 and abs((l + r) / 2 - 0.5) < 1e-9, (l, t, r, b)

spots = SpotSet()
assert not spots.nudge(1, 0)
spots.spots, spots.selected = [Spot([0.5, 0.5], [0.6, 0.5], 0.03, "heal")], 0
assert spots.nudge(0, 1) and spots.spots[0].source == [0.6, 0.5]
near(spots.spots[0].target, (0.5, 0.51))
spots.nudge(1, 0, resize=True)
assert abs(spots.spots[0].radius - 0.033) < 1e-9 and spots.radius == spots.spots[0].radius
print("keyboard tools ok")
