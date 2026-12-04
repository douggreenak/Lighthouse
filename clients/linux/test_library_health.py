#!/usr/bin/env python3
"""check_library and relink_film_roll through a real engine.

usage: test_library_health.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sqlite3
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

            # backups: a consistent copy, skipped when recent, pruned to `keep`
            first = eng.call("backup_library").result(60).json
            assert first["made"] and os.path.getsize(first["path"]) > 0, first
            again = eng.call("backup_library", if_older_than_hours=24).result(60).json
            assert not again["made"] and again["path"] == first["path"], again
            import time
            for _ in range(3):
                time.sleep(1.1)
                eng.call("backup_library", keep=2).result(60)
            last = eng.call("backup_library", keep=2, if_older_than_hours=24).result(60).json
            assert last["kept"] == 2, last
            listed = eng.call("list_library_backups").result(30).json
            assert [b["path"] for b in listed["backups"]][0] == last["path"] and len(listed["backups"]) == 2, listed
            assert listed["library"].endswith("library.db"), listed
            assert eng.call("check_library", deep=True).result(60).json["database"] == "ok"
            db = sqlite3.connect(last["path"])
            assert db.execute("SELECT COUNT(*) FROM images").fetchone()[0] == 2
            db.close()
        finally:
            eng.close()
    print("library health test ok")


if __name__ == "__main__":
    main(*sys.argv[1:3])
