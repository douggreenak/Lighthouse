#!/usr/bin/env python3
"""The combined sliders (Highlights / Whites, Shadows / Blacks, and in masking Saturation / Vibrance) carry their
partner along, and keep values set apart by an edit or an import until they are moved (pure)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import develop as d, local  # noqa: E402

v = d.neutral_values()
assert d.follow("shadhi.highlights", 0, 50, v) == ("toneequal.whites", 15)
assert d.follow("shadhi.shadows", 0, -50, v) == ("exposure.black", -10)
assert d.follow("exposure.exposure", 0, 1, v) is None and d.follow("colorbalancergb.saturation_global", 0, 5, v) is None
v["toneequal.whites"] = 40                       # as an import left it
assert d.follow("shadhi.highlights", -20, -10, v) == ("toneequal.whites", 43), "moved from where it is"
assert d.follow("shadhi.highlights", -20, 0, v) == ("toneequal.whites", 0), "the middle is no edit"
assert d.follow("shadhi.highlights", 0, 100, {"toneequal.whites": 90})[1] == 100, "within its range"
assert d.HIDDEN == {"toneequal.whites", "exposure.black"}

a = local.Adjustment(1)
a.set("colorbalancergb.saturation_global", 40)
a.set("shadhi.shadows", 60)
a.set("shadhi.highlights", -30)
assert a.value("colorbalancergb.vibrance") == 20 and a.value("exposure.black") == 12 and a.value("toneequal.whites") == -9
by_op = {e["operation"]: e for e in a.entries()}
assert abs(by_op["exposure"]["params"]["black"] + 0.012) < 1e-9 and by_op["toneequal"]["params"]["smoothing"] == 0.6
assert abs(by_op["colorbalancergb"]["params"]["vibrance"] - 0.2) < 1e-9
back = local.from_history([{"operation": o, "multi_priority": 1, "enabled": True, "fields": e["params"], "mask": e["mask"]}
                           for o, e in by_op.items()])[0]
for key in local.KEYS:
    assert abs(back.value(key) - a.value(key)) < 1e-6, key
a.set("shadhi.shadows", 0)
assert a.value("exposure.black") == 0
assert [local.LABELS[s.key] for s in local.SLIDERS if s.key not in local.PARTNERS][2:5] == \
    ["Highlights / Whites", "Shadows / Blacks", "Saturation / Vibrance"]
print("combined sliders ok")
