#!/usr/bin/env python3
"""Tests for the Lightroom settings converter (no display or engine needed)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.develop import ALL  # noqa: E402
from lighthouse_gtk.lr_import import smart_members  # noqa: E402
from lighthouse_gtk.lightroom import parse_curve, parse_lua, parse_xmp, to_curves, to_values  # noqa: E402

TABLE = {s.key: s for s in ALL}

XMP = '''<x:xmpmeta><rdf:Description crs:Version="15.0" crs:ProcessVersion="11.0"
   crs:Exposure2012="+0.50" crs:Contrast2012="+20" crs:Highlights2012="-35"
   crs:Shadows2012="+15" crs:Whites2012="0" crs:Vibrance="+25" crs:Saturation="-10"
   crs:Sharpness="40" crs:Temperature="5200" crs:Tint="+4" crs:Clarity2012="+12"
   crs:HueAdjustmentRed="+10" crs:GrainAmount="20" crs:GrainSize="50"
   crs:ToneCurvePV2012Red="x"/></x:xmpmeta>'''

LUA = '''s = {
  AutoLateralCA = 0,
  Exposure2012 = -1.25,
  Contrast2012 = 10,
  ProcessVersion = "11.0",
  ToneCurvePV2012 = { 0, 0, 128, 140, 255, 255, },
  Shadows2012 = 40,
  GradientBasedCorrections = { { CorrectionAmount = 1, LocalExposure2012 = 0.3, }, },
  Dehaze = 12,
}'''


def main():
    x = parse_xmp(XMP)
    assert x["Exposure2012"] == "+0.50" and x["Temperature"] == "5200"
    v, un = to_values(x, TABLE)
    assert v["exposure.exposure"] == 0.5 and v["shadhi.highlights"] == -35
    assert v["colorbalancergb.vibrance"] == 25 and v["sharpen.amount"] == 40
    assert v["channelmixerrgb.temperature"] == 5200
    assert abs(v["grain.scale"] - 15) < 1e-9, "Lightroom's 0-100 size is scaled to 1-30"
    assert "toneequal.whites" not in v, "a neutral setting is no edit"
    assert "Tint" in un and "ToneCurvePV2012Red" in un
    assert "Version" not in un and "ProcessVersion" not in un

    l = parse_lua(LUA)
    assert l["Exposure2012"] == "-1.25" and l["Shadows2012"] == "40" and l["Dehaze"] == "12"
    assert l["ProcessVersion"] == "11.0" and l["ToneCurvePV2012"] == "0,0;128,140;255,255"
    assert l["GradientBasedCorrections"] == "{}" and "CorrectionAmount" not in l
    v, un = to_values(l, TABLE)
    assert v["exposure.exposure"] == -1.25 and v["hazeremoval.strength"] == 12
    assert "ToneCurvePV2012" not in un and "GradientBasedCorrections" in un, "the curve is carried over, masks are not"
    real = parse_lua("s = { AILook = {  },\nColorGradeBlending = 50,\nDefringeGreenHueHi = 60,\nEnableDistractionRemoval = true,\nHDRMaxValue = 2.3,\nFilterList = {  },\nSharpenRadius = 1,\nGrainSize = 25,\nMaskGroupBasedCorrections = { { x = 1 } },\nSharpenRadius2 = 3 }")
    _v, un = to_values(real, TABLE)
    assert un == ["MaskGroupBasedCorrections", "SharpenRadius2"], "settings nobody touched are not reported: %s" % un
    cs = to_curves(l)
    assert list(cs) == ["rgb"] and abs(cs["rgb"][1][1] - 140 / 255) < 1e-9, cs

    v, _ = to_values({"Exposure2012": "99", "Temperature": "0"}, TABLE)
    assert v["exposure.exposure"] == 5, "clamped to the slider's range"
    assert "channelmixerrgb.temperature" not in v
    v, un = to_values({"HasCrop": "True", "CropLeft": "0.1", "CropTop": "0", "CropRight": "0.9",
                       "CropBottom": "1", "CropAngle": "2.5"}, TABLE)
    assert abs(v["crop.cx"] - 10) < 1e-9 and abs(v["crop.cw"] - 90) < 1e-9, v
    assert "crop.cy" not in v and "crop.ch" not in v and un == ["CropAngle"], (v, un)
    v, _ = to_values({"HasCrop": "False", "CropLeft": "0.1"}, TABLE)
    assert "crop.cx" not in v
    seq = ('<crs:ToneCurvePV2012Blue><rdf:Seq><rdf:li>0, 0</rdf:li><rdf:li>100, 80</rdf:li>'
           '<rdf:li>255, 255</rdf:li></rdf:Seq></crs:ToneCurvePV2012Blue>'
           '<crs:ToneCurvePV2012><rdf:Seq><rdf:li>0, 0</rdf:li><rdf:li>255, 255</rdf:li></rdf:Seq></crs:ToneCurvePV2012>')
    x = parse_xmp(seq)
    assert x["ToneCurvePV2012Blue"] == "0,0;100,80;255,255"
    cs = to_curves(x)
    assert list(cs) == ["blue"], "a flat curve is no edit"
    assert parse_curve("0,0;0,255") is None and parse_curve("junk") is None
    cg = {"SplitToningShadowHue": "210", "SplitToningShadowSaturation": "30", "ColorGradeMidtoneHue": "40", "ColorGradeMidtoneSat": "10",
          "SplitToningHighlightHue": "50", "SplitToningHighlightSaturation": "20", "ColorGradeGlobalHue": "0", "ColorGradeGlobalSat": "0"}
    TABLE.update({k: type("S", (), {"lo": lo, "hi": hi, "neutral": 0.0})() for k, lo, hi in [
    ("colorbalancergb.shadows_H", 0, 360), ("colorbalancergb.shadows_C", 0, 100), ("colorbalancergb.midtones_H", 0, 360),
    ("colorbalancergb.midtones_C", 0, 100), ("colorbalancergb.highlights_H", 0, 360), ("colorbalancergb.highlights_C", 0, 100),
    ("colorbalancergb.global_H", 0, 360), ("colorbalancergb.global_C", 0, 100), ("colorbalancergb.shadows_Y", -100, 100)]})
    v, un = to_values(cg, TABLE)
    assert v["colorbalancergb.shadows_H"] == 210 and v["colorbalancergb.highlights_C"] == 20 and v["colorbalancergb.midtones_H"] == 40, v
    assert "colorbalancergb.global_H" not in v and not un, "neutral color grading is no edit"
    now = 1_800_000_000.0
    imgs = [{"id": 1, "rating": 5, "label": "Red", "pick": 1, "capture": now - 86400 * 3, "touch": now - 3600, "format": "DNG", "keywords": 0},
            {"id": 2, "rating": None, "label": "", "pick": 0, "capture": now - 86400 * 90, "touch": now - 86400 * 10, "format": "JPG", "keywords": 2},
            {"id": 3, "rating": 3, "label": "Blue", "pick": -1, "capture": None, "touch": None, "format": "MOV", "keywords": 1}]

    def rule(*lines):
        return "s = {\n" + "".join("\t{\n%s\t},\n" % "".join("\t\t%s,\n" % x for x in ln) for ln in lines) + '\tcombine = "intersect",\n}'
    assert smart_members(rule(('criteria = "rating"', 'operation = ">="', "value = 4")), imgs, now) == [1]
    assert smart_members(rule(('criteria = "labelColor"', 'operation = "=="', "value = 1")), imgs, now) == [1]
    assert smart_members(rule(('criteria = "keywords"', 'operation = "empty"')), imgs, now) == [1]
    assert smart_members(rule(('criteria = "captureTime"', 'operation = "inLast"', "value = 1", 'value_units = "months"')), imgs, now) == [1]
    assert smart_members(rule(('criteria = "fileFormat"', 'operation = "=="', 'value = "VIDEO"')), imgs, now) == [3]
    assert smart_members(rule(('criteria = "rating"', 'operation = ">="', "value = 3"),
                              ('criteria = "pick"', 'operation = "=="', "value = 1")), imgs, now) == [1], "rules combine with and"
    assert smart_members(rule(('criteria = "rating"', 'operation = ">="', "value = 3"),
                              ('criteria = "pick"', 'operation = "=="', "value = 1")).replace("intersect", "union"), imgs, now) == [1, 3]
    assert smart_members(rule(('criteria = "colorProfile"', 'operation = "=="', 'value = "sRGB"')), imgs, now) is None, "unknown rule"
    assert smart_members("s = {}", imgs, now) is None
    v, un = to_values({"ConvertToGrayscale": "True", "GrayMixerRed": "-20"}, TABLE)
    assert v["colorbalancergb.saturation_global"] == -100 and v["colorbalancergb.chroma_global"] == -100, v
    assert un == ["GrayMixer"], un
    v, un = to_values({"ConvertToGrayscale": "False"}, TABLE)
    assert not v and not un
    print("lightroom test ok")


if __name__ == "__main__":
    main()
