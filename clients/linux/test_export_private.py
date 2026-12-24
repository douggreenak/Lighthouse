#!/usr/bin/env python3
"""Export with the information removed: the written file carries no camera, place or date (engine only).

usage: test_export_private.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402
from lighthouse_gtk.export import export_arguments  # noqa: E402

tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.makedirs(tmp + "/photos")
shutil.copy(sys.argv[2], tmp + "/photos/a.jpg")
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)
imgid = eng.call("list_images").result(30).json[0]["imgid"]
eng.call("set_location", imgids=[imgid], latitude=61.2181, longitude=-149.9003).result(30)


def gps_in_exif(jpeg):
    """Whether the EXIF block's first directory points at a GPS directory (tag 0x8825)."""
    tiff = jpeg[jpeg.index(b"Exif\x00\x00") + 6:]
    order = "little" if tiff[:2] == b"II" else "big"
    at = int.from_bytes(tiff[4:8], order)
    entries = int.from_bytes(tiff[at:at + 2], order)
    return any(int.from_bytes(tiff[at + 2 + 12 * i:at + 4 + 12 * i], order) == 0x8825 for i in range(entries))


def export(name, private, no_location=False):
    args = export_arguments([imgid], tmp + "/" + name, "jpeg", 80, 800, private, None, no_location)
    res = eng.call("export_images", **args).result(120)
    assert not res.is_error, res
    return open(tmp + "/%s/%s" % (name, os.listdir(tmp + "/" + name)[0]), "rb").read()


full, private = export("full", False), export("private", True)
assert b"Exif\x00\x00" in full, "an ordinary export carries its information"
assert b"Exif\x00\x00" not in private and b"ns.adobe.com/xap" not in private, "nothing is left in a private one"
assert private[:2] == b"\xff\xd8"
# removing only the location keeps the rest
placeless = export("placeless", False, True)
assert b"Exif\x00\x00" in placeless and b"GPSLatitude" in full and b"GPSLatitude" not in placeless
assert gps_in_exif(full), "the full one says where"
assert not gps_in_exif(placeless), "no place left in the EXIF"
# and the next ordinary export is whole again
assert b"Exif\x00\x00" in export("again", False)
eng.close()
shutil.rmtree(tmp, ignore_errors=True)
print("private export ok")
