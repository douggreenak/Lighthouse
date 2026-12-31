#!/usr/bin/env python3
"""Merges live in the project: the result is kept inside it, never beside the photos; the recipe is stored and can be redone with other
settings; the sources can be hidden; a folder can be renamed; and moving the project moves the merged pictures with it.

usage: test_merge_project_engine.py ENGINE_BINARY IMAGE_A IMAGE_B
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
    shutil.copy(sys.argv[3], os.path.join(photos, "b.jpg"))
    before = snapshot(photos)
    cfg = os.path.join(tmp, "project")
    eng = Engine(cfg, sys.argv[1])
    eng.call("import_images", folder=photos).result(120)
    ids = [i["imgid"] for i in eng.call("list_images").result(30).json]
    res = eng.call("merge_images", imgids=ids, mode="hdr", settings={"exposure": 0.5, "quality": 80}, hide_sources=True).result(300)
    assert not res.is_error, res.text
    new = res.json["imgid"]
    assert os.path.normpath(res.json["path"]).startswith(os.path.join(cfg, "merged")), res.json
    assert snapshot(photos) == before, "nothing was written beside the photos"
    shown = [i["imgid"] for i in eng.call("list_images").result(30).json]
    assert shown == [new], ("the sources are hidden", shown)
    assert len(eng.call("list_images", include_hidden=True).result(30).json) == 3
    rolls = eng.call("list_film_rolls").result(30).json
    merged = [r for r in rolls if r.get("in_project")]
    assert merged and merged[0]["name"] == "Merged photos" and merged[0]["images"] == 1, rolls
    rec = eng.call("get_merge", imgid=new).result(30).json
    assert rec["mode"] == "hdr" and rec["hide_sources"] is True and rec["settings"]["exposure"] == 0.5
    assert [s["imgid"] for s in rec["sources"]] == ids and all(s["present"] for s in rec["sources"]), rec
    t1 = eng.call("thumbnail", imgid=new, size=128).result(60).image_bytes
    again = eng.call("remerge", imgid=new, settings={"exposure": 2.0, "contrast": 0.2}, hide_sources=False).result(300)
    assert not again.is_error and again.json["imgid"] == new, again.text
    assert len(eng.call("list_images").result(30).json) == 3, "the sources are back"
    t2 = eng.call("thumbnail", imgid=new, size=128).result(60).image_bytes
    assert t1 != t2, "the thumbnail follows the new settings"
    assert eng.call("get_merge", imgid=new).result(30).json["settings"] == {"exposure": 2.0, "contrast": 0.2}
    bad = eng.call("remerge", imgid=new, settings={"bogus": 1}).result(60)
    assert bad.is_error and "bogus" in bad.text, bad.text
    assert eng.call("get_merge", imgid=ids[0]).result(30).is_error
    # a folder's name
    roll = [r for r in eng.call("list_film_rolls").result(30).json if not r.get("in_project")][0]
    eng.call("rename_film_roll", film_roll=roll["film_roll"], name="Iceland trip").result(30)
    assert [r["name"] for r in eng.call("list_film_rolls").result(30).json if r["film_roll"] == roll["film_roll"]] == ["Iceland trip"]
    eng.call("rename_film_roll", film_roll=roll["film_roll"], name="").result(30)
    assert [r["name"] for r in eng.call("list_film_rolls").result(30).json if r["film_roll"] == roll["film_roll"]] == ["photos"]
    eng.call("rename_film_roll", film_roll=roll["film_roll"], name="Iceland trip").result(30)
    # only Lighthouse's name changed: the folder on the disk, its name and its files are as they were
    assert os.path.isdir(photos) and snapshot(photos) == before and os.listdir(tmp).count("photos") == 1
    assert [os.path.normpath(r["folder"]) for r in eng.call("list_film_rolls").result(30).json
            if r["film_roll"] == roll["film_roll"]] == [photos]
    eng.close()
    # the project moved to another place: the merged picture comes along, the name is kept, the photos' folder is asked for
    moved = os.path.join(tmp, "elsewhere", "project")
    shutil.copytree(cfg, moved, ignore=shutil.ignore_patterns("cache"))
    eng = Engine(moved, sys.argv[1])
    rolls = eng.call("list_film_rolls").result(30).json
    inproj = [r for r in rolls if r.get("in_project")][0]
    assert os.path.normpath(inproj["folder"]) == os.path.join(moved, "merged"), inproj
    assert [r["name"] for r in rolls if not r.get("in_project")] == ["Iceland trip"], rolls
    pic = eng.call("render", input={"imgid": new}, width=200, height=200).result(60)
    assert not pic.is_error and len(pic.image_bytes) > 1000
    # removing a merged picture gives back the sources it hid, and its folder's record goes with the folder: the folder
    # imported next gets the same id, and must not be taken for part of the project (issues 326, 327)
    eng.call("remerge", imgid=new, settings={"exposure": 0.5}, hide_sources=True).result(300)
    assert [i["imgid"] for i in eng.call("list_images").result(30).json] == [new]
    eng.call("remove_images", imgids=[new]).result(60)
    assert [i["imgid"] for i in eng.call("list_images").result(30).json] == ids, "the hidden sources are back"
    other = os.path.join(tmp, "other")
    os.makedirs(other)
    shutil.copy(sys.argv[2], os.path.join(other, "c.jpg"))
    eng.call("import_images", folder=other).result(120)

    def others():
        return [(r["name"], os.path.normpath(r["folder"]), bool(r.get("in_project")))
                for r in eng.call("list_film_rolls").result(30).json if r["name"] != "Iceland trip"]
    assert others() == [("other", other, False)], others()
    eng.close()
    eng = Engine(moved, sys.argv[1])
    assert others() == [("other", other, False)], ("still its own folder after a restart", others())
    eng.close()
print("merge project ok")
