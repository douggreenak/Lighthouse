#!/usr/bin/env python3
"""Export choices: file names, color space, output sharpening, watermark and a size limit (engine only).

usage: test_export_options.py ENGINE_BINARY IMAGE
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
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)
imgid = eng.call("list_images").result(30).json[0]["imgid"]
runs = [0]


def export(**more):
    runs[0] += 1
    out = tmp + "/out%d" % runs[0]
    res = eng.call("export_images", imgids=[imgid], out_dir=out, format="jpeg", quality=92, width=1600, height=1600,
                   strip_metadata=True, **more).result(120)
    assert not res.is_error, res.text
    names = os.listdir(out)
    assert len(names) == 1, names
    return names[0], open(os.path.join(out, names[0]), "rb").read()


name, plain = export()
assert name == "a.jpg"
again = export()[1]
third = export()[1]
print("SAME", again == plain, third == again, len(third))
assert third == again, "stable"
plain = again
assert export(name_template="trip_{seq}")[0].startswith("trip_"), "names follow the pattern"
assert export(sharpen_for="matte")[1] != plain, "output sharpening changes the file"
assert export(watermark="Lighthouse", watermark_opacity=100)[1] != plain, "the watermark is on the picture"
assert export(color_space="prophoto")[1] != plain
limit = len(plain) // 2048
assert len(export(max_kb=limit)[1]) <= limit * 1024 < len(plain), "a size limit is kept"
assert export()[1] == plain, "and none of it stays on the photo"
assert len(eng.call("list_images").result(30).json) == 1, "no scratch copy is left"
eng.close()
shutil.rmtree(tmp, ignore_errors=True)
print("export options ok")
