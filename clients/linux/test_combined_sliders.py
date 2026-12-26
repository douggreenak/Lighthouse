#!/usr/bin/env python3
"""Highlights, Whites, Shadows and Blacks are four sliders next to each other that each move only their own setting, in
the main panel and in a mask. A mask's one Saturation / Vibrance slider still carries vibrance along (pure)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import develop as d, local  # noqa: E402

FOUR = ["shadhi.highlights", "toneequal.whites", "shadhi.shadows", "exposure.black"]
NAMES = ["Highlights", "Whites", "Shadows", "Blacks"]

tone = next(g for g in d.SECTIONS[0].groups if g.title == "Tone")
assert [s.label for s in tone.sliders] == ["Exposure", "Contrast"] + NAMES
assert [s.key for s in tone.sliders][2:] == FOUR
assert [local.LABELS[s.key] for s in local.SLIDERS if s.key not in local.PARTNERS][4:9] == NAMES + ["Saturation / Vibrance"]

v = d.neutral_values()
for key in FOUR + ["exposure.exposure"]:
    assert d.follow(key, 0, 50, v) is None, key

a = local.Adjustment(1)
for key, value in zip(FOUR, (-30, 25, 60, -10)):
    a.set(key, value)
assert [a.value(k) for k in FOUR] == [-30, 25, 60, -10]
a.set("shadhi.highlights", 0)
assert a.value("toneequal.whites") == 25, "resetting one leaves the other"
a.set("colorbalancergb.saturation_global", 40)
assert a.value("colorbalancergb.vibrance") == 20

by_op = {e["operation"]: e for e in a.entries()}
assert abs(by_op["exposure"]["params"]["black"] - 0.01) < 1e-9 and by_op["toneequal"]["params"]["smoothing"] == 0.6
back = local.from_history([{"operation": o, "multi_priority": 1, "enabled": True, "fields": e["params"], "mask": e["mask"]}
                           for o, e in by_op.items()])[0]
for key in local.KEYS:
    assert abs(back.value(key) - a.value(key)) < 1e-6, key
print("tone sliders ok")
