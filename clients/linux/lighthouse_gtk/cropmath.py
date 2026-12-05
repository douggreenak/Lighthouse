"""Where the crop edges go for a chosen shape. Free of GTK so it can be tested without a display."""

ASPECTS = (("Free", None), ("1:1", 1), ("5:4", 5 / 4), ("4:3", 4 / 3), ("3:2", 3 / 2), ("16:9", 16 / 9), ("2:1", 2),
           ("4:5", 4 / 5), ("3:4", 3 / 4), ("2:3", 2 / 3), ("9:16", 9 / 16))


def crop_for_aspect(ratio, frame):
    """Left, top, right, bottom in percent for the largest centered crop of this shape.

    `ratio` and `frame` are width over height; None (or an unknown frame) means the whole photo.
    """
    if ratio is None or frame <= 0:
        return 0.0, 0.0, 100.0, 100.0
    if ratio > frame:
        h = frame / ratio * 100
        t = (100 - h) / 2
        return 0.0, t, 100.0, t + h
    w = ratio / frame * 100
    left = (100 - w) / 2
    return left, 0.0, left + w, 100.0


def clip_paint(pixels, n_channels):
    """A copy of RGB(A) pixel bytes with clipped highlights painted red and clipped shadows blue."""
    out = bytearray(pixels)
    step = n_channels
    for i in range(0, len(out) - step + 1, step):
        r, g, b = out[i], out[i + 1], out[i + 2]
        if r == 255 or g == 255 or b == 255:
            out[i], out[i + 1], out[i + 2] = 255, 0, 0
        elif r == 0 and g == 0 and b == 0:
            out[i], out[i + 1], out[i + 2] = 0, 0, 255
    return bytes(out)
