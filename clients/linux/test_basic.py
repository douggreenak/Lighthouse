#!/usr/bin/env python3
"""Tests for the Basic panel mapping (no display or engine needed)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.basic import (SLIDERS, ops_in_stack, rating_text,  # noqa: E402
                                  stack_for, values_from_history, zero_values)


def main():
    v = zero_values()
    assert stack_for(v) == []

    v[("exposure", "exposure")] = 0.5
    v[("shadhi", "shadows")] = 30
    st = stack_for(v)
    ops = {e["operation"]: e for e in st}
    assert set(ops) == {"exposure", "shadhi"}, ops
    # a module's whole parameter set is sent, so the untouched slider is explicit
    assert ops["shadhi"]["params"] == {"highlights": 0.0, "shadows": 30}
    assert ops_in_stack(st) == {"exposure", "shadhi"}

    # resetting a slider switches the module off rather than leaving it applied
    back = stack_for(zero_values(), active_ops={"exposure", "shadhi"})
    assert all(e == {"operation": e["operation"], "enabled": False} for e in back), back
    assert {e["operation"] for e in back} == {"exposure", "shadhi"}

    hist = [
        {"operation": "exposure", "enabled": True, "multi_priority": 0,
         "fields": {"exposure": 1.25}},
        {"operation": "shadhi", "enabled": False, "multi_priority": 0,
         "fields": {"shadows": 50.0, "highlights": -50.0}},
        {"operation": "colorbalancergb", "enabled": True, "multi_priority": 1,
         "fields": {"vibrance": 0.9}},
        {"operation": "exposure", "enabled": True, "multi_priority": 0,
         "fields": {"exposure": 0.75}},
    ]
    r = values_from_history(hist)
    assert r[("exposure", "exposure")] == 0.75, "the last entry wins"
    assert r[("shadhi", "shadows")] == 0.0, "a disabled module reads as zero"
    assert r[("colorbalancergb", "vibrance")] == 0.0, "other instances are ignored"
    assert len(r) == len(SLIDERS)
    assert rating_text(3) == "\u2605\u2605\u2605\u2606\u2606"
    assert rating_text(3, rejected=True) == "rejected", "a reject keeps its stars in the engine"
    assert rating_text(-1) == "rejected"
    print("basic panel mapping test ok")


if __name__ == "__main__":
    main()
