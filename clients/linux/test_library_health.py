#!/usr/bin/env python3
"""check_library and relink_film_roll through a real engine.

usage: test_library_health.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402


def main(binary, image):
    with tempfile.TemporaryDirectory() as tmp:
        photos = os.path.join(tmp, "shoot")
        os.makedirs(photos)
        for n in ("a.jpg", "b.jpg"):
            shutil.copy(image, os.path.join(photos, n))
        eng = Engine(os.path.join(tmp, "cfg"), binary)
        try:
            eng.call("import_images", folder=photos).result(120)
            ok = eng.call("check_library").result(30).json
            assert ok["missing"] == [] and ok["images"] == 2 and ok["database"] == "ok", ok

            moved = os.path.join(tmp, "moved")
            os.rename(photos, moved)
            bad = eng.call("check_library").result(30).json
            assert len(bad["missing"]) == 2, bad
            roll = bad["missing"][0]["film_roll"]

            wrong = os.path.join(tmp, "empty")
            os.makedirs(wrong)
            assert eng.call("relink_film_roll", film_roll=roll, folder=wrong).result(30).is_error
            res = eng.call("relink_film_roll", film_roll=roll, folder=moved + "/").result(30)
            assert not res.is_error, res.text
            assert res.json["found"] == 2, res.json
            healed = eng.call("check_library").result(30).json
            assert healed["missing"] == [], healed
            rolls = eng.call("list_film_rolls").result(30).json
            assert rolls[0]["folder"] == moved, rolls
        finally:
            eng.close()
    print("library health test ok")


if __name__ == "__main__":
    main(*sys.argv[1:3])
