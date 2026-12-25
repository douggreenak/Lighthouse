#!/usr/bin/env python3
"""Previews that reuse earlier work show every change of a mask: each one equals the preview of an engine that starts
from nothing (needs the engine).

usage: test_mask_cache_engine.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402

tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))


def engine(name):
    os.makedirs(tmp + "/" + name)
    for leaf in ("a.jpg", "b.jpg"):
        shutil.copy(sys.argv[2], tmp + "/" + name + "/" + leaf)
    eng = Engine(tmp + "/cfg-" + name, sys.argv[1])
    assert not eng.call("import_images", folder=tmp + "/" + name).result(120).is_error
    return eng


warm = engine("warm")
cold = engine("cold")

ELLIPSE = {"type": "ellipse", "center": [0.4, 0.5], "radius": [0.2, 0.15]}
GRADIENT = {"type": "gradient", "anchor": [0.5, 0.5], "rotation": 20.0}
BRUSH = {"type": "brush", "points": [[0.2, 0.2], [0.5, 0.4], [0.8, 0.5]], "size": 0.05}


def corners(*points):
    return [[x, y] * 3 for x, y in points]


PATH = {"type": "path", "nodes": corners((0.2, 0.2), (0.8, 0.3), (0.5, 0.8))}
LIGHT = {"type": "luminance", "range": [0.3, 0.7]}
COLOR = {"type": "color", "hue": 220.0, "width": 80.0}


def masked(shapes, mp=1, ev=-1.5, **more):
    return {"operation": "exposure", "multi_priority": mp, "create": True, "enabled": True, "params": {"exposure": ev},
            "mask": dict({"shapes": shapes}, **more)}


def spots(x, r=0.05, sx=0.7):
    return {"operation": "retouch", "enabled": True, "spots": [{"target": [x, 0.3], "source": [sx, 0.6], "radius": r}]}


OTHER = masked([dict(ELLIPSE, center=[0.7, 0.7])], mp=2, ev=1.0)
cases = [
    [masked([ELLIPSE])], [masked([dict(ELLIPSE, center=[0.42, 0.5])])], [masked([dict(ELLIPSE, radius=[0.2, 0.16])])],
    [masked([dict(ELLIPSE, radius=[0.2, 0.16])], opacity=60.0)], [masked([dict(ELLIPSE, radius=[0.2, 0.16])], invert=True)],
    [masked([dict(ELLIPSE, radius=[0.2, 0.16])], feather=0.5)],
    [masked([GRADIENT])], [masked([dict(GRADIENT, rotation=25.0)])], [masked([dict(GRADIENT, anchor=[0.5, 0.6])])],
    [masked([BRUSH])], [masked([dict(BRUSH, size=0.06)])], [masked([dict(BRUSH, points=[[0.2, 0.2], [0.5, 0.45], [0.8, 0.5]])])],
    [masked([PATH])], [masked([dict(PATH, nodes=corners((0.2, 0.2), (0.8, 0.3), (0.5, 0.7)))])],
    [masked([LIGHT])], [masked([dict(LIGHT, range=[0.3, 0.6])])], [masked([COLOR])], [masked([dict(COLOR, hue=120.0)])],
    [masked([ELLIPSE, dict(BRUSH, op="subtract")])], [masked([ELLIPSE, dict(BRUSH, op="intersect")])],
    [masked([ELLIPSE, BRUSH])], [masked([BRUSH, dict(ELLIPSE, op="subtract")])],
    [masked([ELLIPSE, dict(LIGHT, op="intersect")])], [masked([ELLIPSE, dict(LIGHT, op="subtract")])],
    [masked([ELLIPSE]), OTHER], [masked([ELLIPSE, GRADIENT]), OTHER], [masked([ELLIPSE], ev=-1.0), OTHER],
    [spots(0.3)], [spots(0.35)], [spots(0.35, 0.06)], [spots(0.35, 0.06, 0.6)], [spots(0.35, 0.06, 0.6), masked([ELLIPSE])],
]

seen = {}
for save in (False, True):
    for n, case in enumerate(cases):
        for late in (0.0, 0.4):                  # a later slider, for which the masked part is reused
            stack = case + [{"operation": "colorbalancergb", "enabled": True, "params": {"saturation_global": late}}]
            cold.call("preview", imgid=2, size=64, stack=[]).result(120)      # another photo: what was kept is dropped
            calls = [e.call("preview", imgid=1, size=420, stack=stack) for e in (warm, cold)]
            a, b = (c.result(120) for c in calls)
            assert not a.is_error and not b.is_error, (n, a.text, b.text)
            assert a.image_bytes == b.image_bytes, "case %d, saved %s, late %s: an outdated picture" % (n, save, late)
        assert seen.setdefault(a.image_bytes, n) == n, "case %d looks like case %d" % (n, seen[a.image_bytes])
        if save:
            for e in (warm, cold):
                assert not e.call("commit_edit", imgid=1, stack=stack).result(120).is_error
print("mask cache ok:", len(seen), "masks")
warm.close()
cold.close()
