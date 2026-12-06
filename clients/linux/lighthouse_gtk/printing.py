"""Print a photo: the engine develops it at print size, GTK lays it on the page.

The layout maths is free of GTK so it can be tested without a display.
"""
import os
import tempfile

MARGIN_FRACTION = 0.05     # of the shorter page side, kept clear all round
PRINT_DPI = 300            # what the engine is asked to develop for, at most


def fit(page_w, page_h, img_w, img_h, margin_frac=MARGIN_FRACTION):
    """The (x, y, w, h) of an image centered on a page and scaled to fit inside the margins, never distorted."""
    margin = min(page_w, page_h) * margin_frac
    box_w, box_h = max(page_w - 2 * margin, 1), max(page_h - 2 * margin, 1)
    scale = min(box_w / img_w, box_h / img_h)
    w, h = img_w * scale, img_h * scale
    return (page_w - w) / 2, (page_h - h) / 2, w, h


def pixels_for(page_w_pt, page_h_pt, dpi=PRINT_DPI, margin_frac=MARGIN_FRACTION):
    """The longest side, in pixels, worth developing for a page given in points (1/72 inch)."""
    margin = min(page_w_pt, page_h_pt) * margin_frac
    longest = max(page_w_pt, page_h_pt) - 2 * margin
    return max(int(longest / 72.0 * dpi), 256)


def develop_path():
    """A temporary file to develop the print into."""
    fd, path = tempfile.mkstemp(suffix=".jpg", prefix="lighthouse-print-")
    os.close(fd)
    return path
