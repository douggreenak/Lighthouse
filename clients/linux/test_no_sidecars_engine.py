#!/usr/bin/env python3
"""Edits, ratings and labels stay in the project: no .xmp file appears beside the photos and the originals are not touched,
until write_sidecars is asked for; a project opened again has all of it.

usage: test_no_sidecars_engine.py ENGINE_BINARY IMAGE
"""
import hashlib
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402


def snapshot(folder):
    return {n: hashlib.sha1(open(os.path.join(folder, n), "rb").read()).hexdigest() for n in sorted(os.listdir(folder))}


with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as tmp:
    tmp = os.path.realpath(tmp)   # macOS reaches its temporary folder through a link, and the engine says where it leads
    photos = os.path.join(tmp, "photos")
    os.makedirs(photos)
    shutil.copy(sys.argv[2], os.path.join(photos, "a.jpg"))
    shutil.copy(sys.argv[2], os.path.join(photos, "b.jpg"))
    before = snapshot(photos)
    cfg = os.path.join(tmp, "project")
    eng = Engine(cfg, sys.argv[1])
    eng.call("import_images", folder=photos).result(120)
    found = {os.path.basename(i["path"]): i["imgid"] for i in eng.call("list_images").result(30).json}
    ids = [found["a.jpg"], found["b.jpg"]]
    r = eng.call("render", input={"imgid": ids[0]}, width=64, height=64, stack=[{"operation": "exposure", "params": {"exposure": 0.7}}]).result(120)
    assert not r.is_error, r.text
    eng.call("set_rating", imgids=ids, rating=4).result(30)
    eng.call("set_color_label", imgids=[ids[0]], color="red").result(30)
    eng.call("tag_images", imgids=ids, tags=["trip"]).result(30)
    assert snapshot(photos) == before, ("the folder of photos changed", set(snapshot(photos).items()) ^ set(before.items()))
    eng.close()
    # opened again: all of it is in the project
    eng = Engine(cfg, sys.argv[1])
    listed = eng.call("list_images").result(30).json
    assert all(i.get("rating") == 4 for i in listed), listed
    hist = eng.call("get_history", imgid=ids[0]).result(30).json
    assert any(h["operation"] == "exposure" and h.get("enabled") for h in hist), hist
    assert snapshot(photos) == before, "still untouched"
    # on request: a sidecar for the one photo
    out = eng.call("write_sidecars", imgids=[ids[0]]).result(60)
    assert not out.is_error, out.text
    assert [os.path.normpath(p) for p in out.json["written"]] == [os.path.join(photos, "a.jpg.xmp")], out.json
    assert sorted(set(snapshot(photos)) - set(before)) == ["a.jpg.xmp"]
    assert snapshot(photos)["b.jpg"] == before["b.jpg"] and snapshot(photos)["a.jpg"] == before["a.jpg"], "the originals themselves are never written"
    eng.close()
print("no sidecars ok")
