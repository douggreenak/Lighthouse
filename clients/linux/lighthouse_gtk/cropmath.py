"""Where the crop edges go for a chosen shape. Free of GTK so it can be tested without a display."""
import math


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


def shape_of(rect, picture):
    """The name and width over height of the shape a crop is locked to when the tool opens.

    `rect` is left, top, right, bottom as fractions and `picture` the whole photo's width over height. A crop with a shape
    of its own is held to that; a new one keeps the photo's.
    """
    l, t, r, b = rect
    if (r - l > 0.999 and b - t > 0.999) or r <= l or b <= t:
        return "Original", picture
    shown = (r - l) * picture / (b - t)
    for name, ratio in (("Original", picture),) + tuple(ASPECTS[1:]) + (("Original", 1 / picture),):
        if abs(shown / ratio - 1) < 0.01:
            return name, ratio
    return "Custom", shown


def clip_paint(pixels, n_channels):
    """A copy of RGB(A) pixel bytes with clipped highlights painted red and clipped shadows blue."""
    out = bytearray(pixels[:len(pixels) - len(pixels) % n_channels])
    # whole channels at once, as one long number each: a loop over the pixels held the window up for half a second
    planes = [bytes(out[c::n_channels]) for c in range(3)]
    n = len(planes[0])
    full, none = bytes(255) + b"\xff", b"\xff" + bytes(255)      # 255 only where a value is 255, or 0
    r, g, b = (int.from_bytes(p, "little") for p in planes)
    high = low = None
    for p in planes:
        h, z = int.from_bytes(p.translate(full), "little"), int.from_bytes(p.translate(none), "little")
        high = h if high is None else high | h
        low = z if low is None else low & z
    keep = int.from_bytes(b"\xff" * n, "little") ^ (high | low)
    for c, v in enumerate((r & keep | high, g & keep, b & keep | low)):
        out[c::n_channels] = v.to_bytes(n, "little")
    return bytes(out)


# -- dragging the crop frame on the picture ---------------------------------------------------------------------------
# The same rules as clients/macos/Sources/LighthouseCore/CropMath.swift. A frame is (left, top, right, bottom), each a
# fraction of the picture; `aspect` is the frame's width over height in those fractions (a 3:2 crop of a 3:2 photo is 1).

MIN_SIDE = 0.03


def _clamp(v, lo, hi):
    return min(max(v, lo), hi)


def crop_drag(start, handle, frm, to, aspect=None):
    """The frame after the pointer, which went down at `frm` while the frame was `start`, is at `to`.

    `handle` is "move" or one of topleft, top, topright, right, bottomright, bottom, bottomleft, left.
    """
    l, t, r, b = start
    if handle == "move":
        dx = _clamp(to[0] - frm[0], -l, 1 - r)
        dy = _clamp(to[1] - frm[1], -t, 1 - b)
        return (l + dx, t + dy, r + dx, b + dy)
    x, y = _clamp(to[0], 0, 1), _clamp(to[1], 0, 1)
    nl, nt, nr, nb = l, t, r, b
    if handle in ("left", "topleft", "bottomleft"):
        nl = min(x, r - MIN_SIDE)
    if handle in ("right", "topright", "bottomright"):
        nr = max(x, l + MIN_SIDE)
    if handle in ("top", "topleft", "topright"):
        nt = min(y, b - MIN_SIDE)
    if handle in ("bottom", "bottomleft", "bottomright"):
        nb = max(y, t + MIN_SIDE)
    if not aspect or aspect <= 0:
        return (nl, nt, nr, nb)
    return _keep_shape((nl, nt, nr, nb), start, handle, aspect)


def crop_nudge(rect, dx, dy, resize=False, fine=False):
    """The frame after an arrow key: moved, or with `resize` grown (right, up) or shrunk about its center, shape kept."""
    step = 0.002 if fine else 0.01
    l, t, r, b = rect
    if not resize:
        return crop_drag(rect, "move", (0.0, 0.0), (dx * step, dy * step))
    w, h = r - l, b - t
    k = 1 + 2 * step * (dx - dy)
    k = min(k, 1 / w, 1 / h)                  # no larger than the picture
    k = max(k, MIN_SIDE / min(w, h))
    w, h = w * k, h * k
    l = _clamp((l + r) / 2 - w / 2, 0, 1 - w)
    t = _clamp((t + b) / 2 - h / 2, 0, 1 - h)
    return (l, t, l + w, t + h)


def _keep_shape(f, start, handle, a):
    l, t, r, b = start
    if handle in ("topleft", "topright", "bottomleft", "bottomright"):
        left_side = handle in ("topleft", "bottomleft")
        top_side = handle in ("topleft", "topright")
        ax = r if left_side else l            # the corner opposite the one held stays
        ay = b if top_side else t
        dx = -1 if left_side else 1
        dy = -1 if top_side else 1
        px = f[2] if dx > 0 else f[0]
        py = f[3] if dy > 0 else f[1]
        w, h = abs(px - ax), abs(py - ay)
        if w / max(h, 1e-9) > a:
            h = w / a
        else:
            w = h * a
        room_x = 1 - ax if dx > 0 else ax
        room_y = 1 - ay if dy > 0 else ay
        s = min(1.0, room_x / max(w, 1e-9), room_y / max(h, 1e-9))
        w, h = w * s, h * s
        if w < MIN_SIDE:
            w, h = MIN_SIDE, MIN_SIDE / a
        if h < MIN_SIDE:
            w, h = MIN_SIDE * a, MIN_SIDE
        x2, y2 = ax + dx * w, ay + dy * h
        return (min(ax, x2), min(ay, y2), max(ax, x2), max(ay, y2))
    mid_x, mid_y = (l + r) / 2, (t + b) / 2
    if handle in ("left", "right"):
        w = f[2] - f[0]
        h = w / a
        max_h = 2 * min(mid_y, 1 - mid_y)
        if h > max_h:
            h = max_h
            w = h * a
        nl, nr = (r - w, r) if handle == "left" else (l, l + w)
        return (nl, mid_y - h / 2, nr, mid_y + h / 2)
    h = f[3] - f[1]
    w = h * a
    max_w = 2 * min(mid_x, 1 - mid_x)
    if w > max_w:
        w = max_w
        h = w / a
    nt, nb = (b - h, b) if handle == "top" else (t, t + h)
    return (mid_x - w / 2, nt, mid_x + w / 2, nb)


def crop_fit(aspect, old):
    """The largest frame of this shape that fits the picture, centered where the old frame was, as far as it can be."""
    if not aspect or aspect <= 0:
        return old
    w, h = 1.0, 1.0 / aspect
    if h > 1:
        h, w = 1.0, aspect
    ow, oh = old[2] - old[0], old[3] - old[1]
    s = min(1.0, max(ow / w, oh / h))
    w, h = w * s, h * s
    cx = _clamp((old[0] + old[2]) / 2, w / 2, 1 - w / 2)
    cy = _clamp((old[1] + old[3]) / 2, h / 2, 1 - h / 2)
    return (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)


def crop_hit(f, p, slop):
    """Which part of the frame is under a point, within `slop` (a fraction of the picture), or None."""
    l, t, r, b = f
    near_l, near_r = abs(p[0] - l) <= slop, abs(p[0] - r) <= slop
    near_t, near_b = abs(p[1] - t) <= slop, abs(p[1] - b) <= slop
    in_x = l - slop <= p[0] <= r + slop
    in_y = t - slop <= p[1] <= b + slop
    if near_l and near_t:
        return "topleft"
    if near_r and near_t:
        return "topright"
    if near_l and near_b:
        return "bottomleft"
    if near_r and near_b:
        return "bottomright"
    if near_t and in_x:
        return "top"
    if near_b and in_x:
        return "bottom"
    if near_l and in_y:
        return "left"
    if near_r and in_y:
        return "right"
    if l < p[0] < r and t < p[1] < b:
        return "move"
    return None


# -- guides inside the frame (O goes round them) and turning the frame ----------------------------------------------------
def level_turn(dx, dy):
    """The change of angle that levels a line drawn (dx, dy) screen pixels long: to the horizontal, or for a mostly
    upright line to the vertical. None for a line too short to mean anything."""
    if math.hypot(dx, dy) < 20:
        return None
    return (math.degrees(math.atan2(dy, dx)) + 45) % 90 - 45


OVERLAYS = ("thirds", "golden", "diagonal", "grid", "none")


def overlay_lines(kind, x, y, w, h):
    """The lines of a guide inside the box, as (x1, y1, x2, y2)."""
    if kind in ("thirds", "golden"):
        cuts = (1 / 3, 2 / 3) if kind == "thirds" else (0.382, 0.618)
        return ([(x + w * c, y, x + w * c, y + h) for c in cuts]
                + [(x, y + h * c, x + w, y + h * c) for c in cuts])
    if kind == "diagonal":
        d = min(w, h)      # 45 degrees from every corner
        return [(x, y, x + d, y + d), (x + w, y, x + w - d, y + d),
                (x, y + h, x + d, y + h - d), (x + w, y + h, x + w - d, y + h - d)]
    if kind == "grid":
        cell = max(w, h) / 8
        return ([(x + i * cell, y, x + i * cell, y + h) for i in range(1, 8) if i * cell < w - 0.5]
                + [(x, y + i * cell, x + w, y + i * cell) for i in range(1, 8) if i * cell < h - 0.5])
    return []


def swap_frame(rect, width, height):
    """The frame turned from landscape to portrait or back about its middle, as large as still fits the picture."""
    l, t, r, b = rect
    w, h = (b - t) * height, (r - l) * width          # the new size in pixels: the old one turned
    scale = min(1.0, width / w, height / h) if w > 0 and h > 0 else 1.0
    w, h = w * scale / width, h * scale / height
    cx = min(max((l + r) / 2, w / 2), 1 - w / 2)
    cy = min(max((t + b) / 2, h / 2), 1 - h / 2)
    return (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)


def trimmed_size(width, height, degrees):
    """The size left of a picture turned by `degrees` and trimmed to its own shape (what the engine does)."""
    c, s = abs(math.cos(math.radians(degrees))), abs(math.sin(math.radians(degrees)))
    k = min(width / (width * c + height * s), height / (width * s + height * c))
    return width * k, height * k


def crop_window(width, height, degrees, shown):
    """Where the trimmed frame lies in the picture on screen, as left, top, width, height in fractions of it.

    While straightening, the crop tool shows the whole turned photo (`shown` is its width over height), so that what is
    being cut off can be seen; the frame still lives inside the trimmed part, so nothing empty is ever kept.
    """
    c, s = abs(math.cos(math.radians(degrees))), abs(math.sin(math.radians(degrees)))
    bw, bh = width * c + height * s, width * s + height * c
    if not degrees or abs(shown - width / height) < abs(shown - bw / bh):
        return (0.0, 0.0, 1.0, 1.0)       # the trimmed picture: the turned one has not been drawn yet
    tw, th = trimmed_size(width, height, degrees)
    return ((1 - tw / bw) / 2, (1 - th / bh) / 2, tw / bw, th / bh)
