#!/usr/bin/env python3
"""tag_images, list_tags and list_images' tag filter through a real engine.

usage: test_tags_engine.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402


def main(binary, image):
    with tempfile.TemporaryDirectory() as tmp:
        shoot = os.path.join(tmp, "shoot")
        os.makedirs(shoot)
        for n in ("a.jpg", "b.jpg", "c.jpg"):
            shutil.copy(image, os.path.join(shoot, n))
        eng = Engine(os.path.join(tmp, "cfg"), binary)
        try:
            eng.call("import_images", folder=shoot).result(120)
            ids = [i["imgid"] for i in eng.call("list_images").result(30).json]
            assert eng.call("tag_images", imgids=ids[:2], tags=["Lightroom|Collections|Trips"]).result(30).json["changed"] == 2
            assert eng.call("tag_images", imgids=ids[:1], tags=["Lightroom|Collections|Trips"]).result(30).json["changed"] == 0
            eng.call("tag_images", imgids=ids[2:], tags=["Lightroom|Collections|Family"]).result(30)
            tags = {t["name"]: t["count"] for t in eng.call("list_tags").result(30).json}
            assert tags["Lightroom|Collections|Trips"] == 2 and tags["Lightroom|Collections|Family"] == 1, tags
            sel = lambda tag: sorted(i["imgid"] for i in eng.call("list_images", tag=tag).result(30).json)
            assert sel("Lightroom|Collections|Trips") == sorted(ids[:2])
            assert sel("Lightroom") == sorted(ids), "a parent tag finds everything below it"
            assert sel("Light") == [], "a prefix of a name is not a parent"
            assert eng.call("tag_images", imgids=ids[:1], tags=["Lightroom|Collections|Trips"], remove=True).result(30).json["changed"] == 1
            assert sel("Lightroom|Collections|Trips") == [ids[1]]
        finally:
            eng.close()
    print("tags ok")


if __name__ == "__main__":
    main(*sys.argv[1:3])
