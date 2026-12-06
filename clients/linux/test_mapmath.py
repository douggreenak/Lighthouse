#!/usr/bin/env python3
"""Web Mercator tile maths (pure)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import mapmath as mm  # noqa: E402

# a known tile: Fairbanks at zoom 10 is tile 94/???; check the round trip and the origin instead
x, y = mm.world_px(0, 0, 1)
assert (x, y) == (256.0, 256.0), (x, y)
assert mm.world_px(0, -180, 3)[0] == 0
la, lo = mm.latlon(*mm.world_px(64.8378, -147.7164, 12), 12)
assert abs(la - 64.8378) < 1e-9 and abs(lo + 147.7164) < 1e-9
# OpenStreetMap documents lat 51.5, lon 0 at zoom 5 as tile 16/10
tx = int(mm.world_px(51.5, 0.0, 5)[0] // 256); ty = int(mm.world_px(51.5, 0.0, 5)[1] // 256)
assert (tx, ty) == (16, 10), (tx, ty)
tiles = mm.visible_tiles(512, 512, 2, 512, 512)
assert {(t[0], t[1]) for t in tiles} == {(1, 1), (2, 1), (1, 2), (2, 2)}, tiles
assert all(0 <= t[1] < 4 for t in mm.visible_tiles(512, 100, 2, 2000, 2000)), "rows stay on the map"
assert all(0 <= t[0] < 4 for t in mm.visible_tiles(100, 512, 2, 2000, 600)), "columns wrap around the world"
lat, lon, z = mm.fit([(64.8, -147.7), (64.9, -147.6)], 800, 600)
assert z >= 10 and abs(lat - 64.85) < 0.01, (lat, lon, z)
assert mm.fit([], 800, 600)[2] == 2
assert mm.fit([(10, 10)], 800, 600)[2] == 15
cl = mm.cluster([(1, 64.8, -147.7), (2, 64.8001, -147.7001), (3, 10, 10)], 10)
assert sorted(len(c[2]) for c in cl) == [1, 2], cl
print("mapmath ok")
