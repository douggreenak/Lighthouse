#!/usr/bin/env python3
"""The companion's QR code holds the sign-in link the engine reports: its data and error correction modules are the
ones OpenCV's own encoder makes for that link. (Reading the picture back is no test: OpenCV's reader misses a few
percent of codes, its own included.)

usage: test_qr.py ENGINE_BINARY [IMAGE]
"""
import os
import sys
import tempfile
import tmpclean  # noqa: F401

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


MASKS = [lambda x, y: (x + y) % 2 == 0, lambda x, y: y % 2 == 0, lambda x, y: x % 3 == 0, lambda x, y: (x + y) % 3 == 0,
         lambda x, y: (x // 3 + y // 2) % 2 == 0, lambda x, y: x * y % 2 + x * y % 3 == 0,
         lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0, lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0]


def mask_of(m):
    """The mask named in the format bits beside the top left finder; the level must be M (0)."""
    pos = [(8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8), (7, 8), (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8)]
    v = sum(int(m[y, x]) << i for i, (x, y) in enumerate(pos)) ^ 0x5412
    assert v >> 13 == 0, "error correction level"
    return (v >> 10) & 7


def check(rows, text):
    ours = np.array([[c == "1" for c in row] for row in rows])
    params = cv2.QRCodeEncoder_Params()
    params.correction_level = cv2.QRCodeEncoder_CORRECT_LEVEL_M
    ref = cv2.QRCodeEncoder.create(params).encode(text) < 128
    ys, xs = np.where(ref)
    ref = ref[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    n = len(ours)
    assert ref.shape == ours.shape, (ref.shape, ours.shape)
    fixed = np.zeros((n, n), bool)              # finders, format, timing and the alignment pattern
    fixed[:9, :9] = fixed[:9, n - 8:] = fixed[n - 8:, :9] = True
    fixed[6, :] = fixed[:, 6] = True
    if n > 21:
        fixed[n - 9:n - 4, n - 9:n - 4] = True
    for part in ((slice(0, 7), slice(0, 7)), (slice(0, 7), slice(n - 7, n)), (slice(n - 7, n), slice(0, 7))):
        assert (ours[part] == ref[part]).all(), "finder patterns"
    y, x = np.mgrid[0:n, 0:n]
    ours = ours ^ ((MASKS[mask_of(ours)](x, y) ^ MASKS[mask_of(ref)](x, y)) & ~fixed)
    # the last bits placed carry nothing (7 in versions 2 to 6), and encoders differ in them
    spare, right = [], 1
    for k in range(n):
        for j in (0, 1):
            cell = (right - j, n - 1 - k if ((right + 1) & 2) == 0 else k)
            if not fixed[cell[1], cell[0]]:
                spare.append(cell)
    for cx, cy in spare[-7:]:
        ours[cy, cx] = ref[cy, cx]
    assert (ours == ref)[~fixed].all(), ("data differs", text, int((ours != ref)[~fixed].sum()))


# PINs of every allowed length make links of several sizes
for pin in ("1234", "000000", "918273645012"):
    st = eng.call("remote_start", port=0, pin=pin).result(60).json
    if "link" not in st:
        print("skipped: this computer has no network address")
        sys.exit(0)
    assert st["link"] == "%s#pin=%s" % (st["urls"][0], pin), st
    check(st["qr"], st["link"])
    eng.call("remote_stop").result(60)
eng.close()
print("qr ok")
