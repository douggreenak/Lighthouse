#!/usr/bin/env python3
"""list_locations and set_location through the real engine.

usage: test_locations.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402


def main(binary, image):
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copy(image, os.path.join(tmp, "a.jpg"))
        eng = Engine(os.path.join(tmp, "cfg"), binary)
        try:
            eng.call("import_images", folder=tmp).result(120)
            imgid = eng.call("list_images").result(30).json[0]["imgid"]
            assert eng.call("list_locations").result(30).json == [], "no position yet"
            r = eng.call("set_location", imgids=[imgid], latitude=64.8378, longitude=-147.7164).result(30)
            assert not r.is_error, r.text
            locs = eng.call("list_locations").result(30).json
            assert len(locs) == 1 and locs[0]["imgid"] == imgid, locs
            assert abs(locs[0]["latitude"] - 64.8378) < 1e-6 and abs(locs[0]["longitude"] + 147.7164) < 1e-6, locs
            roll = eng.call("list_film_rolls").result(30).json[0]["film_roll"]
            assert len(eng.call("list_locations", film_roll=roll).result(30).json) == 1
            assert eng.call("list_locations", film_roll=roll + 99).result(30).json == []
            assert eng.call("set_location", imgids=[imgid], latitude=95, longitude=0).result(30).is_error
            assert eng.call("set_location", imgids=[imgid], latitude=1).result(30).is_error
            assert not eng.call("set_location", imgids=[imgid], clear=True).result(30).is_error
            assert eng.call("list_locations").result(30).json == [], "cleared"
        finally:
            eng.close()
    print("locations ok")


if __name__ == "__main__":
    main(*sys.argv[1:3])
