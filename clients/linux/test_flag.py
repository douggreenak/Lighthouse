#!/usr/bin/env python3
"""The pick flag (the tag Lighthouse|Flagged) through the real engine.

usage: test_flag.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402
from lighthouse_gtk.culling import FLAG_TAG  # noqa: E402


def main(binary, image):
    with tempfile.TemporaryDirectory() as tmp:
        for n in "ab":
            shutil.copy(image, os.path.join(tmp, n + ".jpg"))
        eng = Engine(os.path.join(tmp, "cfg"), binary)
        try:
            eng.call("import_images", folder=tmp).result(120)
            ids = [r["imgid"] for r in eng.call("list_images").result(30).json]
            assert not any(r.get("flagged") for r in eng.call("list_images").result(30).json)
            assert not eng.call("tag_images", imgids=[ids[0]], tags=[FLAG_TAG]).result(30).is_error
            rows = {r["imgid"]: r for r in eng.call("list_images").result(30).json}
            assert rows[ids[0]].get("flagged") is True and not rows[ids[1]].get("flagged"), rows
            only = eng.call("list_images", tag=FLAG_TAG).result(30).json
            assert [r["imgid"] for r in only] == [ids[0]], only
            assert not eng.call("tag_images", imgids=[ids[0]], tags=[FLAG_TAG], remove=True).result(30).is_error
            assert not any(r.get("flagged") for r in eng.call("list_images").result(30).json), "unflagged"
        finally:
            eng.close()
    print("flag ok")


if __name__ == "__main__":
    main(*sys.argv[1:3])
