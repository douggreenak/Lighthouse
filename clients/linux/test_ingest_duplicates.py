#!/usr/bin/env python3
"""A card holding a shot that is already in the library does not import it twice (engine only).

usage: test_ingest_duplicates.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402

tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
for d in ("photos", "card", "dest"):
    os.makedirs(tmp + "/" + d)
shutil.copy(sys.argv[2], tmp + "/photos/a.jpg")
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)
imgid = eng.call("list_images").result(30).json[0]["imgid"]
res = eng.call("set_capture_time", imgids=[imgid], to="2026-05-04 12:00:00").result(30)
assert not res.is_error, res.text
res = eng.call("write_sidecars", imgids=[imgid]).result(30)
# the card holds the file as the library knows it: same name, and an EXIF time that matches
dated = eng.call("export_images", imgids=[imgid], out_dir=tmp + "/card", format="jpeg", name_template="a").result(120)
assert not dated.is_error, dated.text
(card,) = os.listdir(tmp + "/card")
assert card == "a.jpg", card
res = eng.call("ingest_images", folder=tmp + "/card", destination=tmp + "/dest").result(120)
assert not res.is_error, res.text
assert res.json["already_in_library"] == 1 and res.json["copied"] == 0, res.json
assert os.listdir(tmp + "/dest") == []
assert len(eng.call("list_images").result(30).json) == 1
# under another name it is a new file
os.rename(tmp + "/card/a.jpg", tmp + "/card/b.jpg")
res = eng.call("ingest_images", folder=tmp + "/card", destination=tmp + "/dest").result(120)
assert res.json["already_in_library"] == 0 and res.json["copied"] == 1, res.json
eng.close()
shutil.rmtree(tmp, ignore_errors=True)
print("ingest duplicates ok")
