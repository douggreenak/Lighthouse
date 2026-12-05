"""The tone curve: its nodes and the stack entry that applies it. Free of GTK so it can be tested without a display.

A curve is a list of [x, y] points in 0..1, x strictly rising, 2 to 20 of them. The identity is [[0, 0], [1, 1]].
"""
MIN_NODES, MAX_NODES = 2, 20
GAP = 0.01            # the closest two nodes may sit, so x keeps rising
IDENTITY = [[0.0, 0.0], [1.0, 1.0]]
TYPES = (("monotone", "Smooth (monotone)"), ("cubic", "Cubic spline"), ("catmull", "Catmull-Rom"))


def is_identity(nodes):
    return len(nodes) == 2 and all(abs(a - b) < 1e-6 for p in nodes for a, b in [(p[0], p[1])])


def add(nodes, x, y):
    """A node at (x, y), or the list unchanged when it is full or too near another node. Returns (nodes, index)."""
    if len(nodes) >= MAX_NODES:
        return nodes, None
    x, y = min(max(x, 0.0), 1.0), min(max(y, 0.0), 1.0)
    if any(abs(p[0] - x) < GAP for p in nodes):
        return nodes, None
    out = sorted([list(p) for p in nodes] + [[x, y]])
    return out, out.index([x, y])


def move(nodes, i, x, y):
    """Node i moved to (x, y); it stays between its neighbours, and the end nodes keep their x."""
    out = [list(p) for p in nodes]
    y = min(max(y, 0.0), 1.0)
    if i == 0:
        x = out[0][0]
    elif i == len(out) - 1:
        x = out[-1][0]
    else:
        x = min(max(x, out[i - 1][0] + GAP), out[i + 1][0] - GAP)
    out[i] = [x, y]
    return out


def remove(nodes, i):
    """Node i removed; the two end nodes cannot be."""
    if i <= 0 or i >= len(nodes) - 1 or len(nodes) <= MIN_NODES:
        return nodes
    return [list(p) for k, p in enumerate(nodes) if k != i]


def nearest(nodes, x, y, reach=0.04):
    """Index of the node within `reach` of (x, y), or None."""
    best, best_d = None, reach * reach
    for i, p in enumerate(nodes):
        d = (p[0] - x) ** 2 + (p[1] - y) ** 2
        if d <= best_d:
            best, best_d = i, d
    return best


def entry(nodes, kind="monotone", was_active=False):
    """The stack entry for this curve: none when it is the identity and was never applied."""
    if is_identity(nodes):
        return {"operation": "rgbcurve", "enabled": False} if was_active else None
    return {"operation": "rgbcurve", "params": {},
            "curve": {"channel": 0, "type": kind, "nodes": [[round(p[0], 5), round(p[1], 5)] for p in nodes]}}


def from_history(history):
    """(nodes, type) from get_history: the last enabled rgbcurve's first channel, or the identity."""
    item = None
    for h in history:
        if h.get("operation") == "rgbcurve" and h.get("multi_priority", 0) == 0:
            item = h
    if not item or not item.get("enabled"):
        return [list(p) for p in IDENTITY], "monotone"
    for c in item.get("curves", []):
        if c.get("channel") == 0 and len(c.get("nodes", [])) >= MIN_NODES:
            return [list(p) for p in c["nodes"]], c.get("type", "monotone")
    return [list(p) for p in IDENTITY], "monotone"


def sample(nodes, count=64):
    """Points along a smooth monotone curve through the nodes, for drawing it. The engine's own spline may
    differ a little for the cubic and Catmull-Rom types; the nodes are what is saved."""
    xs, ys = [p[0] for p in nodes], [p[1] for p in nodes]
    n = len(xs)
    d = [(ys[i + 1] - ys[i]) / (xs[i + 1] - xs[i]) for i in range(n - 1)]
    m = [d[0]] + [0.0 if d[i - 1] * d[i] <= 0 else (d[i - 1] + d[i]) / 2 for i in range(1, n - 1)] + [d[-1]]
    for i in range(n - 1):               # Fritsch-Carlson: keep it from overshooting a flat run
        if d[i] == 0:
            m[i] = m[i + 1] = 0.0
        else:
            a, b = m[i] / d[i], m[i + 1] / d[i]
            s = a * a + b * b
            if s > 9:
                t = 3 / s ** 0.5
                m[i], m[i + 1] = t * a * d[i], t * b * d[i]
    out, seg = [], 0
    for k in range(count + 1):
        x = k / count
        while seg < n - 2 and x > xs[seg + 1]:
            seg += 1
        h = xs[seg + 1] - xs[seg]
        t = min(max((x - xs[seg]) / h, 0.0), 1.0)
        t2, t3 = t * t, t * t * t
        y = ((2 * t3 - 3 * t2 + 1) * ys[seg] + (t3 - 2 * t2 + t) * h * m[seg]
             + (-2 * t3 + 3 * t2) * ys[seg + 1] + (t3 - t2) * h * m[seg + 1])
        out.append((x, min(max(y, 0.0), 1.0)))
    return out
