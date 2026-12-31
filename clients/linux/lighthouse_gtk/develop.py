"""The develop panels' sliders and how they map onto engine modules.

The same table as clients/macos/Sources/LighthouseCore/Develop.swift; keep the
two in step. Free of GTK so it can be tested without a display.

A slider's value is in UI units; the engine field is value * factor. `neutral`
is the UI value that means "no edit": a module whose sliders all sit at neutral
is left out of the stack, or switched off if it was on before.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Slider:
    label: str
    op: str          # engine module
    field: str       # parameter in that module
    lo: float
    hi: float
    step: float = 1.0
    neutral: float = 0.0
    factor: float = 1.0
    unit: str = ""
    decimals: int = 0
    signed: bool = True
    offset: float = 0.0     # engine value = value * factor + offset
    minimum: float = None   # the least the module takes; it refuses the whole save for less

    def engine(self, value):
        v = value * self.factor + self.offset
        return v if self.minimum is None else max(self.minimum, v)

    @property
    def key(self):
        return "%s.%s" % (self.op, self.field)

    def show(self, value):
        return ("%+.*f" if self.signed else "%.*f") % (self.decimals, value) + self.unit

    def is_neutral(self, value):
        return abs(value - self.neutral) <= (self.hi - self.lo) * 1e-6


@dataclass(frozen=True)
class Group:
    title: str | None
    sliders: tuple


@dataclass(frozen=True)
class Section:
    id: str
    title: str
    icon: str          # a symbolic icon name from the GNOME icon set
    groups: tuple

    @property
    def sliders(self):
        return tuple(s for g in self.groups for s in g.sliders)


def _g(title, *sliders):
    return Group(title, sliders)


S = Slider
SECTIONS = (
    Section("basic", "Basic", "preferences-system-symbolic", (
        _g("White balance",
           S("Temp", "channelmixerrgb", "rel_temperature", 2000, 11000, 50, 6500,
             unit=" K", signed=False),
           S("Tint", "channelmixerrgb", "rel_tint", -150, 150)),
        _g("Tone",
           S("Exposure", "exposure", "exposure", -5, 5, 0.05, unit=" EV", decimals=2),
           S("Contrast", "colorbalancergb", "contrast", -100, 100, factor=0.01),
           S("Highlights", "shadhi", "highlights", -100, 100),
           S("Whites", "toneequal", "whites", -100, 100, factor=0.02),
           S("Shadows", "shadhi", "shadows", -100, 100),
           S("Blacks", "exposure", "black", -100, 100, factor=-0.001)),
        _g("Presence",
           S("Texture", "contrastntexture", "gain_fine", -100, 100, factor=0.01),
           S("Clarity", "contrastntexture", "gain_coarse", -100, 100, factor=0.01),
           S("Dehaze", "hazeremoval", "strength", -100, 100, factor=0.01),
           S("Vibrance", "colorbalancergb", "vibrance", -100, 100, factor=0.01),
           S("Saturation", "colorbalancergb", "saturation_global", -100, 100, factor=0.01)),
    )),
    Section("tone", "Tone Equalizer", "view-continuous-symbolic", (
        _g(None,
           S("Deep blacks", "toneequal", "ultra_deep_blacks", -100, 100, factor=0.02),
           S("Blacks", "toneequal", "deep_blacks", -100, 100, factor=0.02),
           S("Dark", "toneequal", "blacks", -100, 100, factor=0.02),
           S("Shadows", "toneequal", "shadows", -100, 100, factor=0.02),
           S("Midtones", "toneequal", "midtones", -100, 100, factor=0.02),
           S("Highlights", "toneequal", "highlights", -100, 100, factor=0.02),
           S("Speculars", "toneequal", "speculars", -100, 100, factor=0.02)),
    )),
    Section("hsl", "HSL", "color-select-symbolic", (
        _g("Hue",
           S("Red", "colorequal", "hue_red", -100, 100, factor=0.5),
           S("Orange", "colorequal", "hue_orange", -100, 100, factor=0.5),
           S("Yellow", "colorequal", "hue_yellow", -100, 100, factor=0.5),
           S("Green", "colorequal", "hue_green", -100, 100, factor=0.5),
           S("Aqua", "colorequal", "hue_cyan", -100, 100, factor=0.5),
           S("Blue", "colorequal", "hue_blue", -100, 100, factor=0.5),
           S("Purple", "colorequal", "hue_lavender", -100, 100, factor=0.5),
           S("Magenta", "colorequal", "hue_magenta", -100, 100, factor=0.5)),
        _g("Saturation",
           S("Red", "colorequal", "sat_red", -100, 100, factor=0.01, offset=1.0),
           S("Orange", "colorequal", "sat_orange", -100, 100, factor=0.01, offset=1.0),
           S("Yellow", "colorequal", "sat_yellow", -100, 100, factor=0.01, offset=1.0),
           S("Green", "colorequal", "sat_green", -100, 100, factor=0.01, offset=1.0),
           S("Aqua", "colorequal", "sat_cyan", -100, 100, factor=0.01, offset=1.0),
           S("Blue", "colorequal", "sat_blue", -100, 100, factor=0.01, offset=1.0),
           S("Purple", "colorequal", "sat_lavender", -100, 100, factor=0.01, offset=1.0),
           S("Magenta", "colorequal", "sat_magenta", -100, 100, factor=0.01, offset=1.0)),
        _g("Luminance",
           S("Red", "colorequal", "bright_red", -100, 100, factor=0.01, offset=1.0),
           S("Orange", "colorequal", "bright_orange", -100, 100, factor=0.01, offset=1.0),
           S("Yellow", "colorequal", "bright_yellow", -100, 100, factor=0.01, offset=1.0),
           S("Green", "colorequal", "bright_green", -100, 100, factor=0.01, offset=1.0),
           S("Aqua", "colorequal", "bright_cyan", -100, 100, factor=0.01, offset=1.0),
           S("Blue", "colorequal", "bright_blue", -100, 100, factor=0.01, offset=1.0),
           S("Purple", "colorequal", "bright_lavender", -100, 100, factor=0.01, offset=1.0),
           S("Magenta", "colorequal", "bright_magenta", -100, 100, factor=0.01, offset=1.0)),
    )),
    Section("grading", "Color Grading", "applications-graphics-symbolic", (
        _g("Global",
           S("Hue", "colorbalancergb", "global_H", 0, 360, unit="\u00b0", signed=False),
           S("Amount", "colorbalancergb", "global_C", 0, 100, factor=0.01, signed=False)),
        _g("Shadows",
           S("Hue", "colorbalancergb", "shadows_H", 0, 360, unit="\u00b0", signed=False),
           S("Amount", "colorbalancergb", "shadows_C", 0, 100, factor=0.01, signed=False),
           S("Luminance", "colorbalancergb", "shadows_Y", -100, 100, factor=0.01)),
        _g("Midtones",
           S("Hue", "colorbalancergb", "midtones_H", 0, 360, unit="\u00b0", signed=False),
           S("Amount", "colorbalancergb", "midtones_C", 0, 100, factor=0.01, signed=False)),
        _g("Highlights",
           S("Hue", "colorbalancergb", "highlights_H", 0, 360, unit="\u00b0", signed=False),
           S("Amount", "colorbalancergb", "highlights_C", 0, 100, factor=0.01, signed=False)),
        _g("Overall",
           S("Hue shift", "colorbalancergb", "hue_angle", -180, 180, unit="\u00b0"),
           S("Chroma", "colorbalancergb", "chroma_global", -100, 100, factor=0.01),
           S("Brilliance", "colorbalancergb", "brilliance_global", -100, 100, factor=0.01)),
    )),
    Section("detail", "Detail", "find-location-symbolic", (
        _g("Sharpening",
           S("Amount", "sharpen", "amount", 0, 150, factor=0.01, signed=False),
           S("Radius", "sharpen", "radius", 0.5, 10, 0.1, 2, decimals=1, signed=False),
           S("Masking", "sharpen", "threshold", 0, 20, 0.1, 0.5, decimals=1, signed=False)),
        _g("Noise reduction",
           S("Luminance", "nlmeans", "luma", 0, 100, factor=0.01, signed=False),
           S("Color", "nlmeans", "chroma", 0, 100, factor=0.01, signed=False),
           S("Detail size", "nlmeans", "radius", 1, 8, 0.5, 2, decimals=1, signed=False)),
        _g("Defringe",
           S("Amount", "cacorrectrgb", "strength", 0, 100, factor=0.04, signed=False),
           S("Radius", "cacorrectrgb", "radius", 1, 50, neutral=5, signed=False)),
    )),
    Section("effects", "Effects", "starred-symbolic", (
        _g("Vignette",
           S("Amount", "vignette", "brightness", -100, 100, factor=0.01),
           S("Midpoint", "vignette", "scale", 0, 100, neutral=80, signed=False),
           S("Feather", "vignette", "falloff_scale", 0, 100, neutral=50, signed=False)),
        _g("Grain",
           S("Amount", "grain", "strength", 0, 100, signed=False),
           S("Size", "grain", "scale", 1, 30, 0.5, 7.5, decimals=1, signed=False)),
        _g("Glow",
           S("Amount", "soften", "amount", 0, 100, signed=False)),
        _g("Graduated filter",
           S("Density", "graduatednd", "density", -8, 8, 0.1, unit=" EV", decimals=1),
           S("Rotation", "graduatednd", "rotation", -180, 180, unit="\u00b0"),
           S("Position", "graduatednd", "offset", 0, 100, neutral=50, signed=False),
           S("Feather", "graduatednd", "hardness", 0, 100, signed=False)),
        _g("Split toning",
           S("Shadow hue", "splittoning", "shadow_hue", 0, 100, factor=0.01, signed=False),
           S("Shadow saturation", "splittoning", "shadow_saturation", 0, 100,
             factor=0.01, signed=False),
           S("Highlight hue", "splittoning", "highlight_hue", 0, 100, neutral=20,
             factor=0.01, signed=False),
           S("Highlight saturation", "splittoning", "highlight_saturation", 0, 100,
             factor=0.01, signed=False),
           S("Balance", "splittoning", "balance", 0, 100, neutral=50, factor=0.01,
             signed=False)),
        _g("Calibration",
           S("Red hue", "primaries", "red_hue", -100, 100, factor=0.0052359878),
           S("Red saturation", "primaries", "red_purity", -100, 100, factor=0.01, offset=1.0, minimum=0.01),
           S("Green hue", "primaries", "green_hue", -100, 100, factor=0.0052359878),
           S("Green saturation", "primaries", "green_purity", -100, 100, factor=0.01, offset=1.0, minimum=0.01),
           S("Blue hue", "primaries", "blue_hue", -100, 100, factor=0.0052359878),
           S("Blue saturation", "primaries", "blue_purity", -100, 100, factor=0.01, offset=1.0, minimum=0.01)),
    )),
    Section("geometry", "Geometry", "object-rotate-right-symbolic", (
        _g("Crop",
           S("Left", "crop", "cx", 0, 100, factor=0.01, signed=False),
           S("Top", "crop", "cy", 0, 100, factor=0.01, signed=False),
           S("Right", "crop", "cw", 0, 100, neutral=100, factor=0.01, signed=False),
           S("Bottom", "crop", "ch", 0, 100, neutral=100, factor=0.01, signed=False)),
        _g("Straighten",
           S("Angle", "ashift", "rotation", -45, 45, 0.05, unit="\u00b0", decimals=2),
           S("Vertical", "ashift", "lensshift_v", -100, 100, factor=0.01),
           S("Horizontal", "ashift", "lensshift_h", -100, 100, factor=0.01)),
    )),
)

# fields the engine needs besides the sliders; they also mark a module as ours
# when reading history back (an auto-applied color calibration is not)
FIXED = {"channelmixerrgb": {"illuminant": "DT_ILLUMINANT_D"}}

# fields written with the sliders so a module does only what its sliders say, but not checked when reading history back
# (an older edit has the module's own value there). The vignette's own default also drains the color from the corners,
# and the tone equalizer's own width makes a band reach across the whole range, with the opposite sign beyond its
# neighbours: a narrower one keeps "Blacks" to the blacks.
EXTRA = {"vignette": {"saturation": 0.0}, "toneequal": {"smoothing": 0.6}}

# white balance presets: (name, color temperature of the light, tint); 0 is the picture as shot
WB_PRESETS = (("As shot", 0, 0), ("Daylight", 5500, 0), ("Cloudy", 6500, 0), ("Shade", 7500, 0),
              ("Tungsten", 2850, 0), ("Fluorescent", 3800, 20), ("Flash", 5500, 0))

# sliders only masks offer: blurring the whole photo is of no use
LOCAL_ONLY = (S("Blur", "blurs", "radius", 0, 100, factor=0.64, signed=False, minimum=4),)
ALL = tuple(s for sec in SECTIONS for s in sec.sliders) + LOCAL_ONLY

# Lightroom's Temperature is a white balance in absolute Kelvin, not a shift from the picture as shot like the Temp
# slider: an import carries it under this key (no slider has it) and `stack_for` sets the daylight temperature as given
ABS_TEMPERATURE = "channelmixerrgb.temperature"
_OPS = tuple(dict.fromkeys(s.op for sec in SECTIONS for s in sec.sliders))      # what the whole photo can be given


# the masking panel has one row for saturation and vibrance: moving saturation carries vibrance along by this share of
# the movement, and putting it back to the middle puts vibrance back too. vibrance's value is its own, so an edit or an
# import that sets the two differently keeps both until the slider is moved
LOCAL_COMBINED = {"colorbalancergb.saturation_global": ("colorbalancergb.vibrance", 0.5)}


def follow(key, old, new, values, table=LOCAL_COMBINED):
    """(partner key, its new value) when the slider `key` goes from `old` to `new`, or None when it has no partner."""
    if key not in table:
        return None
    partner, share = table[key]
    mine = next(s for s in ALL if s.key == key)
    other = next(s for s in ALL if s.key == partner)
    if mine.is_neutral(new):
        return partner, other.neutral
    return partner, min(max(values.get(partner, other.neutral) + (new - old) * share, other.lo), other.hi)


def neutral_values():
    return {s.key: s.neutral for s in ALL}


def values_from_history(history):
    """Slider values from the engine's get_history output.

    The last entry of a module wins; a module that is absent, disabled or not
    ours reads as neutral.
    """
    values = neutral_values()
    state = {}
    for item in history:
        if item.get("multi_priority", 0) == 0:
            state[item["operation"]] = item
    for s in ALL:
        item = state.get(s.op)
        if not item or not item.get("enabled"):
            continue
        fields = item.get("fields", {})
        if any(fields.get(k) != v for k, v in FIXED.get(s.op, {}).items()):
            continue
        v = fields.get(s.field)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            values[s.key] = (float(v) - s.offset) / s.factor
    return values


def stack_for(values, active_ops=()):
    """The stack that makes the image match `values`.

    A module with every slider at neutral is left out, or switched off if it was
    on before (`active_ops`), so putting a slider back really removes its effect.
    """
    stack = []
    for op in _OPS:
        mine = [s for s in ALL if s.op == op]
        if any(not s.is_neutral(values.get(s.key, s.neutral)) for s in mine):
            params = dict(FIXED.get(op, {}), **EXTRA.get(op, {}))
            for s in mine:
                params[s.field] = s.engine(values.get(s.key, s.neutral))
            stack.append({"operation": op, "params": params})
        elif op in active_ops:
            stack.append({"operation": op, "enabled": False})
    t = values.get(ABS_TEMPERATURE)
    rel = values.get("channelmixerrgb.rel_temperature", 6500)
    if t is not None and rel == 6500:
        stack = [e for e in stack if e["operation"] != "channelmixerrgb"]
        params = dict(FIXED["channelmixerrgb"], temperature=float(t))
        if values.get("channelmixerrgb.rel_tint"):
            params["rel_tint"] = values["channelmixerrgb.rel_tint"]
        stack.append({"operation": "channelmixerrgb", "params": params})
    return stack


def is_edited(section, values):
    """Whether a slider reads other than its neutral: a raw file starts with a hair of black offset of its own."""
    return any(abs(values.get(s.key, s.neutral) - s.neutral) >= 0.5 * 10 ** -s.decimals for s in section.sliders)


def ops_in_stack(stack):
    return {e["operation"] for e in stack if e.get("enabled", True)}


# what a slider does, in a sentence: the tool-tip. The same words as the macOS table
HINTS = {
    "sharpen.threshold": "Keeps sharpening off flat areas: higher values sharpen only the stronger edges",
    "nlmeans.radius": "The size of the detail noise reduction compares: larger smooths coarser noise",
    "cacorrectrgb.strength": "Removes the colored fringes a lens leaves along high-contrast edges",
    "cacorrectrgb.radius": "How wide a fringe to look for",
    "primaries.red_hue": "Turns what the camera records as red towards its neighbors, throughout the picture",
    "primaries.red_purity": "How strong the camera's red primary is: changes every color that contains red",
    "primaries.green_hue": "Turns what the camera records as green towards its neighbors, throughout the picture",
    "primaries.green_purity": "How strong the camera's green primary is: changes every color that contains green",
    "primaries.blue_hue": "Turns what the camera records as blue towards its neighbors, throughout the picture",
    "primaries.blue_purity": "How strong the camera's blue primary is: changes every color that contains blue",
    "channelmixerrgb.rel_temperature": "Warms or cools the whole picture: lower is cooler (bluer), higher is warmer (more orange). 6500 K is the picture as it was shot",
    "channelmixerrgb.rel_tint": "Takes out a green or magenta cast: positive turns the picture towards magenta, negative towards green",
    "exposure.exposure": "The overall brightness, in stops: +1 makes everything twice as bright",
    "colorbalancergb.contrast": "Pushes darks darker and lights lighter around middle gray; negative flattens the picture",
    "shadhi.highlights": "The bright parts: negative recovers detail, positive brightens",
    "shadhi.shadows": "The dark parts: positive opens them up, negative deepens them",
    "toneequal.whites": "The very brightest tones: positive lifts them toward white, negative pulls them down",
    "exposure.black": "The darkest tones: positive lifts them and fades the black, negative deepens the black point",
    "blurs.radius": "Blurs the masked area like an out-of-focus lens: for a background behind a subject",
    "contrastntexture.gain_fine": "Fine detail and surface texture: positive sharpens it, negative smooths it",
    "contrastntexture.gain_coarse": "Mid-size local contrast, the punch of an edge or a cloud: negative softens it",
    "hazeremoval.strength": "Positive cuts through haze and fog, negative adds a soft haze",
    "colorbalancergb.vibrance": "Saturation that favors dull colors and leaves strong ones alone, so skin stays natural",
    "colorbalancergb.saturation_global": "How colorful everything is: -100 is black and white, +100 is double",
}


def hint(s):
    about = HINTS.get(s.key) or s.label
    return "%s. Double-click the name to reset it to %s." % (about, s.show(s.neutral))


# The colors along the track of a slider that is about color, left to right. The hues were read off the engine: a gray
# picture, and a patch of each mixer color, rendered with the slider at that place.
_GRADING_HUES = ("#e9004e", "#d24800", "#b76800", "#8c8300", "#049a00", "#00a968", "#00abac", "#00a9d3", "#009fe7", "#5877f5",
                 "#d200d6", "#e8009b", "#e9004e")
_WHEEL = ("#d85a5a", "#d8d85a", "#5ad85a", "#5ad8d8", "#5a5ad8", "#d85ad8", "#d85a5a")
_MIXER = {          # the color itself, between what its Hue slider turns it into at either end
    "red": ("#be31a8", "#cc3333", "#936a00"), "orange": ("#d8737e", "#cc7f33", "#ad8f00"),
    "yellow": ("#ffb548", "#cccc33", "#6edd92"), "green": ("#bcba00", "#33cc33", "#00d6af"),
    "cyan": ("#7bc891", "#33cccc", "#75c1f2"), "blue": ("#006bc2", "#3359cc", "#7a43c0"),
    "lavender": ("#006eaf", "#7f33cc", "#c5008b"), "magenta": ("#7c67d1", "#cc33a5", "#ce4608")}
TRACKS = {
    "channelmixerrgb.rel_temperature": ("#3f85cd", "#a0a0a0", "#dc9a30"),
    "channelmixerrgb.rel_tint": ("#4f9a4f", "#a0a0a0", "#b05ac0"),
    "local.hue": _WHEEL,          # which colors a mask is for
    "splittoning.shadow_hue": _WHEEL, "splittoning.highlight_hue": _WHEEL,
}
TRACKS.update(("colorbalancergb.%s_H" % part, _GRADING_HUES) for part in ("global", "shadows", "midtones", "highlights"))
for _name, _hues in _MIXER.items():
    TRACKS["colorequal.hue_" + _name] = _hues
    TRACKS["colorequal.sat_" + _name] = ("#808080", _hues[1])
    TRACKS["colorequal.bright_" + _name] = ("#202020", _hues[1], "#f0f0f0")


def track_class(key):
    """The style class of a slider with colors on its track."""
    return "track-" + key.replace(".", "-") if key in TRACKS else None
