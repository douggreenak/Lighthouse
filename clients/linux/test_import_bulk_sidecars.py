#!/usr/bin/env python3
"""A big import (the folder is listed once for the sidecar lookups) still reads the .xmp files beside the photos: ratings,
and a numbered sidecar (name_01.jpg.xmp) becomes a duplicate version; photos without sidecars import clean, and nothing is
written beside the photos.

usage: test_import_bulk_sidecars.py ENGINE_BINARY IMAGE
"""
import hashlib
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402

N = 14                                    # more than 8: the bulk path
with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as tmp:
    src = os.path.join(tmp, "src")
    os.makedirs(src)
    for i in range(N):
        shutil.copy(sys.argv[2], os.path.join(src, "P_%02d.jpg" % i))
    e = Engine(os.path.join(tmp, "cfgA"), sys.argv[1])
    e.call("import_images", folder=src).result(120)
    ims = {os.path.basename(i["path"]): i["imgid"] for i in e.call("list_images").result(30).json}
    for n in ("P_03.jpg", "P_07.jpg", "P_13.jpg"):
        e.call("set_rating", imgids=[ims[n]], rating=4).result(30)
    e.call("write_sidecars", imgids=[ims[n] for n in ("P_03.jpg", "P_07.jpg", "P_13.jpg")]).result(60)
    e.close()
    assert sorted(f for f in os.listdir(src) if f.endswith(".xmp")) == ["P_03.jpg.xmp", "P_07.jpg.xmp", "P_13.jpg.xmp"]
    shutil.copy(os.path.join(src, "P_07.jpg.xmp"), os.path.join(src, "P_07_01.jpg.xmp"))   # a second version of P_07
    before = {n: hashlib.sha1(open(os.path.join(src, n), "rb").read()).hexdigest() for n in sorted(os.listdir(src))}
    e = Engine(os.path.join(tmp, "cfgB"), sys.argv[1])
    e.call("import_images", folder=src).result(120)
    got = e.call("list_images").result(30).json
    by = {}
    for i in got:
        by.setdefault(os.path.basename(i["path"]), []).append(i)
    assert len(by["P_07.jpg"]) == 2, ("the numbered sidecar is a duplicate version", {k: len(v) for k, v in by.items()})
    assert len(got) == N + 1, len(got)
    for n in ("P_03.jpg", "P_07.jpg", "P_13.jpg"):
        assert all(i["rating"] == 4 for i in by[n]), (n, [i["rating"] for i in by[n]])
    assert all(i["rating"] != 4 for n, v in by.items() if n not in ("P_03.jpg", "P_07.jpg", "P_13.jpg") for i in v)
    e.close()
    after = {n: hashlib.sha1(open(os.path.join(src, n), "rb").read()).hexdigest() for n in sorted(os.listdir(src))}
    assert after == before, "nothing written beside the photos"
print("bulk sidecar import ok")
