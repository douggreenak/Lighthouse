#!/usr/bin/env python3
"""Tests for the crop shape and clipping paint (no display needed)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.cropmath import clip_paint, crop_for_aspect  # noqa: E402


def main():
    assert crop_for_aspect(None, 1.5) == (0.0, 0.0, 100.0, 100.0)
    l, t, r, b = crop_for_aspect(1, 1.5)            # a square out of a 3:2 photo
    assert (t, b) == (0.0, 100.0) and abs((r - l) - 100 / 1.5) < 1e-9 and abs((l + r) / 2 - 50) < 1e-9
    l, t, r, b = crop_for_aspect(2, 1.5)            # wider than the photo: trim top and bottom
    assert (l, r) == (0.0, 100.0) and abs((b - t) - 75) < 1e-9
    assert crop_for_aspect(1, 0) == (0.0, 0.0, 100.0, 100.0)
    out = clip_paint(bytes([255, 10, 10, 0, 0, 0, 5, 5, 5]), 3)
    assert out == bytes([255, 0, 0, 0, 0, 255, 5, 5, 5]), out
    print("cropmath test ok")


if __name__ == "__main__":
    main()
