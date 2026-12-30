"""Paint to remove: take out what was painted over by healing it from the best-matching nearby patches.

The painted area is covered with heal circles and, for each circle, this looks around it for the patch whose
surroundings look most like the circle's own, so the fill blends in. It is a patch-based heal, not a generative fill:
it removes what can be rebuilt from the rest of the picture (a person on a beach, a sign on a wall, a bird in the sky)
and cannot invent something that is not there.

Free of GTK. Coordinates are fractions of the image; `aspect` is width / height, since a spot's radius is a fraction of
the shorter side. `pixels` is a (width, height, rows) image with rows[y] a bytes-like of R, G, B per pixel.
"""
import math

from .spots import Spot

MAX_RADIUS = 0.09        # the biggest circle, as a fraction of the shorter side; a larger object is tiled with several
MAX_SPOTS = 40
GROW = 1.12              # circles reach a little past the outline so the edge is healed too


def polygon(shape, steps=6):
    """The outline of a `path` shape as [(x, y), ...] fractions, flattening its Bezier curves."""
    nodes = shape["nodes"]
    pts = []
    for i, nd in enumerate(nodes):
        nx = nodes[(i + 1) % len(nodes)]
        p0, p1, p2, p3 = (nd[0], nd[1]), (nd[4], nd[5]), (nx[2], nx[3]), (nx[0], nx[1])
        for k in range(steps):
            t = k / steps
            u = 1 - t
            pts.append((u ** 3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t ** 3 * p3[0],
                        u ** 3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t ** 3 * p3[1]))
    return pts


def _inside(poly, x, y):
    c = False
    j = len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi:
            c = not c
        j = i
    return c


def _edge_dist(poly, x, y):
    best = 1e9
    for i in range(len(poly)):
        ax, ay = poly[i]
        bx, by = poly[(i + 1) % len(poly)]
        dx, dy = bx - ax, by - ay
        t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
        best = min(best, math.hypot(x - ax - t * dx, y - ay - t * dy))
    return best


def cover(poly, aspect):
    """Circles (cx, cy, r) in fractions (r of the shorter side) that together cover the outline."""
    # work in units of the shorter side so a circle is round
    sx, sy = (aspect, 1.0) if aspect >= 1 else (1.0, 1.0 / aspect)
    q = [(x * sx, y * sy) for x, y in poly]
    xs, ys = [p[0] for p in q], [p[1] for p in q]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    need = max(math.hypot(px - cx, py - cy) for px, py in q) * GROW
    if need <= MAX_RADIUS:
        return [(cx / sx, cy / sy, max(need, 0.006))]
    r = MAX_RADIUS * 0.9
    step = r * 1.35
    out = []
    y = y0
    row = 0
    while y <= y1 + step * 0.5 and len(out) < MAX_SPOTS:
        x = x0 + (step / 2 if row % 2 else 0)
        while x <= x1 + step * 0.5 and len(out) < MAX_SPOTS:
            if _inside(q, x, y) or _edge_dist(q, x, y) < r * 0.6:
                out.append((x / sx, y / sy, r))
            x += step
        y += step * 0.87
        row += 1
    return out


def _px(pixels, fx, fy):
    w, h, rows = pixels
    x = min(max(int(fx * w), 0), w - 1)
    y = min(max(int(fy * h), 0), h - 1)
    row = rows[y]
    return row[3 * x], row[3 * x + 1], row[3 * x + 2]


def _ring(cx, cy, r, aspect, n=24, out=1.3):
    sx, sy = (aspect, 1.0) if aspect >= 1 else (1.0, 1.0 / aspect)
    return [(cx + out * r * math.cos(2 * math.pi * k / n) / sx, cy + out * r * math.sin(2 * math.pi * k / n) / sy)
            for k in range(n)]


def pick_source(pixels, inside, edge, target, r, aspect):
    """Where a circle at `target` (radius r) should copy from: the nearby patch, clear of the object, whose
    surroundings differ least from the target's. `inside(x, y)` says whether a point is on the object and `edge(x, y)`
    how far it is from the object's edge. Returns [x, y]."""
    sx, sy = (aspect, 1.0) if aspect >= 1 else (1.0, 1.0 / aspect)
    ring = _ring(target[0], target[1], r, aspect)
    known = [(k, p) for k, p in enumerate(ring)
             if 0 <= p[0] <= 1 and 0 <= p[1] <= 1 and not inside(*p)]
    best, best_score = None, 1e18
    for dist in (2.3, 3.2, 4.6, 6.5, 9.0):
        for a in range(20):
            ang = 2 * math.pi * a / 20 + dist
            cx = target[0] + dist * r * math.cos(ang) / sx
            cy = target[1] + dist * r * math.sin(ang) / sy
            sring = _ring(cx, cy, r, aspect)
            if not all(0 <= p[0] <= 1 and 0 <= p[1] <= 1 for p in sring):
                continue
            # the patch must not take any of the object, and a margin around it
            if any(inside(*p) or edge(*p) < 0.2 * r / max(sx, sy) for p in sring + [(cx, cy)]):
                continue
            if known:
                score = 0.0
                for k, p in known:
                    a1, b1 = _px(pixels, *p), _px(pixels, *sring[k])
                    score += abs(a1[0] - b1[0]) + abs(a1[1] - b1[1]) + abs(a1[2] - b1[2])
                score = score / len(known) + 6.0 * dist       # a nearer patch matches the light and texture better
            else:
                score = dist
            if score < best_score:
                best, best_score = [cx, cy], score
    return best


def _differ(pixels, a, b):
    p, q = _px(pixels, *a), _px(pixels, *b)
    return abs(p[0] - q[0]) + abs(p[1] - q[1]) + abs(p[2] - q[2])


def _in_picture(p):
    return 0 <= p[0] <= 1 and 0 <= p[1] <= 1


def common_shift(pixels, inside, circles, aspect):
    """One shift that moves all the circles onto clean picture, so that a large object is covered by one piece of its
    surroundings, texture and all, and not by a patchwork. Returns ((dx, dy), mismatch) or None."""
    sx, sy = (aspect, 1.0) if aspect >= 1 else (1.0, 1.0 / aspect)
    # where the object meets what is left of the picture: what the shifted piece has to agree with
    border = [p for cx, cy, r in circles for p in _ring(cx, cy, r, aspect, 12) if _in_picture(p) and not inside(*p)]
    if len(border) < 6:
        return None
    wide = max((cx + r / sx) * sx for cx, _cy, r in circles) - min((cx - r / sx) * sx for cx, _cy, r in circles)
    high = max((cy + r / sy) * sy for _cx, cy, r in circles) - min((cy - r / sy) * sy for _cx, cy, r in circles)
    patches = [p for cx, cy, r in circles for p in _ring(cx, cy, r, aspect, 8, 1.0) + [(cx, cy)]]
    found = None
    for k in (0.7, 0.8, 0.9, 1.0, 1.15, 1.35, 1.7, 2.2):    # of the circles' width: what is in reach of clean
        for a in range(32):
            ang = 2 * math.pi * a / 32
            far = k * (abs(math.cos(ang)) * wide + abs(math.sin(ang)) * high)
            dx, dy = far * math.cos(ang) / sx, far * math.sin(ang) / sy
            if not all(_in_picture((x + dx, y + dy)) and not inside(x + dx, y + dy) for x, y in patches):
                continue
            seen = [_differ(pixels, (x, y), (x + dx, y + dy)) for x, y in border
                    if _in_picture((x + dx, y + dy)) and not inside(x + dx, y + dy)]
            if len(seen) * 4 < len(border) * 3:
                continue
            mismatch = sum(seen) / len(seen)
            score = mismatch + 12.0 * k          # nearer matches the light better
            if found is None or score < found[0]:
                found = score, (dx, dy), mismatch
    return found and (found[1], found[2])


def area(poly):
    """The outline's area as a fraction of the picture."""
    return abs(sum(poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1]
                   for i in range(len(poly)))) / 2


MAX_AREA = 0.12          # an outline bigger than this is background, not an object, and healing it would only smear


def _spots(circles, inside, edge, aspect, pixels):
    """A heal spot for each circle (cx, cy, r), with where it copies from."""
    out = []
    sources = [pick_source(pixels, inside, edge, [cx, cy], r, aspect) if pixels else None for cx, cy, r in circles]
    # circles that overlap are copied, not healed: healing fits each to its rim, and a rim that lies on the object,
    # which is not gone yet, pulls the object's own color into the fill
    many = len(circles) > 1
    if many and pixels:
        sources = _together(pixels, inside, circles, sources, aspect)
    for (cx, cy, r), src in zip(circles, sources):
        if src is None:
            sx = 2.6 * r / (aspect if aspect >= 1 else 1.0)
            src = [min(max(cx + sx if cx + sx <= 1 else cx - sx, 0.0), 1.0), cy]
        out.append(Spot([cx, cy], src, min(r, 0.5), "clone" if many else "heal"))
    return out


def _together(pixels, inside, circles, alone, aspect):
    """Sources that agree with each other: one shift for all when that fits the surroundings about as well as each
    circle does on its own, and otherwise each circle's own, with those deep in the object following a neighbor."""
    each, judged = [], []
    for i, ((cx, cy, r), src) in enumerate(zip(circles, alone)):
        if not src:
            continue
        seen = [_differ(pixels, a, b) for a, b in zip(_ring(cx, cy, r, aspect), _ring(src[0], src[1], r, aspect))
                if _in_picture(a) and not inside(*a)]
        if seen:
            each.append(sum(seen) / len(seen))
            judged.append(i)
    shift = common_shift(pixels, inside, circles, aspect)
    if shift and (not each or shift[1] <= 1.5 * sum(each) / len(each) + 8):
        return [[cx + shift[0][0], cy + shift[0][1]] for cx, cy, _r in circles]
    out = list(alone)
    for i, (cx, cy, r) in enumerate(circles):
        if i in judged or not judged:
            continue
        j = min(judged, key=lambda k: math.hypot((circles[k][0] - cx) * aspect, circles[k][1] - cy))
        at = [cx + alone[j][0] - circles[j][0], cy + alone[j][1] - circles[j][1]]
        if all(_in_picture(p) and not inside(*p) for p in _ring(at[0], at[1], r, aspect, 8, 1.0) + [tuple(at)]):
            out[i] = at
    return out


def plan(shape, aspect, pixels=None):
    """The heal spots that remove the outlined object, as Spot objects (target, source, radius). Empty when the outline
    is too big to heal (more than MAX_AREA of the picture)."""
    poly = polygon(shape)
    if len(poly) < 3 or area(poly) > MAX_AREA:
        return []
    return _spots(cover(poly, aspect), lambda x, y: _inside(poly, x, y), lambda x, y: _edge_dist(poly, x, y),
                  aspect, pixels)


def _way_dist(lines, x, y):
    """How far (x, y) is from the nearest of the painted `lines`."""
    best = 1e9
    for line in lines:
        for (ax, ay), (bx, by) in zip(line, line[1:] or line):
            dx, dy = bx - ax, by - ay
            t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
            best = min(best, math.hypot(x - ax - t * dx, y - ay - t * dy))
    return best


def _along(lines, gap):
    """Points `gap` apart along the lines, their ends included, without crowding where the paint went over itself."""
    out = []

    def put(x, y):
        if all(math.hypot(x - a, y - b) >= gap * 0.6 for a, b in out):
            out.append((x, y))
    for line in lines:
        put(*line[0])
        walked = 0.0
        for (ax, ay), (bx, by) in zip(line, line[1:]):
            length = math.hypot(bx - ax, by - ay)
            while walked + length >= gap:
                k = (gap - walked) / length
                ax, ay = ax + (bx - ax) * k, ay + (by - ay) * k
                length = math.hypot(bx - ax, by - ay)
                walked = 0.0
                put(ax, ay)
            walked += length
        put(*line[-1])
    return out


def plan_painted(strokes, radius, aspect, pixels=None):
    """The heal spots that remove what was painted over: `strokes` are lists of (x, y) points and `radius` is the
    brush's, as a fraction of the shorter side. Empty when more was painted than can be healed."""
    sx, sy = (aspect, 1.0) if aspect >= 1 else (1.0, 1.0 / aspect)
    lines = [[(x * sx, y * sy) for x, y in line] for line in strokes if line]     # in units of the shorter side
    if not lines:
        return []
    reach = radius * GROW
    circles = None
    if reach <= MAX_RADIUS:
        # circles along the way painted; a long stroke of a fine brush gets wider ones rather than gaps
        r = max(reach, 0.006)
        while r <= MAX_RADIUS:
            at = _along(lines, r * 1.2)
            if len(at) <= MAX_SPOTS:
                circles = [(x / sx, y / sy, r) for x, y in at]
                break
            r *= 1.25
    else:
        r = MAX_RADIUS * 0.9
        step = r * 1.35
        xs, ys = [p[0] for line in lines for p in line], [p[1] for line in lines for p in line]
        circles, row, y = [], 0, min(ys) - reach + r
        while y <= max(ys) + reach and len(circles) <= MAX_SPOTS:
            x = min(xs) - reach + r + (step / 2 if row % 2 else 0)
            while x <= max(xs) + reach:
                if _way_dist(lines, x, y) < reach - r * 0.4:
                    circles.append((x / sx, y / sy, r))
                x += step
            y += step * 0.87
            row += 1
        if len(circles) > MAX_SPOTS:
            circles = None
    if not circles:
        return []
    return _spots(circles, lambda x, y: _way_dist(lines, x * sx, y * sy) < reach,
                  lambda x, y: abs(_way_dist(lines, x * sx, y * sy) - reach) / max(sx, sy), aspect, pixels)
