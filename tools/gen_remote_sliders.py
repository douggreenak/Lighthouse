#!/usr/bin/env python3
"""Write data/remote/sliders.js, the slider table of the companion web page, from clients/linux develop.py.

The page needs the same sliders, ranges and slider-to-module mapping as the apps. Run this after changing develop.py;
`--check` exits 1 when the file is out of date (the Linux test suite does that).
"""
import importlib.util
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "remote", "sliders.js")

# the tabs share a narrow column: the words the editor's own buttons use
SHORT = {"tone": "Tone", "hsl": "Color", "grading": "Grading"}


def build():
    spec = importlib.util.spec_from_file_location("develop", os.path.join(ROOT, "clients/linux/lighthouse_gtk/develop.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["develop"] = mod
    spec.loader.exec_module(mod)
    sections = []
    for sec in mod.SECTIONS:
        groups = []
        for g in sec.groups:
            sl = []
            for s in g.sliders:
                extra = {"track": mod.TRACKS[s.key]} if s.key in mod.TRACKS else {}
                sl.append({**extra, "key": s.key, "label": s.label, "op": s.op, "field": s.field, "lo": s.lo, "hi": s.hi,
                           "step": s.step, "neutral": s.neutral, "factor": s.factor, "offset": s.offset,
                           "unit": s.unit, "dec": s.decimals, "signed": bool(s.signed)})
            groups.append({"title": g.title, "sliders": sl})
        sections.append({"id": sec.id, "title": SHORT.get(sec.id, sec.title), "groups": groups})
    text = "// made by tools/gen_remote_sliders.py from clients/linux/lighthouse_gtk/develop.py: do not edit\n"
    text += "var LH_SECTIONS = " + json.dumps(sections, ensure_ascii=True, separators=(",", ":")) + ";\n"
    text += "var LH_FIXED = " + json.dumps(mod.FIXED, separators=(",", ":")) + ";\n"
    text += "var LH_COMBINED = " + json.dumps(mod.COMBINED, separators=(",", ":")) + ";\n"
    text += "var LH_EXTRA = " + json.dumps(mod.EXTRA, separators=(",", ":")) + ";\n"
    spec = importlib.util.spec_from_file_location(
        "lighthouse_gtk.local", os.path.join(ROOT, "clients/linux/lighthouse_gtk/local.py"))
    sys.path.insert(0, os.path.join(ROOT, "clients/linux"))
    local = importlib.import_module(spec.name)
    mask = [{"key": s.key, "label": local.LABELS[s.key], "lo": s.lo, "hi": s.hi, "step": s.step, "neutral": s.neutral,
             "unit": s.unit, "dec": s.decimals, "signed": bool(s.signed), **({"track": mod.TRACKS[s.key]} if s.key in mod.TRACKS else {})}
            for s in local.SLIDERS if s.key not in local.PARTNERS]
    text += "var LH_MASK = " + json.dumps(mask, ensure_ascii=True, separators=(",", ":")) + ";\n"
    return text


if __name__ == "__main__":
    text = build()
    if "--check" in sys.argv:
        cur = open(OUT).read() if os.path.exists(OUT) else ""
        sys.exit(0 if cur == text else 1)
    open(OUT, "w").write(text)
    print("wrote", OUT, len(text), "bytes")
