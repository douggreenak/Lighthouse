"""Geometry for dragging a local adjustment's mask on the picture. Free of GTK so it can be tested without a display.

The picture is drawn fitted into its widget (CONTAIN), so a point is a fraction of the image and `rect` is where the
image sits in the widget: (x, y, width, height) in pixels. Calibrated against the engine's masks (see
test_local_overlay.py): a gradient with rotation r is full toward (-sin r, -cos r) (y down), an ellipse's first radius
runs along (cos r, sin r), its second across that, and both radii are fractions of the image's shorter side.
"""
import math

from . import local

ROTATE_REACH = 70        # pixels from a gradient's anchor to its rotate handle
HIT = 12                 # pixels within which a press grabs a handle


def fit_rect(widget_w, widget_h, image_w, image_h):
    """Where an image of image_w x image_h sits when fitted into the widget."""
    if min(widget_w, widget_h, image_w, image_h) <= 0:
        return (0.0, 0.0, 0.0, 0.0)
    s = min(widget_w / image_w, widget_h / image_h)
    w, h = image_w * s, image_h * s
    return ((widget_w - w) / 2, (widget_h - h) / 2, w, h)


def _px(rect, fx, fy):
    return rect[0] + fx * rect[2], rect[1] + fy * rect[3]


def _unit(rect):
    return min(rect[2], rect[3])


def gradient_dir(rotation):
    r = math.radians(rotation)
    return -math.sin(r), -math.cos(r)


def ellipse_axes(rotation):
    r = math.radians(rotation)
    return (math.cos(r), math.sin(r)), (-math.sin(r), math.cos(r))


def handles(shape, rect):
    """{name: (px, py)} for the points a user can grab."""
    if shape["type"] in ("brush", "path", "raster", "luminance", "color"):
        return {}
    if shape["type"] == "gradient":
        ax, ay = _px(rect, *shape["anchor"])
        dx, dy = gradient_dir(shape["rotation"])
        return {"anchor": (ax, ay), "rotate": (ax + dx * ROTATE_REACH, ay + dy * ROTATE_REACH)}
    cx, cy = _px(rect, *shape["center"])
    u, v = ellipse_axes(shape["rotation"])
    rx, ry = shape["radius"][0] * _unit(rect), shape["radius"][1] * _unit(rect)
    return {"center": (cx, cy), "rx": (cx + u[0] * rx, cy + u[1] * rx), "ry": (cx + v[0] * ry, cy + v[1] * ry)}


def hit(shape, rect, px, py, reach=HIT):
    """The handle nearest to (px, py) within `reach` pixels, or None. Handles that overlap favor the later ones."""
    best, best_d = None, reach * reach
    for name, (hx, hy) in handles(shape, rect).items():
        d = (hx - px) ** 2 + (hy - py) ** 2
        if d <= best_d:
            best, best_d = name, d
    return best


def _clamp01(v):
    return min(max(v, 0.0), 1.0)


def drag(shape, handle, px, py, rect):
    """A copy of `shape` with `handle` moved to (px, py)."""
    out = {k: (list(v) if isinstance(v, list) else v) for k, v in shape.items()}
    if rect[2] <= 0 or rect[3] <= 0:
        return out
    fx, fy = _clamp01((px - rect[0]) / rect[2]), _clamp01((py - rect[1]) / rect[3])
    if handle == "anchor":
        out["anchor"] = [fx, fy]
    elif handle == "center":
        out["center"] = [fx, fy]
    elif handle == "rotate":
        ax, ay = _px(rect, *shape["anchor"])
        vx, vy = px - ax, py - ay
        if math.hypot(vx, vy) > 1:
            out["rotation"] = math.degrees(math.atan2(-vx, -vy))
    elif handle in ("rx", "ry"):
        cx, cy = _px(rect, *shape["center"])
        vx, vy = px - cx, py - cy
        dist = math.hypot(vx, vy)
        i = 0 if handle == "rx" else 1
        out["radius"][i] = min(max(dist / _unit(rect), 0.01), 1.0)
        if dist > 1:
            angle = math.degrees(math.atan2(vy, vx))
            out["rotation"] = (angle if handle == "rx" else angle - 90) % 180
    return out


DRAW_FROM = 6            # pixels a press has to move before it draws a mask


def unplaced(shape):
    """A gradient or radial still where it was put when it was added: a drag across the photo draws it."""
    from . import local
    if shape["type"] not in ("gradient", "ellipse"):
        return False
    new = local.default_shape(shape["type"])
    return all(shape[k] == new[k] for k in ("anchor", "center", "radius", "rotation") if k in new)


def draw_out(shape, x0, y0, x1, y1, rect):
    """A copy of `shape` drawn by a drag: a gradient is full where the drag begins and fades out by its end, a radial
    grows from its center."""
    out = {k: (list(v) if isinstance(v, list) else v) for k, v in shape.items()}
    dx, dy = x1 - x0, y1 - y0
    if rect[2] <= 0 or rect[3] <= 0 or math.hypot(dx, dy) < DRAW_FROM:
        return out
    if shape["type"] == "gradient":
        out["anchor"] = [_clamp01(((x0 + x1) / 2 - rect[0]) / rect[2]), _clamp01(((y0 + y1) / 2 - rect[1]) / rect[3])]
        out["rotation"] = math.degrees(math.atan2(dx, dy))
        out["compression"] = min(max(math.hypot(dx, dy) / math.hypot(rect[2], rect[3]) / 2, 0.01), 1.0)
    else:
        out["center"] = [_clamp01((x0 - rect[0]) / rect[2]), _clamp01((y0 - rect[1]) / rect[3])]
        out["rotation"] = 90.0             # the first radius runs up and down
        out["radius"] = [min(max(abs(d) / _unit(rect), 0.01), 1.0) for d in (dy, dx)]
    return out


NUDGE = 0.01             # a keyboard step moves a mask this far (fraction of the image); a fine one a fifth of it
TURN = 5.0               # degrees a keyboard step turns a mask


def nudge(shape, dx, dy, resize=False, fine=False):
    """A copy of `shape` moved one keyboard step: dx, dy are -1, 0 or 1. With `resize`, left and right turn the mask
    and up and down grow or shrink it (a radial mask's radii; a gradient has no size, so up and down do nothing)."""
    out = {k: (list(v) if isinstance(v, list) else v) for k, v in shape.items()}
    kind = shape["type"]
    if kind in ("brush", "path", "raster", "luminance", "color"):
        return out
    key = "anchor" if kind == "gradient" else "center"
    if resize:
        out["rotation"] = (shape["rotation"] + dx * TURN * (0.2 if fine else 1)) % (360 if kind == "gradient" else 180)
        if kind != "gradient" and dy:
            f = 1 - dy * 0.05 * (0.2 if fine else 1)     # up grows
            out["radius"] = [min(max(r * f, 0.01), 1.0) for r in shape["radius"]]
        return out
    step = NUDGE * (0.2 if fine else 1)
    out[key] = [_clamp01(shape[key][0] + dx * step), _clamp01(shape[key][1] + dy * step)]
    return out


BRUSH_MIN_PX = 1.5       # a painted point is kept when it is this many screen pixels from the last one
BRUSH_MAX = 900          # points in one stroke before the next one carries on (the engine accepts 1000, and long ones are slow)


def stroke_len(shape):
    """How many points the stroke being painted (the last one) holds."""
    pts = shape["points"]
    cut = max([b for b in shape.get("breaks", ()) if b <= len(pts)] or [0])
    return len(pts) - cut


def paint(shape, px, py, rect, min_px=BRUSH_MIN_PX):
    """Add the point under (px, py) to a brush's last stroke unless it is within `min_px` pixels of the stroke's last
    point. True when added. A full stroke is carried on by a new one, however long the painting goes on."""
    if rect[2] <= 0 or rect[3] <= 0 or shape["type"] != "brush":
        return False
    fx, fy = _clamp01((px - rect[0]) / rect[2]), _clamp01((py - rect[1]) / rect[3])
    pts = shape["points"]
    if pts and len(pts) not in shape.get("breaks", ()):      # a new stroke may start anywhere, however close
        lx, ly = pts[-1]
        if math.hypot((fx - lx) * rect[2], (fy - ly) * rect[3]) < min_px:
            return False
    if stroke_len(shape) >= BRUSH_MAX:
        cfg = shape.get("cfg") or []
        local.begin_stroke(shape, cfg[-1].get("op", "add") if cfg else "add")
        pts.append(list(pts[-1]))              # starting where the last one ended: no gap at the join
    pts.append([fx, fy])
    return True


def curve(p0, ctl, p1, step):
    """Points along the quadratic curve p0 -> p1 bent toward ctl, about `step` apart (p0 itself left out)."""
    length = math.hypot(ctl[0] - p0[0], ctl[1] - p0[1]) + math.hypot(p1[0] - ctl[0], p1[1] - ctl[1])
    n = max(1, math.ceil(length / max(step, 0.5)))
    out = []
    for i in range(1, n + 1):
        t = i / n
        u = 1 - t
        out.append((u * u * p0[0] + 2 * u * t * ctl[0] + t * t * p1[0], u * u * p0[1] + 2 * u * t * ctl[1] + t * t * p1[1]))
    return out
