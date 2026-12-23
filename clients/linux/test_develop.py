#!/usr/bin/env python3
"""Tests for the develop panels' mapping (no display or engine needed)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.develop import (ALL, SECTIONS, is_edited, neutral_values,  # noqa: E402
                                    ops_in_stack, stack_for, values_from_history)
from lighthouse_gtk.app_text import rating_text  # noqa: E402


def main():
    assert len({s.key for s in ALL}) == len(ALL), "slider keys must be unique"
    for s in ALL:
        assert s.lo < s.hi and s.lo <= s.neutral <= s.hi, s
    v = neutral_values()
    assert stack_for(v) == []

    v["exposure.exposure"] = 0.5
    v["shadhi.shadows"] = 30
    st = stack_for(v)
    ops = {e["operation"]: e for e in st}
    assert set(ops) == {"exposure", "shadhi"}, ops
    # a module's whole parameter set is sent, so the untouched slider is explicit
    assert ops["shadhi"]["params"] == {"highlights": 0.0, "shadows": 30.0}
    assert ops_in_stack(st) == {"exposure", "shadhi"}

    # the engine field is the slider value times its factor
    v = neutral_values()
    v["colorbalancergb.contrast"] = 50
    assert stack_for(v)[0]["params"]["contrast"] == 0.5
    v = neutral_values()
    v["exposure.black"] = 100
    assert stack_for(v)[0]["params"]["black"] == -0.1, "Blacks is inverted"

    # a slider whose neutral is not zero must not switch its module on at rest
    v = neutral_values()
    assert v["channelmixerrgb.rel_temperature"] == 6500 and stack_for(v) == []
    v["channelmixerrgb.rel_temperature"] = 5000
    p = stack_for(v)[0]["params"]
    assert p == {"illuminant": "DT_ILLUMINANT_D", "rel_temperature": 5000, "rel_tint": 0}, p
    v["channelmixerrgb.rel_tint"] = 20
    assert stack_for(v)[0]["params"]["rel_tint"] == 20
    # Lightroom's absolute temperature is set as given, and a slider move takes over from it
    v = neutral_values()
    v["channelmixerrgb.temperature"] = 5200
    assert stack_for(v) == [{"operation": "channelmixerrgb", "params": {"illuminant": "DT_ILLUMINANT_D", "temperature": 5200.0}}]
    v["channelmixerrgb.rel_temperature"] = 7000
    assert stack_for(v)[0]["params"]["rel_temperature"] == 7000 and len(stack_for(v)) == 1
    v = neutral_values()
    v["vignette.brightness"] = -50
    assert stack_for(v)[0]["params"]["saturation"] == 0.0, "the vignette darkens, it does not also drain the colour"

    # resetting a slider switches the module off rather than leaving it applied
    back = stack_for(neutral_values(), active_ops={"exposure", "shadhi"})
    assert all(e == {"operation": e["operation"], "enabled": False} for e in back), back
    assert {e["operation"] for e in back} == {"exposure", "shadhi"}

    hist = [
        {"operation": "exposure", "enabled": True, "multi_priority": 0,
         "fields": {"exposure": 1.25}},
        {"operation": "shadhi", "enabled": False, "multi_priority": 0,
         "fields": {"shadows": 50.0, "highlights": -50.0}},
        {"operation": "colorbalancergb", "enabled": True, "multi_priority": 1,
         "fields": {"vibrance": 0.9}},
        {"operation": "colorbalancergb", "enabled": True, "multi_priority": 0,
         "fields": {"contrast": 0.25}},
        # an auto-applied color calibration is not a temperature edit of ours
        {"operation": "channelmixerrgb", "enabled": True, "multi_priority": 0,
         "fields": {"temperature": 4000.0, "illuminant": "DT_ILLUMINANT_CUSTOM"}},
        {"operation": "exposure", "enabled": True, "multi_priority": 0,
         "fields": {"exposure": 0.75}},
    ]
    r = values_from_history(hist)
    assert r["exposure.exposure"] == 0.75, "the last entry wins"
    assert r["shadhi.shadows"] == 0.0, "a disabled module reads as neutral"
    assert r["colorbalancergb.vibrance"] == 0.0, "other instances are ignored"
    assert abs(r["colorbalancergb.contrast"] - 25) < 1e-9, "engine value / factor"
    assert r["channelmixerrgb.rel_temperature"] == 6500, "not ours"
    assert len(r) == len(ALL)

    # HSL sliders carry an offset: saturation 1.0 in the engine is 0 on the slider
    hsl = values_from_history([{"operation": "colorequal", "enabled": True, "multi_priority": 0,
                                "fields": {"sat_red": 1.4, "hue_blue": 15.0, "bright_green": 0.7}}])
    assert abs(hsl["colorequal.sat_red"] - 40) < 1e-9 and abs(hsl["colorequal.hue_blue"] - 30) < 1e-9
    assert abs(hsl["colorequal.bright_green"] + 30) < 1e-9
    st = stack_for(dict(neutral_values(), **{"colorequal.sat_red": 40, "colorequal.hue_blue": 30}), set())
    p = [e for e in st if e["operation"] == "colorequal"][0]["params"]
    assert abs(p["sat_red"] - 1.4) < 1e-9 and abs(p["hue_blue"] - 15) < 1e-9
    assert abs(p["sat_green"] - 1.0) < 1e-9, "a neutral slider is 1.0 in the engine"

    sec = {s.id: s for s in SECTIONS}
    assert not is_edited(sec["basic"], neutral_values())
    assert is_edited(sec["basic"], dict(neutral_values(), **{"exposure.exposure": 1}))

    assert rating_text(3) == "★★★☆☆"
    assert rating_text(3, rejected=True) == "rejected", "a reject keeps its stars in the engine"
    assert rating_text(-1) == "rejected"
    print("develop mapping test ok")


if __name__ == "__main__":
    main()
