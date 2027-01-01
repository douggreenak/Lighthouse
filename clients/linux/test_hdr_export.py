#!/usr/bin/env python3
"""HDR export: an AVIF file is tagged BT.2020 with the PQ curve, JPEG XL is written, and other formats are refused
(needs the engine).

usage: test_hdr_export.py ENGINE_BINARY some_image.jpg
"""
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
eng = Engine(tmp + "/project", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)
imgid = eng.call("list_images").result(60).json[0]["imgid"]


def export(name, **kw):
    res = eng.call("export_images", input={"imgid": imgid}, out_path="%s/%s" % (tmp, name), width=600, height=600,
                   **kw).result(600)
    return res


def nclx(name):
    """(primaries, transfer) from the file's `colr` box."""
    data = open("%s/%s" % (tmp, name), "rb").read()
    i = data.find(b"colrnclx")
    assert i >= 0, "no color box in " + name
    return tuple(int.from_bytes(data[i + k:i + k + 2], "big") for k in (8, 10))


formats = 0
for name in ("hdr.avif", "hdr.jxl"):
    res = export(name, hdr=True)
    if res.is_error and "unknown format" in res.text.lower():
        continue                          # a build without that library
    assert not res.is_error, res.text
    assert os.path.getsize("%s/%s" % (tmp, name)) > 100
    formats += 1
    if name.endswith(".avif"):
        assert nclx(name) == (9, 16), nclx(name)          # BT.2020, PQ
refused = export("hdr.jpg", hdr=True)
assert refused.is_error and "avif or jxl" in refused.text, refused.text
assert not export("sdr.jpg").is_error, "an ordinary export afterwards"
print("HDR export ok (%d formats)" % formats if formats else "HDR export skipped: no AVIF or JPEG XL here", flush=True)
eng.close()
