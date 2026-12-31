"""Lightroom develop settings, as slider values.

Lightroom stores a photo's edits as "crs" settings: attributes in an XMP
sidecar (crs:Exposure2012="+0.50") or a Lua-style table in the catalog. The
Basic, Detail and Effects sliders here use Lightroom's own ranges, so most of
them carry over one to one. What has no counterpart (tone curves, HSL,
masks, calibration) is returned by name instead of being dropped silently.
"""
import re

from .develop import ABS_TEMPERATURE, stack_for, values_from_history

# Lightroom setting -> (slider key, scale). Same units on both sides unless scaled.
MAP = {
    "Exposure2012": ("exposure.exposure", 1),
    "Contrast2012": ("colorbalancergb.contrast", 1),
    "Highlights2012": ("shadhi.highlights", 1),
    "Shadows2012": ("shadhi.shadows", 1),
    "Whites2012": ("toneequal.whites", 1),
    "Blacks2012": ("exposure.black", 1),
    "Texture": ("contrastntexture.gain_fine", 1),
    "Clarity2012": ("contrastntexture.gain_coarse", 1),
    "Dehaze": ("hazeremoval.strength", 1),
    "Vibrance": ("colorbalancergb.vibrance", 1),
    "ColorGradeGlobalHue": ("colorbalancergb.global_H", 1),
    "ColorGradeGlobalSat": ("colorbalancergb.global_C", 1),
    "SplitToningShadowHue": ("colorbalancergb.shadows_H", 1),
    "SplitToningShadowSaturation": ("colorbalancergb.shadows_C", 1),
    "ColorGradeShadowLum": ("colorbalancergb.shadows_Y", 1),
    "ColorGradeMidtoneHue": ("colorbalancergb.midtones_H", 1),
    "ColorGradeMidtoneSat": ("colorbalancergb.midtones_C", 1),
    "SplitToningHighlightHue": ("colorbalancergb.highlights_H", 1),
    "SplitToningHighlightSaturation": ("colorbalancergb.highlights_C", 1),
    "Saturation": ("colorbalancergb.saturation_global", 1),
    "Sharpness": ("sharpen.amount", 1),
    "SharpenRadius": ("sharpen.radius", 1),
    "LuminanceSmoothing": ("nlmeans.luma", 1),
    "ColorNoiseReduction": ("nlmeans.chroma", 1),
    "PostCropVignetteAmount": ("vignette.brightness", 1),
    "PostCropVignetteMidpoint": ("vignette.scale", 1),
    "PostCropVignetteFeather": ("vignette.falloff_scale", 1),
    "GrainAmount": ("grain.strength", 1),
    "GrainSize": ("grain.scale", 0.3),          # Lightroom 0-100, here 1-30
    "HueAdjustmentRed": ("colorequal.hue_red", 1),
    "HueAdjustmentOrange": ("colorequal.hue_orange", 1),
    "HueAdjustmentYellow": ("colorequal.hue_yellow", 1),
    "HueAdjustmentGreen": ("colorequal.hue_green", 1),
    "HueAdjustmentAqua": ("colorequal.hue_cyan", 1),
    "HueAdjustmentBlue": ("colorequal.hue_blue", 1),
    "HueAdjustmentPurple": ("colorequal.hue_lavender", 1),
    "HueAdjustmentMagenta": ("colorequal.hue_magenta", 1),
    "SaturationAdjustmentRed": ("colorequal.sat_red", 1),
    "SaturationAdjustmentOrange": ("colorequal.sat_orange", 1),
    "SaturationAdjustmentYellow": ("colorequal.sat_yellow", 1),
    "SaturationAdjustmentGreen": ("colorequal.sat_green", 1),
    "SaturationAdjustmentAqua": ("colorequal.sat_cyan", 1),
    "SaturationAdjustmentBlue": ("colorequal.sat_blue", 1),
    "SaturationAdjustmentPurple": ("colorequal.sat_lavender", 1),
    "SaturationAdjustmentMagenta": ("colorequal.sat_magenta", 1),
    "LuminanceAdjustmentRed": ("colorequal.bright_red", 1),
    "LuminanceAdjustmentOrange": ("colorequal.bright_orange", 1),
    "LuminanceAdjustmentYellow": ("colorequal.bright_yellow", 1),
    "LuminanceAdjustmentGreen": ("colorequal.bright_green", 1),
    "LuminanceAdjustmentAqua": ("colorequal.bright_cyan", 1),
    "LuminanceAdjustmentBlue": ("colorequal.bright_blue", 1),
    "LuminanceAdjustmentPurple": ("colorequal.bright_lavender", 1),
    "LuminanceAdjustmentMagenta": ("colorequal.bright_magenta", 1),
}
# Settings that are present in every Lightroom edit and say nothing about it.
BOOKKEEPING = {
    "ProcessVersion", "Version", "CameraProfile", "CameraProfileDigest", "HasSettings",
    "AlreadyApplied", "HasCrop", "CropConstrainToWarp", "WhiteBalance", "ToneCurveName2012",
    "LensProfileEnable", "LensManualDistortionAmount", "PerspectiveUpright",
    "UprightVersion", "UprightCenterMode", "AutoLateralCA", "OverrideLookVignette",
    "ConvertToGrayscale", "GrayMixerRed", "GrayMixerOrange", "GrayMixerYellow", "GrayMixerGreen", "GrayMixerAqua", "GrayMixerBlue", "GrayMixerPurple", "GrayMixerMagenta", "Look", "RawFileName", "SidecarForExtension",
    "HDRMaxValue", "HDREditMode", "UprightTransformCount", "EnableDistractionRemoval", "EnhanceDetailsVersion",
}

# what a setting is when nobody touched it, where that is not zero: not worth reporting as lost
DEFAULTS = {
    "ColorGradeBlending": 50,
    "CurveRefineSaturation": 100,
    "DefringeGreenHueHi": 60,
    "DefringeGreenHueLo": 40,
    "DefringePurpleHueHi": 70,
    "DefringePurpleHueLo": 30,
    "GrainSize": 25,
    "GrainFrequency": 50,
    "PerspectiveScale": 100,
    "SharpenDetail": 25,
    "SharpenRadius": 1,
    "Sharpness": 40,
    "UprightCenterNormX": 0.5,
    "UprightCenterNormY": 0.5,
    "UprightFocalLength35mm": 35,
    "ColorNoiseReduction": 25,
    "ColorNoiseReductionDetail": 50,
    "ColorNoiseReductionSmoothness": 50,
    "PostCropVignetteMidpoint": 50,
    "PostCropVignetteFeather": 50,
    "PostCropVignetteStyle": 1,
    "SharpenEdgeMasking": 0,
}


CURVE_NAMES = ("ToneCurvePV2012", "ToneCurvePV2012Red", "ToneCurvePV2012Green", "ToneCurvePV2012Blue")


def parse_xmp(text):
    """crs settings from an XMP sidecar: {name: string}. A tone curve is a list of points in an rdf:Seq
    element; it comes back as "x,y;x,y" with Lightroom's 0-255 values."""
    # attributes in either kind of quote (single quotes are valid XML), and plain elements, which some tools write
    out = {m.group(1): m.group(2) if m.group(2) is not None else m.group(3)
           for m in re.finditer(r'\bcrs:([A-Za-z0-9]+)\s*=\s*(?:"([^"]*)"|\'([^\']*)\')', text)}
    for m in re.finditer(r"<crs:([A-Za-z0-9]+)>\s*([^<>\s][^<>]*?)\s*</crs:\1>", text):
        out.setdefault(m.group(1), m.group(2))
    for m in re.finditer(r"<crs:(ToneCurvePV2012(?:Red|Green|Blue)?)>\s*<rdf:Seq>(.*?)</rdf:Seq>", text, re.S):
        pts = re.findall(r"<rdf:li>\s*([-\d.]+)\s*,\s*([-\d.]+)\s*</rdf:li>", m.group(2))
        if pts:
            out[m.group(1)] = ";".join("%s,%s" % p for p in pts)
    return out


def parse_lua(text):
    """Top-level settings from the catalog's Lua-style table: {name: string}.

    Nested tables (curves, masks) are skipped but reported as present.
    """
    out, depth, i = {}, 0, text.find("{")
    if i < 0:
        return out
    pos = i + 1
    token = re.compile(r'[\s,]*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*|[\s,]*([{}])|[\s,]*"((?:[^"\\]|\\.)*)"|[\s,]*([^,{}\s]+)')
    name = None
    while pos < len(text):
        m = token.match(text, pos)
        if not m:
            break
        pos = m.end()
        key, brace, string, atom = m.groups()
        if key and depth == 0:
            name = key
        elif brace == "{":
            if depth == 0 and name:
                out[name] = "" if re.match(r"\s*}", text[pos:]) else "{}"      # an empty table says nothing
                name = None
            depth += 1
        elif brace == "}":
            depth -= 1
            if depth < 0:
                break
        elif depth == 0 and name and (string is not None or atom is not None):
            out[name] = string if string is not None else atom
            name = None
    # a tone curve is a flat list of numbers: x, y, x, y, ...
    for m in re.finditer(r"\b(ToneCurvePV2012(?:Red|Green|Blue)?)\s*=\s*{([^{}]*)}", text):
        nums = re.findall(r"-?\d+(?:\.\d+)?", m.group(2))
        if len(nums) >= 4 and len(nums) % 2 == 0:
            out[m.group(1)] = ";".join("%s,%s" % (nums[i], nums[i + 1]) for i in range(0, len(nums), 2))
    return out


CROP = {"CropLeft": "crop.cx", "CropTop": "crop.cy", "CropRight": "crop.cw", "CropBottom": "crop.ch"}


def _number(s):
    try:
        return float(str(s).replace("+", ""))
    except ValueError:
        return None


def parse_curve(raw):
    """Nodes in 0..1 from a "x,y;x,y" string (Lightroom's 0-255), or None when it is not a usable curve."""
    try:
        pts = [tuple(float(v) / 255 for v in pair.split(",")) for pair in str(raw).split(";")]
    except ValueError:
        return None
    if not 2 <= len(pts) <= 20 or any(len(p) != 2 for p in pts):
        return None
    pts = [[min(max(x, 0.0), 1.0), min(max(y, 0.0), 1.0)] for x, y in pts]
    if any(b[0] <= a[0] for a, b in zip(pts, pts[1:])):
        return None
    return pts


def to_curves(crs):
    """{"rgb"|"red"|"green"|"blue": nodes} for each tone curve that does something."""
    out = {}
    for name, key in zip(CURVE_NAMES, ("rgb", "red", "green", "blue")):
        nodes = parse_curve(crs.get(name))
        if nodes and not (len(nodes) == 2 and all(abs(p[0] - p[1]) < 1e-6 for p in nodes)):
            out[key] = nodes
    return out


GRAY_MIXER = tuple("GrayMixer" + c for c in ("Red", "Orange", "Yellow", "Green", "Aqua", "Blue", "Purple", "Magenta"))


def to_values(crs, table, keep_neutral=False):
    """(values, unmapped) for a settings dict.

    `table` maps slider keys to objects with lo, hi and neutral (the develop
    table). Values are clamped to the slider's range; `unmapped` lists the
    settings that change the picture in Lightroom and have no slider here.
    A preset keeps a setting at its neutral (`keep_neutral`): there it says to put that slider back.
    """
    values, unmapped = {}, []
    if str(crs.get("HasCrop", "")).lower() == "true":
        # Lightroom's crop edges are fractions of the frame; the crop sliders are percentages
        for name, key in CROP.items():
            n, s = _number(crs.get(name)), table.get(key)
            if n is not None and s is not None:
                v = max(s.lo, min(s.hi, n * 100))
                if v != s.neutral:
                    values[key] = v
        if (_number(crs.get("CropAngle")) or 0) != 0:
            unmapped.append("CropAngle")
    for name, raw in crs.items():
        if name in CURVE_NAMES and parse_curve(raw):
            continue                      # carried over by to_curves
        if name in BOOKKEEPING or name.startswith(("Camera", "Lens", "Crop", "Orientation")):
            continue
        n = _number(raw)
        if name == "Temperature":
            if n is not None and n >= 2000:       # absolute Kelvin, on a raw photo
                values[ABS_TEMPERATURE] = max(2000.0, min(11000.0, n))
            elif n is not None:
                unmapped.append(name)            # a relative value on a non-raw photo
            continue
        if name == "Tint" and n is not None and (_number(crs.get("Temperature")) or 0) >= 2000:
            values["channelmixerrgb.rel_tint"] = max(-150.0, min(150.0, n))     # goes with the absolute Kelvin
            continue
        if name in MAP and n is not None:
            key, scale = MAP[name]
            s = table.get(key)
            if s is None:
                unmapped.append(name)
                continue
            v = max(s.lo, min(s.hi, n * scale))
            if v != s.neutral or keep_neutral:
                values[key] = v
        elif raw == "false" or (n is not None and n == _number(DEFAULTS.get(name, "0"))):
            continue                          # an off switch or an untouched setting
        elif raw not in ("0", "0.0", "+0", ""):
            unmapped.append(name)
    if str(crs.get("ConvertToGrayscale", "")).lower() == "true":
        # a black and white photo: no color left. The channel mixer behind Lightroom's B&W look has no counterpart
        for key in ("colorbalancergb.saturation_global", "colorbalancergb.chroma_global"):
            if key in table:
                values[key] = table[key].lo
        if any((_number(crs.get(n)) or 0) != 0 for n in GRAY_MIXER):
            unmapped.append("GrayMixer")
    return values, sorted(set(unmapped))


def preset_stack(history, values):
    """The stack that lays a preset's `values` over a photo with this `history`. Only the modules the preset sets
    are written, with their other sliders as they are; the rest of the edit is left alone."""
    now = values_from_history(history)
    now.update(values)
    ops = {key.split(".")[0] for key in values}
    on = {h["operation"] for h in history if h.get("enabled") and h.get("multi_priority", 0) == 0}
    return [e for e in stack_for(now, on) if e["operation"] in ops]


def parse_preset(text, filename=""):
    """(name, crs settings) from a Lightroom preset: an .xmp preset or a .lrtemplate.

    An .lrtemplate is a Lua table with the settings nested under value.settings; an .xmp preset
    carries them as crs: attributes like a sidecar does.
    """
    if filename.lower().endswith(".lrtemplate") or re.search(r"^\s*s\s*=\s*{", text):
        m = re.search(r'\btitle\s*=\s*"((?:[^"\\]|\\.)*)"', text)
        name = m.group(1) if m else ""
        i = text.find("settings")
        j = text.find("{", i) if i >= 0 else -1
        if j < 0:
            return name, {}
        depth, k = 0, j
        while k < len(text):
            if text[k] == "{":
                depth += 1
            elif text[k] == "}":
                depth -= 1
                if depth == 0:
                    break
            k += 1
        return name, parse_lua(text[j:k + 1])
    crs = parse_xmp(text)
    m = re.search(r'crs:Name="([^"]*)"', text) or re.search(
        r'<crs:Name>\s*<rdf:Alt>\s*<rdf:li[^>]*>([^<]*)</rdf:li>', text)
    return (m.group(1) if m else ""), crs
