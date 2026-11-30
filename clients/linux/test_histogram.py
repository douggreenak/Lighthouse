#!/usr/bin/env python3
"""Tests for the histogram (no display or engine needed)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.histogram import compute  # noqa: E402


def main():
    # 3 x 2 pixels, RGBA, with 4 bytes of padding on each row
    row1 = bytes([0, 0, 0, 255,   255, 10, 10, 255,   100, 100, 100, 255]) + b"\x99" * 4
    row2 = bytes([0, 5, 0, 255,   100, 100, 100, 255,  20, 255, 30, 255]) + b"\x99" * 4
    h = compute(row1 + row2, width=3, height=2, rowstride=16, channels=4)
    assert h.pixels == 6
    assert sum(h.red) == sum(h.green) == sum(h.blue) == 6, "padding must not be counted"
    assert h.red[0] == 2 and h.red[255] == 1 and h.red[100] == 2 and h.red[20] == 1
    assert h.green[100] == 2 and h.green[255] == 1 and h.green[10] == 1 and h.green[5] == 1
    assert h.clipped_shadows == 1, "only the pure black pixel"
    assert h.clipped_highlights == 2, "any channel at 255"
    assert abs(h.highlight_fraction - 2 / 6) < 1e-12
    assert h.max_count == 2

    # three channels, no alpha, no padding
    h = compute(bytes([255, 255, 255, 0, 0, 0]), width=2, height=1, rowstride=6, channels=3)
    assert (h.clipped_highlights, h.clipped_shadows) == (1, 1)
    print("histogram test ok")


if __name__ == "__main__":
    main()
