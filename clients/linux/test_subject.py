#!/usr/bin/env python3
"""Subject selection: choosing the model, and a traced outline as a local adjustment (pure)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import local, local_overlay as ov  # noqa: E402
from lighthouse_gtk.local import mask_model  # noqa: E402

models = [{"id": "d", "task": "denoise", "default": True}, {"id": "a", "task": "mask"},
          {"id": "b", "task": "mask", "default": True}]
assert mask_model(models)["id"] == "b", "the default mask model"
assert mask_model(models[:2])["id"] == "a", "else the first mask model"
assert mask_model([models[0]]) is None and mask_model([]) is None

nodes = [[0.1, 0.1, 0.1, 0.1, 0.1, 0.1], [0.9, 0.1, 0.9, 0.1, 0.9, 0.1], [0.5, 0.9, 0.5, 0.9, 0.5, 0.9]]
shape = {"type": "path", "nodes": nodes, "border": 0.003}
a = local.new_adjustment([], "path", shape)
assert a.kind == "path" and a.shape == shape and a.shape is not shape and not a.empty()
a.values["exposure.exposure"] = 1.0
e = a.entries()
assert e and e[0]["mask"]["shapes"][0]["type"] == "path" and e[0]["mask"]["shapes"][0]["nodes"] == nodes
assert ov.handles(shape, (0, 0, 100, 100)) == {} and ov.hit(shape, (0, 0, 100, 100), 10, 10) is None
assert ov.nudge(shape, 1, 0) == shape, "an outline does not move"
six = [local.Adjustment(k) for k in range(1, 7)]
assert local.new_adjustment(six, "path", shape) is None, "all six used"

# a precise selection is a matte kept by the engine: nothing to drag, sent as it is and read back
raster = {"type": "raster", "matte": "abc.png"}
r = local.new_adjustment([], "raster", raster)
r.values["exposure.exposure"] = 1.0
assert r.entries()[0]["mask"]["shapes"] == [raster] and not r.empty()
assert ov.handles(raster, (0, 0, 100, 100)) == {} and ov.nudge(raster, 1, 0) == raster
assert local.from_history([{"operation": "exposure", "multi_priority": 1, "enabled": True, "fields": {"exposure": 1.0},
                            "mask": {"shapes": [raster]}}])[0].shape == raster
back = local.from_history([{"operation": "exposure", "multi_priority": 1, "enabled": True, "fields": {"exposure": 1.0},
                            "mask": {"shapes": [shape], "opacity": 80, "invert": True}}])
assert len(back) == 1 and back[0].kind == "path" and back[0].opacity == 80 and back[0].invert
print("subject ok")
