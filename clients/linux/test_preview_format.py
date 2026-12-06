#!/usr/bin/env python3
"""preview can answer with a JPEG (fast to make) as well as the default PNG, and rejects other formats.

usage: test_preview_format.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402
from test_masks_engine import halves  # noqa: E402


def main(binary, image):
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copy(image, os.path.join(tmp, "a.jpg"))
        eng = Engine(os.path.join(tmp, "cfg"), binary)
        try:
            eng.call("import_images", folder=tmp).result(120)
            imgid = eng.call("list_images").result(30).json[0]["imgid"]
            png = eng.call("preview", imgid=imgid, size=300).result(120)
            jpg = eng.call("preview", imgid=imgid, size=300, format="jpeg").result(120)
            assert not png.is_error and not jpg.is_error, (png.text, jpg.text)
            assert png.image_bytes[:8] == b"\x89PNG\r\n\x1a\n", "png by default"
            assert jpg.image_bytes[:3] == b"\xff\xd8\xff", "jpeg when asked"
            assert len(jpg.image_bytes) < len(png.image_bytes), "and smaller"
            top, bottom = halves(png.image_bytes)
            print("png top %.0f bottom %.0f, %d bytes -> jpeg %d bytes" % (top, bottom, len(png.image_bytes), len(jpg.image_bytes)))
            bad = eng.call("preview", imgid=imgid, size=300, format="gif").result(60)
            assert bad.is_error, "an unknown format is refused"
        finally:
            eng.close()
    print("preview format ok")


if __name__ == "__main__":
    main(*sys.argv[1:3])
