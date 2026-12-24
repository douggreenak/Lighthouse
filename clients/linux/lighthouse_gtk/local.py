"""Local adjustments: a few sliders applied through a gradient or an ellipse, over part of the picture.

Each adjustment is its own instance (multi_priority 1, 2, ...) of the modules its sliders belong to, all
sharing one mask. Free of GTK so it can be tested without a display. Coordinates are fractions of the image.
"""
import colorsys
from dataclasses import dataclass, field

from .develop import ALL, EXTRA, FIXED, LOCAL_COMBINED, follow, neutral_values

MAX_ADJUSTMENTS = 6
KINDS = (("gradient", "Linear gradient"), ("ellipse", "Radial"), ("brush", "Brush"), ("luminance", "Luminance range"),
         ("color", "Color range"))
KEYS = ("channelmixerrgb.rel_temperature", "channelmixerrgb.rel_tint", "exposure.exposure", "colorbalancergb.contrast", "shadhi.highlights", "shadhi.shadows",
        "colorbalancergb.saturation_global", "contrastntexture.gain_coarse", "contrastntexture.gain_fine",
        "hazeremoval.strength", "soften.amount", "sharpen.amount", "nlmeans.luma", "nlmeans.chroma",
        "toneequal.whites", "exposure.black", "colorbalancergb.vibrance")
PARTNERS = frozenset(partner for partner, _share in LOCAL_COMBINED.values())    # set through another's row
_BY_KEY = {s.key: s for s in ALL}
SLIDERS = tuple(_BY_KEY[k] for k in KEYS)
LABELS = {"exposure.exposure": "Exposure", "colorbalancergb.contrast": "Contrast",
          "shadhi.highlights": "Highlights / Whites", "shadhi.shadows": "Shadows / Blacks",
          "colorbalancergb.saturation_global": "Saturation / Vibrance",
          "contrastntexture.gain_coarse": "Clarity", "contrastntexture.gain_fine": "Texture",
          "channelmixerrgb.rel_temperature": "Temp", "channelmixerrgb.rel_tint": "Tint", "hazeremoval.strength": "Dehaze", "soften.amount": "Glow",
          "sharpen.amount": "Sharpness", "nlmeans.luma": "Noise reduction", "nlmeans.chroma": "Color noise reduction"}
_OPS = tuple(dict.fromkeys(s.op for s in SLIDERS))


def neutral(key):
    """The value at which the slider `key` changes nothing."""
    return _BY_KEY[key].neutral


def mask_model(models):
    """The model to use for subject selection from a list_ai_models answer: the default one for the task, or
    the first. None when the engine has none."""
    ours = [m for m in models if m.get("task") == "mask"]
    return next((m for m in ours if m.get("default")), ours[0] if ours else None)


RANGE_KINDS = ("luminance", "color")
# drawn masks a brush can take away from. a painted mask erases with its own strokes, and a selection (a raster
# mask) cannot be combined with drawn shapes
ERASABLE = ("gradient", "ellipse", "path")


def default_shape(kind):
    if kind == "luminance":
        return {"type": "luminance", "range": [0.5, 1.0], "feather": 0.1}
    if kind == "color":
        return {"type": "color", "hue": 215.0, "width": 60.0, "feather": 0.05}
    if kind == "brush":
        # points are what the user painted, as fractions of the image; size is the brush radius as a fraction of the width
        # "px" is the brush radius on screen: what the user sets, whatever the zoom. A stroke is stored with the
        # fraction of the image's width that radius was when it was painted (its own `size`, in `cfg`)
        return {"type": "brush", "points": [], "size": 0.05, "hardness": 0.5, "density": 1.0, "px": 30.0}
    if kind == "ellipse":
        return {"type": "ellipse", "center": [0.5, 0.5], "radius": [0.25, 0.2], "rotation": 90.0, "border": 0.1}
    return {"type": "gradient", "anchor": [0.5, 0.5], "rotation": 0.0, "compression": 0.3, "curvature": 0.0}


def strokes(shape):
    """A brush's points as separate strokes: `breaks` holds the index where each new stroke (after the first) starts, so
    two spots painted apart are not joined by a line."""
    pts = shape.get("points", [])
    cuts = sorted({b for b in shape.get("breaks", []) if 0 < b < len(pts)})
    out, last = [], 0
    for c in cuts + [len(pts)]:
        if c > last:
            out.append(pts[last:c])
        last = c
    return out


def stroke_cfg(shape, i):
    """(size, hardness) of stroke `i`: each stroke keeps the brush it was painted with, so resizing the brush
    afterward (the wheel, the slider) changes the next stroke and not the ones already there."""
    cfg = shape.get("cfg") or []
    if i < len(cfg):
        return cfg[i]["size"], cfg[i]["hardness"]
    return shape["size"], shape["hardness"]


def stroke_op(shape, i):
    """"add" or "subtract" (erasing) for stroke `i`."""
    cfg = shape.get("cfg") or []
    return cfg[i].get("op", "add") if i < len(cfg) else "add"


def begin_stroke(shape, op="add"):
    """The next painted point starts a new stroke, painted with the brush as it is now (`op` "subtract" erases)."""
    n = len(shape["points"])
    if n and n not in shape.setdefault("breaks", []):
        shape["breaks"].append(n)
    done = len(strokes(shape)) if n else 0          # strokes before this one
    cfg = shape.setdefault("cfg", [])
    while len(cfg) < done:                          # an older shape without per-stroke brushes
        cfg.append({"size": shape["size"], "hardness": shape["hardness"]})
    del cfg[done:]
    cfg.append({"size": shape["size"], "hardness": shape["hardness"], "op": op})


@dataclass
class Adjustment:
    k: int                                   # the module instance (multi_priority) this adjustment lives in
    shape: dict = field(default_factory=lambda: default_shape("gradient"))
    opacity: float = 100.0
    invert: bool = False
    feather: float = 0.0                     # 0..1: softens the edge of the whole mask (any kind)
    strengthen: bool = False                 # brush: strokes that overlap add up; off, the strongest one counts
    values: dict = field(default_factory=dict)    # slider key -> value, neutral when missing
    active_ops: set = field(default_factory=set)  # modules already switched on in the image's history
    removed: bool = False
    refine: dict | None = None    # a luminance or color range the mask is limited to (or, "op" subtract, kept out of)

    erase: dict | None = None     # a brush whose strokes are taken away from a drawn mask

    @property
    def kind(self):
        return self.shape["type"]

    def eraser(self):
        """The erasing brush as something the picture can be painted on, the same object each time."""
        if self.erase is None:
            self.erase = default_shape("brush")
        found = getattr(self, "_eraser", None)
        if found is None:
            found = self._eraser = Eraser(self)
        return found

    def value(self, key):
        return self.values.get(key, _BY_KEY[key].neutral)

    def set(self, key, value):
        """A slider of the masking panel moved: its partner goes with it."""
        found = follow(key, self.value(key), value, self.values, LOCAL_COMBINED)
        self.values[key] = value
        if found:
            self.values[found[0]] = found[1]

    def empty(self):
        """A brush with nothing painted yet (or only erased) has no mask to send."""
        if self.shape["type"] != "brush":
            return False
        return not any(stroke_op(self.shape, i) == "add" for i, _p in enumerate(strokes(self.shape)))

    def mask(self):
        if self.shape["type"] == "brush":
            shapes = []
            for i, pts in enumerate(strokes(self.shape)):
                size, hardness = stroke_cfg(self.shape, i)
                one = {k: v for k, v in self.shape.items() if k not in ("breaks", "cfg", "px", "op")}
                one |= {"points": pts, "size": size, "hardness": hardness}
                if stroke_op(self.shape, i) == "subtract":
                    one["op"] = "subtract"
                shapes.append(one)
        else:
            shapes = [dict(self.shape)]
            if self.erase and self.kind in ERASABLE:
                for i, pts in enumerate(strokes(self.erase)):
                    size, hardness = stroke_cfg(self.erase, i)
                    one = {k: v for k, v in self.erase.items() if k not in ("breaks", "cfg", "px", "op")}
                    shapes.append(one | {"points": pts, "size": size, "hardness": hardness, "op": "subtract"})
        if self.refine:
            shapes.append(dict({"op": "intersect"}, **self.refine))
        out = {"shapes": shapes, "opacity": self.opacity, "invert": self.invert}
        if self.feather > 0:
            out["feather"] = self.feather
        if self.strengthen and self.shape["type"] == "brush":
            out["strengthen"] = True
        return out

    def entries(self):
        """The stack entries that make the image match this adjustment."""
        out = []
        for op in _OPS:
            mine = [s for s in SLIDERS if s.op == op]
            on = not self.removed and not self.empty() and any(not s.is_neutral(self.value(s.key)) for s in mine)
            if on:
                params = dict(FIXED.get(op, {}), **EXTRA.get(op, {}))
                # a module's other fields stay at their defaults; only the sliders we own are set
                for s in mine:
                    params[s.field] = self.value(s.key) * s.factor + s.offset
                out.append({"operation": op, "multi_priority": self.k, "create": True, "params": params,
                            "mask": self.mask()})
            elif op in self.active_ops:
                out.append({"operation": op, "multi_priority": self.k, "enabled": False})
        return out

    def commit(self, entries):
        """Remember which modules this adjustment has switched on, after its entries were sent."""
        on = {e["operation"] for e in entries if e.get("enabled", True)}
        off = {e["operation"] for e in entries if not e.get("enabled", True)}
        self.active_ops = (self.active_ops | on) - off


class Eraser:
    """Stands in for an adjustment while its erasing brush is painted: every stroke takes away."""

    adds_only = True             # Alt has nothing further to erase here
    strengthen = False
    invert = False
    values: dict = {}
    opacity = 100.0
    feather = 0.0
    removed = False

    def __init__(self, owner):
        self.owner = owner
        self.k = owner.k

    @property
    def shape(self):
        return self.owner.erase

    kind = "brush"


def range_around(shape, r, g, b):
    """Center a luminance or color range on a color picked from the photo (0 to 1 each)."""
    if shape["type"] == "luminance":
        y = 0.2126 * r + 0.7152 * g + 0.0722 * b
        shape["range"] = [round(max(y - 0.15, 0), 2), round(min(y + 0.15, 1), 2)]
    elif max(r, g, b) > min(r, g, b):      # gray has no hue to pick
        shape["hue"] = round(colorsys.rgb_to_hsv(r, g, b)[0] * 360) % 360


def eye_shape(x, y, radius):
    """The round mask over a glowing pupil clicked at (x, y), fractions of the picture."""
    return {"type": "ellipse", "center": [x, y], "radius": [radius, radius], "rotation": 90.0, "border": round(radius * 0.3, 4)}


def fix_eye(adjustment, r, g, b):
    """Darken and gray the glow under the mask, limited to the color clicked (red, or the green and yellow of a pet's
    eyes) so the skin or fur around it is left alone. A white glow has no color to limit it to."""
    if max(r, g, b) - min(r, g, b) > 0.15:
        hue = round(colorsys.rgb_to_hsv(r, g, b)[0] * 360) % 360
        adjustment.refine = {"type": "color", "hue": float(hue), "width": 32.0, "feather": 0.01}
    adjustment.values["colorbalancergb.saturation_global"] = -100.0
    adjustment.values["exposure.exposure"] = -1.5


# where each color of the mixer sits on the color wheel, for picking one from the photo
MIXER_HUES = (("Red", 0), ("Orange", 30), ("Yellow", 55), ("Green", 115), ("Aqua", 180), ("Blue", 222), ("Purple", 270),
              ("Magenta", 315))


def mixer_color(r, g, b):
    """The color mixer's name for a picked color (0 to 1 each), or None for a gray."""
    hue, saturation, _value = colorsys.rgb_to_hsv(r, g, b)
    if saturation < 0.08:
        return None
    return min(MIXER_HUES, key=lambda c: min(abs(c[1] - hue * 360), 360 - abs(c[1] - hue * 360)))[0]


def stack(adjustments):
    return [e for a in adjustments for e in a.entries()]


def new_adjustment(existing, kind, shape=None):
    """A fresh adjustment in the lowest free instance, or None when all are used. `shape` is given for a subject
    (an outline traced by the AI); otherwise it is the default shape of `kind`."""
    used = {a.k for a in existing if not a.removed}
    for k in range(1, MAX_ADJUSTMENTS + 1):
        if k not in used:
            return Adjustment(k, dict(shape) if shape else default_shape(kind))
    return None


def from_history(history):
    """The adjustments saved in a get_history result: enabled instances above 0 that carry a mask."""
    latest = {}
    for item in history:
        k = item.get("multi_priority", 0)
        if k > 0 and item["operation"] in _OPS:
            latest[(k, item["operation"])] = item
    found = {}
    for (k, op), item in sorted(latest.items()):
        a = found.setdefault(k, Adjustment(k))
        if not item.get("enabled"):
            continue
        mask = item.get("mask")
        if mask and mask.get("shapes"):
            mask = dict(mask, shapes=list(mask["shapes"]))
            # a range after the first shape limits the mask; it is not another stroke
            if len(mask["shapes"]) > 1 and mask["shapes"][-1].get("type") in RANGE_KINDS:
                a.refine = dict(mask["shapes"].pop())
            a.shape = dict(mask["shapes"][0])
            a.shape.pop("op", None)             # per stroke, in cfg
            if a.shape.get("type") == "brush":
                brushes = [sh for sh in mask["shapes"] if sh.get("type") == "brush"]
                a.shape["cfg"] = [{"size": sh.get("size", 0.05), "hardness": sh.get("hardness", 0.5),
                                   "op": sh.get("op", "add")} for sh in brushes]
                a.shape["size"], a.shape["hardness"] = a.shape["cfg"][-1]["size"], a.shape["cfg"][-1]["hardness"]
            gone = [sh for sh in mask["shapes"][1:] if sh.get("type") == "brush" and sh.get("op") == "subtract"]
            if a.shape.get("type") in ERASABLE and gone:
                brush = default_shape("brush")
                for sh in gone:
                    begin_stroke(brush)
                    brush["points"] += [list(p) for p in sh["points"]]
                    brush["cfg"][-1].update(size=sh.get("size", 0.05), hardness=sh.get("hardness", 0.5))
                last = brush["cfg"][-1]
                brush["size"], brush["hardness"] = last["size"], last["hardness"]
                del brush["px"]        # the on-screen size follows from `size` when it is painted again
                a.erase = brush
            if a.shape.get("type") == "brush" and len(mask["shapes"]) > 1:
                # one brush shape per stroke in the engine; one shape with breaks here
                pts, breaks = [], []
                for sh in mask["shapes"]:
                    if sh.get("type") != "brush":
                        continue
                    if pts:
                        breaks.append(len(pts))
                    pts += [list(p) for p in sh["points"]]
                a.shape["points"], a.shape["breaks"] = pts, breaks
            a.opacity = float(mask.get("opacity", 100))
            a.feather = float(mask.get("feather", 0) or 0)
            a.strengthen = bool(mask.get("strengthen", False))
            a.invert = bool(mask.get("invert", False))
        a.active_ops.add(op)
        fields = item.get("fields", {})
        for s in SLIDERS:
            v = fields.get(s.field) if s.op == op else None
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                a.values[s.key] = (float(v) - s.offset) / s.factor
    return [a for _k, a in sorted(found.items()) if a.active_ops]
