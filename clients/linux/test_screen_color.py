#!/usr/bin/env python3
"""Previews for a screen with more colors than sRGB: "p3" gives a tagged Display P3 picture, a profile file converts
to it, and one that cannot be read leaves the picture sRGB (needs the engine).

usage: test_screen_color.py ENGINE_BINARY some_image.jpg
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


def preview(**kw):
    res = eng.call("preview", imgid=imgid, size=600, format="jpeg",
                   stack=[{"operation": "colorbalancergb", "params": {"saturation_global": 0.4}}], **kw).result(120)
    assert not res.is_error, res.text
    return res.image_bytes


plain = preview()
assert b"ICC_PROFILE" not in plain
p3 = preview(screen="p3")
assert b"ICC_PROFILE" in p3 and p3 != plain, "a tagged Display P3 picture"
assert preview() == plain, "the next ordinary preview is sRGB again"
assert preview(screen=tmp + "/none.icc") == plain, "a profile that is not there changes nothing"
adobe = "/usr/share/color/icc/colord/AdobeRGB1998.icc"
if os.path.exists(adobe):
    converted = preview(screen=adobe)
    assert b"ICC_PROFILE" not in converted and converted != plain, "converted to the screen's profile"
print("screen color ok", flush=True)
eng.close()
