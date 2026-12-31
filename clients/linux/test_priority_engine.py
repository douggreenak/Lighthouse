#!/usr/bin/env python3
"""A request the user is waiting for is answered ahead of queued thumbnails and exports.

usage: test_priority_engine.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402


def main(binary, image):
    with tempfile.TemporaryDirectory() as tmp:
        photos = os.path.join(tmp, "p")
        os.makedirs(photos)
        for n in range(10):
            shutil.copy(image, os.path.join(photos, "p%d.jpg" % n))
        eng = Engine(os.path.join(tmp, "cfg"), binary)
        try:
            eng.call("import_images", folder=photos).result(120)
            ids = [i["imgid"] for i in eng.call("list_images").result(60).json]
            out = os.path.join(tmp, "out")
            bulk = [eng.call("thumbnail", imgid=i, size=256) for i in ids]
            bulk += [eng.call("export_images", imgids=[i], out_dir=out, format="jpeg") for i in ids]
            time.sleep(0.1)                        # the engine is busy with the first of them
            eng.call("list_images").result(60)
            unfinished = sum(not f.done() for f in bulk)
            assert unfinished >= 3, "list_images waited for the queued bulk work (%d left)" % unfinished
            for f in bulk:
                assert not f.result(300).is_error
            assert len(os.listdir(out)) == len(ids), os.listdir(out)
        finally:
            eng.close()
    print("priority engine test ok")


if __name__ == "__main__":
    main(*sys.argv[1:3])
