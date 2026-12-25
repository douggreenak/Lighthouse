"""A small raw file for tests: a picture as a Bayer sensor sees it, in an uncompressed 14 bit DNG."""
import struct

import numpy as np


def write_dng(path, width=600, height=400):
    y, x = np.mgrid[0:height, 0:width]
    light = np.stack([0.15 + 0.5 * x / width, 0.2 + 0.4 * y / height, 0.45 - 0.3 * x / width], 2)
    light *= [0.5, 1.0, 0.6]                     # what a sensor sees before white balance
    colors = np.array([[0, 1], [1, 2]])          # RGGB
    seen = np.take_along_axis(light, np.tile(colors, (height // 2, width // 2))[..., None], 2)[..., 0]
    data = np.clip(seen * 15000 + 1024, 0, 16383).astype("<u2").tobytes()
    tags = []

    def tag(number, kind, values):
        if kind == 2:
            packed = values
        elif kind in (5, 10):
            packed = b"".join(struct.pack("<II" if kind == 5 else "<ii", *v) for v in values)
        else:
            packed = struct.pack("<%d%s" % (len(values), {1: "B", 3: "H", 4: "I"}[kind]), *values)
        tags.append((number, kind, len(values), packed))

    for number, value in ((254, 0), (256, width), (257, height), (273, 0), (278, height), (279, len(data)), (50714, 1024), (50717, 16383)):
        tag(number, 4, [value])
    for number, value in ((258, 16), (259, 1), (262, 32803), (274, 1), (277, 1), (284, 1), (50711, 1), (50778, 21)):
        tag(number, 3, [value])
    tag(271, 2, b"Synthetic\0")
    tag(272, 2, b"Small\0")
    tag(33421, 3, [2, 2])
    tag(33422, 1, [0, 1, 1, 2])
    tag(50706, 1, [1, 4, 0, 0])
    tag(50707, 1, [1, 1, 0, 0])
    tag(50708, 2, b"Synthetic Small\0")
    tag(50710, 1, [0, 1, 2])
    matrix = np.array([[3.2406, -1.5372, -0.4986], [-0.9689, 1.8758, 0.0415], [0.0557, -0.2040, 1.0570]]) * [[0.5], [1], [0.6]]
    tag(50721, 10, [(round(v * 10000), 10000) for v in matrix.flatten()])
    tag(50728, 5, [(5000, 10000), (10000, 10000), (6000, 10000)])
    tags.sort()
    after = 8 + 2 + 12 * len(tags) + 4
    more, entries = b"", []
    for number, kind, count, packed in tags:
        if len(packed) <= 4:
            entries.append((number, kind, count, packed.ljust(4, b"\0")))
        else:
            entries.append((number, kind, count, struct.pack("<I", after + len(more))))
            more += packed + b"\0" * (len(packed) % 2)
    start = (after + len(more) + 15) // 16 * 16
    out = struct.pack("<2sHIH", b"II", 42, 8, len(tags))
    for number, kind, count, value in entries:
        out += struct.pack("<HHI", number, kind, count) + (struct.pack("<I", start) if number == 273 else value)
    out += struct.pack("<I", 0) + more
    with open(path, "wb") as f:
        f.write(out.ljust(start, b"\0") + data)
