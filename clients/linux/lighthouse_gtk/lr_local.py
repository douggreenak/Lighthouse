"""Lightroom's local adjustments (the masks under MaskGroupBasedCorrections in a catalog) as local-adjustment
stack entries. Free of GTK. Brushes and radial gradients are read; the rest is reported by name.

Geometry is checked against a real Lightroom Classic 15 catalog (see test_lightroom.py); the brush radius and the
radial feather are Lightroom-internal scales and are mapped approximately.
"""
import re

from .lightroom import MAP, _number
from .local import Adjustment, SLIDERS, default_shape

_TOK = re.compile(r'\s*(?:([A-Za-z_]\w*)\s*=|(")((?:[^"\\]|\\.)*)"|([{}])|([^\s,{}=]+))')
# Lightroom's local slider names; each is the global slider's name with "Local" in front
LOCAL = {"Local" + k: v for k, v in MAP.items()}
LOCAL.update({"LocalExposure2012": MAP["Exposure2012"], "LocalContrast2012": MAP["Contrast2012"]})


def parse_tree(text, start=None):
    """The Lua-style table at/after `start` as nested dicts (name = value) and lists (positional), values as
    strings."""
    pos = [text.find("{") if start is None else start]

    def val():
        m = _TOK.match(text, pos[0])
        if m.group(4) == "{":
            return table()
        pos[0] = m.end()
        return m.group(3) if m.group(2) else m.group(5)

    def table():
        pos[0] = _TOK.match(text, pos[0]).end(4)
        named, items = {}, []
        while pos[0] < len(text):
            m = _TOK.match(text, pos[0])
            if not m:
                pos[0] += 1
                continue
            if m.group(4) == "}":
                pos[0] = m.end()
                break
            if m.group(1):
                pos[0] = m.end()
                named[m.group(1)] = val()
            else:
                items.append(val())
        return named if named or not items else items

    return table() if pos[0] >= 0 else {}


def corrections(lua):
    """The MaskGroupBasedCorrections list in a settings text, or []."""
    i = lua.find("MaskGroupBasedCorrections")
    if i < 0:
        return []
    tree = parse_tree(lua, lua.find("{", i))
    return tree if isinstance(tree, list) else []


def _flag(v):
    return str(v).lower() == "true"


def _stroke(mask, size_scale):
    pts = []
    for d in mask.get("Dabs", []) if isinstance(mask.get("Dabs"), list) else []:
        parts = str(d).split()
        if len(parts) == 3 and parts[0] == "d":
            pts.append([min(1.0, max(0.0, float(parts[1]))), min(1.0, max(0.0, float(parts[2])))])
    if not pts:
        return None
    size = (_number(mask.get("Radius")) or 0.05) * size_scale
    return {"type": "brush", "points": pts, "size": max(0.002, min(0.5, size)), "hardness": 0.5,
            "density": max(0.0, min(1.0, _number(mask.get("Flow")) or 1.0))}


def _radial(m, aspect):
    left, right, top, bottom = (_number(m.get(k)) for k in ("Left", "Right", "Top", "Bottom"))
    if None in (left, right, top, bottom):
        return None
    w, h = (aspect, 1.0) if aspect >= 1 else (1.0, 1 / aspect)       # image size in units of its shorter side
    feather = (_number(m.get("Feather")) or 0) / 100
    return {"type": "ellipse", "center": [(left + right) / 2, (top + bottom) / 2],
            "radius": [max(0.005, abs(right - left) / 2 * w), max(0.005, abs(bottom - top) / 2 * h)],
            "rotation": _number(m.get("Angle")) or 0.0, "border": max(0.005, feather * 0.25)}


def _shapes(correction, aspect, out_unsupported):
    """(shapes, invert) for one correction; shapes is empty when nothing in it can be drawn."""
    shapes, invert = [], False
    for group in correction.get("CorrectionMasks", []):
        if not isinstance(group, dict):
            continue
        kind = group.get("What", "")
        if _flag(group.get("MaskInverted")):
            invert = True
        if kind == "Mask/Aggregate":
            subs = group.get("Masks", [])
            for sub in subs if isinstance(subs, list) else []:
                s = _stroke(sub, 1.0) if sub.get("What") == "Mask/Paint" else None
                if s:
                    shapes.append(s)
                elif sub.get("What") != "Mask/Paint":
                    out_unsupported.add(sub.get("What", "mask"))
        elif kind == "Mask/CircularGradient":
            s = _radial(group, aspect)
            if s:
                shapes.append(s)
                if not _flag(group.get("Flipped")):     # Lightroom's "flipped" is the usual inside-the-oval case
                    invert = not invert
        else:
            out_unsupported.add(kind or "mask")
    return shapes, invert


def _local_scale(name):
    """A mask's settings are stored as fractions: -1..1 for -100..100, and exposure in quarters of its -4..4 stops."""
    return 4 if name.startswith("LocalExposure") else 100


def adjustments(lua, aspect, table):
    """(adjustments, unsupported) from a settings text: Adjustment objects with their masks and slider values,
    and the names of mask kinds that were not read. `table` is the develop slider table, for ranges."""
    found, unsupported = [], set()
    for c in corrections(lua):
        if not isinstance(c, dict) or not _flag(c.get("CorrectionActive", "true")):
            continue
        values = {}
        for name, raw in c.items():
            n = _number(raw)
            if name in LOCAL and n is not None:
                key, scale = LOCAL[name]
                s = table.get(key)
                if s is not None and n != 0:
                    values[key] = max(s.lo, min(s.hi, n * scale * _local_scale(name)
                                                * (_number(c.get("CorrectionAmount")) or 1)))
        shapes, invert = _shapes(c, aspect, unsupported)
        if not shapes or not any(k in values for k in (s.key for s in SLIDERS)):
            continue
        found.append((shapes, invert, values))
    return found, sorted(unsupported)


def stack(adjusts):
    """Render-stack entries for what `adjustments` found: one instance per shape, from instance 1."""
    out, k = [], 0
    for shapes, invert, values in adjusts:
        for shape in shapes:
            k += 1
            if k > 6:
                return out
            a = Adjustment(k, shape=dict(shape), invert=invert, values=dict(values))
            out.extend(a.entries())
    return out
