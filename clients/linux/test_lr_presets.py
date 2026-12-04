import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.develop import ALL
from lighthouse_gtk.lightroom import parse_preset, to_values

TABLE = {s.key: s for s in ALL}
LRT = '''s = {
	id = "ABC",
	internalName = "Warm Pop",
	title = "Warm Pop",
	type = "Develop",
	value = {
		settings = {
			Exposure2012 = 0.5,
			Contrast2012 = 20,
			ToneCurvePV2012 = {
				{ 0, 0 }, { 255, 255 },
			},
			Vibrance = 15,
			ProcessVersion = "11.0",
		},
		uuid = "X",
	},
	version = 0,
}
'''
name, crs = parse_preset(LRT, "x.lrtemplate")
assert name == "Warm Pop", name
assert crs["Exposure2012"] == "0.5" and crs["Vibrance"] == "15", crs
values, _unmapped = to_values(crs, TABLE)
assert abs(values["exposure.exposure"] - 0.5) < 1e-6, values

XMP = '''<x:xmpmeta><rdf:RDF><rdf:Description crs:PresetType="Normal" crs:Exposure2012="+0.50" crs:Saturation="-10"
 crs:Name="Cool Fade">
<crs:Name><rdf:Alt><rdf:li xml:lang="x-default">Cool Fade</rdf:li></rdf:Alt></crs:Name></rdf:Description></rdf:RDF></x:xmpmeta>'''
name, crs = parse_preset(XMP, "p.xmp")
assert name == "Cool Fade", name
assert crs["Exposure2012"] == "+0.50" and crs["Saturation"] == "-10"
assert abs(to_values(crs, TABLE)[0]["exposure.exposure"] - 0.5) < 1e-6
print("lightroom presets test ok")
