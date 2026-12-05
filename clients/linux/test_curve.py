#!/usr/bin/env python3
"""The tone curve's node editing rules (no display, no engine)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import curve  # noqa: E402

n = [list(p) for p in curve.IDENTITY]
assert curve.is_identity(n) and curve.entry(n) is None
assert curve.entry(n, was_active=True) == {"operation": "rgbcurve", "enabled": False}

n, i = curve.add(n, 0.5, 0.7)
assert i == 1 and len(n) == 3
same, none = curve.add(n, 0.505, 0.2)            # too close to the node at 0.5
assert none is None and same == n
n = curve.move(n, 1, 0.99, 2.0)                  # clamped: left of the end node, and y within 0..1
assert abs(n[1][0] - 0.99) < 1e-9 and n[1][1] == 1.0
n = curve.move(n, 0, 0.3, 0.1)                   # an end node only moves up and down
assert n[0] == [0.0, 0.1]
n = curve.move(n, 1, 0.0, 0.5)
assert n[1][0] >= n[0][0] + curve.GAP
assert curve.remove(n, 0) == n and curve.remove(n, len(n) - 1) == n   # ends stay
assert len(curve.remove(n, 1)) == 2
assert curve.remove(curve.remove(n, 1), 0) == curve.remove(n, 1)      # never fewer than two
assert curve.nearest(n, n[1][0] + 0.01, n[1][1]) == 1 and curve.nearest(n, 0.5, 0.9) is None
full = [[i / 19, i / 19] for i in range(20)]
assert curve.add(full, 0.013, 0.5)[1] is None    # full

e = curve.entry([[0, 0], [0.5, 0.7], [1, 1]], "cubic")
assert e["curve"]["type"] == "cubic" and e["curve"]["nodes"][1] == [0.5, 0.7] and e["params"] == {}
hist = [{"operation": "rgbcurve", "multi_priority": 0, "enabled": True,
         "curves": [{"channel": 0, "type": "catmull", "nodes": [[0, 0], [0.5, 0.6], [1, 1]]}]}]
assert curve.from_history(hist) == ([[0, 0], [0.5, 0.6], [1, 1]], "catmull")
hist[0]["enabled"] = False
assert curve.from_history(hist)[0] == curve.IDENTITY

# per-channel curves are their own instance, applied independently
ident = (curve.IDENTITY, "monotone")
assert curve.channels_entry({"red": ident, "green": ident, "blue": ident}) is None
off = curve.channels_entry({"red": ident, "green": ident, "blue": ident}, was_active=True)
assert off == {"operation": "rgbcurve", "multi_priority": 7, "enabled": False}
ce = curve.channels_entry({"red": ([[0, 0], [0.5, 0.7], [1, 1]], "cubic"), "green": ident, "blue": ident})
assert ce["multi_priority"] == 7 and ce["create"] is True and len(ce["curve"]) == 3
assert ce["curve"][0]["channel"] == 0 and ce["curve"][0]["mode"] == "independent" and ce["curve"][0]["type"] == "cubic"
assert ce["curve"][2]["nodes"] == [[0, 0], [1, 1]]
hist2 = [{"operation": "rgbcurve", "multi_priority": 7, "enabled": True, "curves": [
    {"channel": 2, "mode": "independent", "type": "monotone", "nodes": [[0, 0], [0.5, 0.4], [1, 1]]}]}]
got = curve.channels_from_history(hist2)
assert got["blue"][0][1] == [0.5, 0.4] and got["red"][0] == curve.IDENTITY
assert curve.from_history(hist2)[0] == curve.IDENTITY, "the linked curve ignores the per-channel instance"
print("curve ok")
pts = curve.sample([[0, 0], [0.5, 0.8], [1, 1]])
assert len(pts) == 65 and pts[0] == (0.0, 0.0) and abs(pts[-1][1] - 1.0) < 1e-9
assert abs(pts[32][1] - 0.8) < 1e-9 and all(b[1] >= a[1] - 1e-9 for a, b in zip(pts, pts[1:]))
print("curve sample ok")
