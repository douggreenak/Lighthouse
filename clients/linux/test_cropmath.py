#!/usr/bin/env python3
"""Tests for the crop shape and clipping paint (no display needed)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.cropmath import (level_turn, clip_paint, crop_drag, crop_fit, crop_for_aspect, crop_hit,  # noqa: E402
                                     MIN_SIDE, crop_window, shape_of)


def main():
    assert crop_for_aspect(None, 1.5) == (0.0, 0.0, 100.0, 100.0)
    l, t, r, b = crop_for_aspect(1, 1.5)            # a square out of a 3:2 photo
    assert (t, b) == (0.0, 100.0) and abs((r - l) - 100 / 1.5) < 1e-9 and abs((l + r) / 2 - 50) < 1e-9
    l, t, r, b = crop_for_aspect(2, 1.5)            # wider than the photo: trim top and bottom
    assert (l, r) == (0.0, 100.0) and abs((b - t) - 75) < 1e-9
    assert crop_for_aspect(1, 0) == (0.0, 0.0, 100.0, 100.0)
    out = clip_paint(bytes([255, 10, 10, 0, 0, 0, 5, 5, 5]), 3)
    assert out == bytes([255, 0, 0, 0, 0, 255, 5, 5, 5]), out
    near = lambda a, b: abs(a - b) < 1e-9  # noqa: E731
    f = (0.2, 0.2, 0.8, 0.8)
    g = crop_drag(f, "move", (0.5, 0.5), (0.9, 0.5))
    assert near(g[2], 1) and near(g[2] - g[0], 0.6) and near(g[1], 0.2)
    g = crop_drag(f, "right", (0.8, 0.5), (0.95, 0.5))
    assert near(g[2], 0.95) and near(g[0], 0.2) and near(g[1], 0.2)
    g = crop_drag(f, "topleft", (0.2, 0.2), (0.0, 0.1))
    assert near(g[0], 0) and near(g[1], 0.1) and near(g[2], 0.8)
    g = crop_drag(f, "left", (0.2, 0.5), (0.9, 0.5))
    assert g[2] - g[0] >= MIN_SIDE - 1e-9 and near(g[2], 0.8)
    g = crop_drag(f, "bottomright", (0.8, 0.8), (1.5, 1.2), 1.5)
    assert near((g[2] - g[0]) / (g[3] - g[1]), 1.5) and near(g[0], 0.2) and g[2] <= 1 + 1e-9 and g[3] <= 1 + 1e-9
    g = crop_drag(f, "topleft", (0.2, 0.2), (0.05, 0.1), 1.0)
    assert near(g[2] - g[0], g[3] - g[1]) and near(g[2], 0.8) and near(g[3], 0.8)
    g = crop_drag(f, "right", (0.8, 0.5), (0.95, 0.5), 1.5)
    assert near((g[2] - g[0]) / (g[3] - g[1]), 1.5) and near((g[1] + g[3]) / 2, 0.5)
    g = crop_drag(f, "top", (0.5, 0.2), (0.5, 0.0), 1.5)
    assert near((g[2] - g[0]) / (g[3] - g[1]), 1.5) and g[0] >= -1e-9 and g[2] <= 1 + 1e-9 and g[1] >= -1e-9
    g = crop_fit(0.5, (0.6, 0.1, 1.0, 0.5))
    assert near((g[2] - g[0]) / (g[3] - g[1]), 0.5) and g[0] >= -1e-9 and g[2] <= 1 + 1e-9 and g[3] <= 1 + 1e-9
    assert crop_hit(f, (0.21, 0.21), 0.03) == "topleft" and crop_hit(f, (0.5, 0.5), 0.03) == "move"
    assert crop_hit(f, (0.5, 0.19), 0.03) == "top" and crop_hit(f, (0.05, 0.05), 0.03) is None
    print("cropmath test ok")


def test_locked_shape_and_window():
    assert shape_of((0, 0, 1, 1), 1.5) == ("Original", 1.5)
    assert shape_of((0.1, 0.1, 0.9, 0.9), 1.5) == ("Original", 1.5)
    assert shape_of((0, 0.078125, 1, 0.921875), 1.5)[0] == "16:9"
    assert shape_of((0, 0, 0.3, 1), 1.5)[0] == "Custom"
    assert crop_window(3000, 2000, 0, 1.5) == (0, 0, 1, 1)
    assert crop_window(3000, 2000, 10, 1.5) == (0, 0, 1, 1), "the turned picture is not drawn yet"
    x, y, w, h = crop_window(3000, 2000, 10, 3301.4 / 2490.6)
    assert 0 < x < 0.5 and abs(x * 2 + w - 1) < 1e-9 and abs(y * 2 + h - 1) < 1e-9
    assert abs(w * 3301.4 / (h * 2490.6) - 1.5) < 0.01, "the trimmed part keeps the photo's shape"


def test_level_turn():
    assert level_turn(5, 5) is None
    assert abs(level_turn(100, -17.63) + 10) < 0.01, "rising to the right"
    assert abs(level_turn(-100, 17.63) + 10) < 0.01, "drawn the other way"
    assert abs(level_turn(17.63, 100) + 10) < 0.01, "an upright edge"
    assert abs(level_turn(100, 0)) < 1e-9

if __name__ == "__main__":
    test_level_turn()
    test_locked_shape_and_window()
    main()
