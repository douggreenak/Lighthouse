#!/usr/bin/env python3
"""Locations from a GPS track: photos taken while it ran are placed, others are left alone (engine only).

usage: test_gpx.py ENGINE_BINARY IMAGE
"""
import datetime
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402

tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.makedirs(tmp + "/photos")
shutil.copy(sys.argv[2], tmp + "/photos/a.jpg")
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)
imgid = eng.call("list_images").result(30).json[0]["imgid"]
when = datetime.datetime(2026, 5, 4, 12, 0, 0)
res = eng.call("set_capture_time", imgids=[imgid], to="2026-05-04 12:00:00").result(30)
assert not res.is_error, res.text


def track(path, middle):
    points = "".join('<trkpt lat="%s" lon="%s"><time>%sZ</time></trkpt>'
                     % (lat, lon, (middle + datetime.timedelta(minutes=m)).strftime("%Y-%m-%dT%H:%M:%S"))
                     for m, lat, lon in ((-10, 61.0, -149.0), (10, 61.2, -149.4)))
    with open(path, "w") as f:
        f.write('<?xml version="1.0"?><gpx version="1.1"><trk><trkseg>%s</trkseg></trk></gpx>' % points)
    return path


res = eng.call("set_location", imgids=[imgid], gpx=track(tmp + "/far.gpx", when - datetime.timedelta(days=3)), utc_offset=0).result(30)
assert res.json == {"located": 0, "outside": 1}, res.text
res = eng.call("set_location", imgids=[imgid], gpx=track(tmp + "/near.gpx", when), utc_offset=0).result(30)
assert res.json == {"located": 1, "outside": 0}, res.text
(spot,) = eng.call("list_locations").result(30).json
assert abs(spot["latitude"] - 61.1) < 0.01 and abs(spot["longitude"] + 149.2) < 0.01, spot
assert eng.call("set_location", imgids=[imgid], gpx=tmp + "/photos/a.jpg").result(30).is_error
eng.close()
shutil.rmtree(tmp, ignore_errors=True)
print("gpx ok")
