import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from lighthouse_gtk.settings import stack_from_history, only_sections, describe

h = [
    {"operation": "exposure", "enabled": True, "multi_priority": 0, "fields": {"exposure": 0.3}},
    {"operation": "exposure", "enabled": True, "multi_priority": 0, "fields": {"exposure": 0.5}},
    {"operation": "colorin", "enabled": True, "multi_priority": 0, "fields": {"x": 1}},
    {"operation": "sharpen", "enabled": False, "multi_priority": 1, "fields": {"radius": 2}},
    {"operation": "channelmixerrgb", "enabled": True, "multi_priority": 0, "multi_name": "_builtin_x", "fields": {"a": 1}},
    {"operation": "curve", "enabled": True, "multi_priority": 0, "fields": {"nodes": [1, 2]}},
    {"operation": "colorbalancergb", "enabled": False, "multi_priority": 0, "fields": {"saturation": 2.0, "mode": "x"}},
]
s = stack_from_history(h)
assert [e["operation"] for e in s] == ["colorbalancergb", "exposure"], s
assert s[1]["params"] == {"exposure": 0.5}
assert s[0]["enabled"] is False
assert only_sections(s, {"exposure"}) == [s[1]]
assert describe(0, "a.jpg") == "a.jpg has no edits to copy"
assert describe(1, "a.jpg") == "Copied 1 edit from a.jpg"
print("settings test ok")
