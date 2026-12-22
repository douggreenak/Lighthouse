#!/usr/bin/env python3
"""The companion's QR code reads, with a real QR reader, as the sign-in link the engine reports.

usage: test_qr.py ENGINE_BINARY [IMAGE]
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402

try:
    import cv2
    import numpy as np
except ImportError:
    print("skipped: needs OpenCV")
    sys.exit(0)

tmp = tempfile.mkdtemp()
eng = Engine(tmp + "/cfg", sys.argv[1])


def read(rows, scale=8):
    n = len(rows) + 8
    img = np.full((n, n), 255, np.uint8)
    for y, row in enumerate(rows):
        for x, c in enumerate(row):
            if c == "1":
                img[y + 4, x + 4] = 0
    big = np.repeat(np.repeat(img, scale, 0), scale, 1)
    return cv2.QRCodeDetector().detectAndDecode(big)[0]


# PINs of every allowed length make links of several sizes
for pin in ("1234", "000000", "918273645012"):
    st = eng.call("remote_start", port=0, pin=pin).result(60).json
    if "link" not in st:
        print("skipped: this computer has no network address")
        sys.exit(0)
    assert st["link"] == "%s#pin=%s" % (st["urls"][0], pin), st
    assert read(st["qr"]) == st["link"], (read(st["qr"]), st["link"])
    eng.call("remote_stop").result(60)
eng.close()
print("qr ok")
