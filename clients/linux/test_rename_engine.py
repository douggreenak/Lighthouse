#!/usr/bin/env python3
"""Renaming files after import, and correcting capture times.

usage: test_rename_engine.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402

tmp = tempfile.mkdtemp()
os.mkdir(tmp + "/p")
for n in "abc":
    shutil.copy(sys.argv[2], tmp + "/p/%s.jpg" % n)
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp + "/p").result(120)


order = {}      # imgid -> place, fixed by the first names


def listing():
    return sorted(eng.call("list_images").result(30).json, key=lambda i: order.get(i["imgid"], i["path"]))


def call(tool, **args):
    return eng.call(tool, **args).result(60)


ids = [i["imgid"] for i in listing()]
order.update({imgid: str(n) for n, imgid in enumerate(ids)})
call_first = eng.call("write_sidecars", imgids=ids).result(60)
assert not call_first.is_error, call_first.text
before = [n for n in os.listdir(tmp + "/p") if n.endswith(".xmp")]
eng.call("commit_edit", imgid=ids[0], stack=[{"operation": "exposure", "params": {"exposure": 1.0}}]).result(60)
open(tmp + "/p/trip_0002.jpg", "w").write("in the way")
r = call("rename_images", imgids=ids, pattern="trip_{seq}")
assert r.is_error and "already exists" in r.text, r.text
assert [os.path.basename(i["path"]) for i in listing()] == ["a.jpg", "b.jpg", "c.jpg"], "a refused rename changed something"
os.remove(tmp + "/p/trip_0002.jpg")
assert call("rename_images", imgids=ids, pattern="same").is_error
assert call("rename_images", imgids=ids, pattern="../x_{seq}").is_error
r = call("rename_images", imgids=ids, pattern="trip_{seq}")
assert not r.is_error and r.json["renamed"] == ids, r.text
assert [os.path.basename(i["path"]) for i in listing()] == ["trip_0001.jpg", "trip_0002.jpg", "trip_0003.jpg"]
names = sorted(os.listdir(tmp + "/p"))
assert not before or "trip_0001.jpg.xmp" in names, (before, names)
# a sidecar that existed has followed its file
assert "trip_0001.jpg" in names and not [n for n in names if n.startswith(("a.", "b.", "c."))], names
hist = call("get_history", imgid=ids[0]).json
assert any(h["operation"] == "exposure" for h in hist), "the edit did not follow the file"
assert not call("preview", imgid=ids[0], size=64, format="png").is_error
# renaming to what it is already called changes nothing
assert call("rename_images", imgids=ids, pattern="trip_{seq}").json["renamed"] == []


def taken():
    return [call("get_metadata", imgid=i).json["exif"]["datetime_taken"][:19] for i in ids]


r = call("set_capture_time", imgids=ids, to="2024-05-31 14:05:00")
assert not r.is_error and r.json["changed"] == ids, r.text
assert taken()[0] == "2024:05:31 14:05:00", taken()
second = taken()
r = call("set_capture_time", imgids=ids, to="2024-06-01 14:05:00")
assert taken() == [t.replace("2024:05:31", "2024:06:01") for t in second], (second, taken())
assert call("set_capture_time", imgids=ids, to="yesterday").is_error
r = call("rename_images", imgids=ids, pattern="{date}_{name}")
assert os.path.basename(listing()[0]["path"]) == "2024-06-01_trip_0001.jpg", os.path.basename(listing()[0]["path"])
eng.close()
print("rename and capture time ok")
