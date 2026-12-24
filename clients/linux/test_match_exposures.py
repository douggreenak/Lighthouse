#!/usr/bin/env python3
"""Match total exposures: a shot that recorded two stops less is brought up by two, on top of the reference's own
Exposure; a photo without the camera's settings is left alone (engine only).

usage: test_match_exposures.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import struct
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import develop  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402


def with_exif(jpeg, seconds, f_number, iso):
    """The JPEG with an EXIF block saying how it was taken."""
    data = open(jpeg, "rb").read()
    head = struct.pack("<2sHI", b"II", 42, 8) + struct.pack("<HHHII", 1, 0x8769, 4, 1, 26) + bytes(4)
    values = 26 + 2 + 3 * 12 + 4
    ifd = struct.pack("<H", 3) + struct.pack("<HHII", 0x829a, 5, 1, values) \
        + struct.pack("<HHII", 0x829d, 5, 1, values + 8) + struct.pack("<HHIHH", 0x8827, 3, 1, iso, 0) + bytes(4)
    rationals = struct.pack("<IIII", 1, int(round(1 / seconds)), int(f_number * 10), 10)
    block = b"Exif\x00\x00" + head + ifd + rationals
    return data[:2] + b"\xff\xe1" + struct.pack(">H", len(block) + 2) + block + data[2:]


tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.makedirs(tmp + "/photos")
for name, seconds in (("bright.jpg", 1 / 100), ("dark.jpg", 1 / 400)):
    with open(tmp + "/photos/" + name, "wb") as f:
        f.write(with_exif(sys.argv[2], seconds, 8, 100))
shutil.copy(sys.argv[2], tmp + "/photos/unknown.jpg")
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)
ids = {os.path.basename(r["path"]): r["imgid"] for r in eng.call("list_images").result(30).json}


def call(tool, **args):
    res = eng.call(tool, **args).result(120)
    assert not res.is_error, res.text
    return res.json


values = develop.neutral_values()
values["exposure.exposure"] = 0.5
call("commit_edit", imgid=ids["bright.jpg"], stack=develop.stack_for(values, ()))
got = call("match_exposures", reference=ids["bright.jpg"], imgids=list(ids.values()))
assert got == {"matched": 1, "skipped": 1}, got
now = develop.values_from_history(call("get_history", imgid=ids["dark.jpg"]))["exposure.exposure"]
assert abs(now - 2.5) < 0.02, now
assert eng.call("match_exposures", reference=ids["unknown.jpg"], imgids=[ids["dark.jpg"]]).result(30).is_error
eng.close()
shutil.rmtree(tmp, ignore_errors=True)
print("match exposures ok")
