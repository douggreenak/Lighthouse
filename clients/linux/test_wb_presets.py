#!/usr/bin/env python3
"""White balance presets: warmer lights need less warming, and as shot is neutral (engine only).

usage: test_wb_presets.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.develop import WB_PRESETS  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.makedirs(tmp + "/photos")
shutil.copy(sys.argv[2], tmp + "/photos/a.jpg")
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)
imgid = eng.call("list_images").result(30).json[0]["imgid"]
got = {}
for name, kelvin, tint in WB_PRESETS:
    res = eng.call("pick_white_balance", imgid=imgid, kelvin=kelvin, tint=tint).result(30)
    assert not res.is_error, res.text
    got[name] = (res.json["rel_temperature"], res.json["rel_tint"])
print(got)
assert got["As shot"] == (6500, 0), got
assert got["Tungsten"][0] < got["Fluorescent"][0] < got["Daylight"][0] <= got["Cloudy"][0] <= got["Shade"][0], got
assert got["Fluorescent"][1] == 20
eng.close()
shutil.rmtree(tmp, ignore_errors=True)
print("white balance presets ok")
