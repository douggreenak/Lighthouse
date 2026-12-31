#!/usr/bin/env python3
"""ingest_images through a real engine: copy, rename, second copy, style, keywords, and only-new on a second run.

usage: test_ingest_engine.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402


def without_exif(jpeg):
    """The picture without what says when it was taken: with the same name and moment it would be the same shot."""
    out, i = jpeg[:2], 2
    while i + 4 <= len(jpeg) and jpeg[i] == 0xFF and jpeg[i + 1] != 0xDA:
        end = i + 2 + int.from_bytes(jpeg[i + 2:i + 4], "big")
        if jpeg[i + 1] != 0xE1:
            out += jpeg[i:end]
        i = end
    return out + jpeg[i:]


def main(binary, image):
    with tempfile.TemporaryDirectory() as tmp:
        card = os.path.join(tmp, "card", "DCIM", "100")
        os.makedirs(card)
        for n in ("IMG_0001.jpg", "IMG_0002.jpg"):
            shutil.copy(image, os.path.join(card, n))
        dest, bak = os.path.join(tmp, "photos"), os.path.join(tmp, "backup")
        cfg = os.path.join(tmp, "cfg")
        eng = Engine(cfg, binary)
        try:
            args = dict(folder=os.path.join(tmp, "card"), recursive=True, destination=dest, backup=bak,
                        rename="{year}/{seq}_{name}.{ext}", keywords=["trip", "2026"])
            bad = eng.call("ingest_images", **dict(args, rename="../x")).result(60)
            assert bad.is_error, bad.text
            res = eng.call("ingest_images", **args).result(120)
            assert not res.is_error, res.text
            j = res.json
            assert j["copied"] == 2 and j["backed_up"] == 2 and j["import"]["imported"] == 2, j
            assert j["tags_attached"] == 4, j
            names = sorted(f for _r, _d, fs in os.walk(dest) for f in fs if not f.endswith(".xmp"))
            assert names == ["0001_IMG_0001.jpg", "0002_IMG_0002.jpg"], names
            assert sorted(f for _r, _d, fs in os.walk(bak) for f in fs if not f.endswith(".xmp")) == names

            # a second run finds everything already there: nothing copied, nothing new imported
            again = eng.call("ingest_images", **args).result(60).json
            assert again["copied"] == 0 and again["already_in_destination"] == 2, again
            assert again["import"]["imported"] == 0 and again["tags_attached"] == 0, again

            # a style is applied to new photos only
            eng.call("save_style", name="ingest-test", imgid=j["import"]["images"][0]["imgid"]).result(30)
            shutil.copy(image, os.path.join(tmp, "card", "IMG_0003.jpg"))
            three = eng.call("ingest_images", **dict(args, rename="{name}.{ext}", style="ingest-test")).result(120)
            assert not three.is_error, three.text
            assert three.json["style_applied"] is True and three.json["import"]["imported"] == 3, three.json
            missing = eng.call("ingest_images", **dict(args, style="no-such-style")).result(30)
            assert missing.is_error or missing.json["style_applied"] is False

            # another camera's photo under a name already used is copied beside it, not taken for the same one, and
            # reading that card again still finds it there (issue 328)
            other = os.path.join(tmp, "card2")
            os.makedirs(other)
            with open(os.path.join(other, "IMG_0001.jpg"), "wb") as f:
                f.write(without_exif(open(image, "rb").read()) + b"another picture")
            # without a capture time the file's own stands for it: two written in the same second would be one shot
            os.utime(os.path.join(other, "IMG_0001.jpg"), (1_000_000_000, 1_000_000_000))
            twin = dict(args, folder=other, rename="{name}.{ext}")
            res = eng.call("ingest_images", **twin).result(120)
            assert not res.is_error, res.text
            assert res.json["copied"] == 1 and res.json["backed_up"] == 1, res.json
            assert res.json["already_in_destination"] == 0, res.json
            for folder in (dest, bak):
                assert open(os.path.join(folder, "IMG_0001_2.jpg"), "rb").read().endswith(b"another picture"), folder
                assert not open(os.path.join(folder, "IMG_0001.jpg"), "rb").read().endswith(b"another picture")
            again = eng.call("ingest_images", **twin).result(60).json
            assert again["copied"] == 0 and again["already_in_destination"] == 1, again
        finally:
            eng.close()
    print("ingest ok")


if __name__ == "__main__":
    main(*sys.argv[1:3])
