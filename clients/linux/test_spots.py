#!/usr/bin/env python3
"""Spot removal's model: placing, choosing a source, the engine entry, and reading the history back (no display needed)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import spots  # noqa: E402

rect = (10.0, 20.0, 400.0, 300.0)
s = spots.SpotSet()
assert s.entries() == [], "nothing placed, nothing sent"
a = s.add(110, 120, rect)
assert abs(a.target[0] - 0.25) < 1e-9 and abs(a.target[1] - 1 / 3) < 1e-9, a
assert a.source[0] > a.target[0] and a.source[1] == a.target[1], "the source is beside the spot"
edge = s.add(400, 120, rect)
assert edge.source[0] < edge.target[0], "near the right edge the source moves to the left"
assert s.add(5, 5, rect) is None, "outside the picture"
assert s.hit_source(10 + a.source[0] * 400, 20 + a.source[1] * 300, rect) == 0
s.move_source(0, 210, 220, rect)
assert abs(a.source[0] - 0.5) < 1e-9 and abs(a.source[1] - 2 / 3) < 1e-9
e = s.entries()
assert len(e) == 1 and e[0]["operation"] == "retouch" and len(e[0]["spots"]) == 2 and e[0]["spots"][0]["algo"] == "heal"
s.commit(e)
assert s.active
s.spots = []
assert s.entries() == [{"operation": "retouch", "enabled": False}], "removing every spot switches retouch off"
s.commit(s.entries())
assert not s.active and s.entries() == []

back = spots.from_history([
    {"operation": "retouch", "multi_priority": 0, "enabled": True,
     "spots": [{"algo": "clone", "target": [0.3, 0.4], "source": [0.6, 0.4], "radius": 0.05, "feather": 0.02},
               {"algo": "fill", "target": [0.1, 0.1], "radius": 0.02}]}])
assert back.active and len(back.spots) == 1 and back.spots[0].algo == "clone" and back.spots[0].radius == 0.05
assert not spots.from_history([{"operation": "retouch", "multi_priority": 0, "enabled": False}]).spots
print("spots ok")
