#!/usr/bin/env python3
"""Ways a library call could lose work, through a real engine: versions after a rename (issue 337), a rename pattern
with no extension (338), trash with the files away (339), --read-only (342), and the edit time (382).

usage: test_library_safety_engine.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.develop import neutral_values, stack_for  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402


def main(binary, image):
    with tempfile.TemporaryDirectory() as tmp:
        photos, card, cfg = os.path.join(tmp, "p"), os.path.join(tmp, "card"), os.path.join(tmp, "cfg")
        os.makedirs(photos)
        os.makedirs(card)
        for n in ("a.jpg", "b.jpg"):
            shutil.copy(image, os.path.join(photos, n))
        shutil.copy(image, os.path.join(card, "IMG_1.jpg"))
        eng = Engine(cfg, binary)

        def call(tool, **args):
            r = eng.call(tool, **args).result(120)
            assert not r.is_error, (tool, r.text)
            return r.json

        try:
            call("import_images", folder=photos)
            a, b = sorted(i["imgid"] for i in call("list_images"))
            assert not any(i.get("changed") for i in call("list_images")), "nothing is edited yet"
            values = neutral_values()
            values["exposure.exposure"] = 0.5
            assert not eng.call("commit_edit", imgid=a, stack=stack_for(values, set())).result(60).is_error
            changed = {i["imgid"]: i.get("changed") for i in call("list_images")}
            assert changed[a] and not changed[b], changed

            call("change_history", imgid=a, action="save", name="My look")
            call("rename_images", imgids=[a], pattern="renamed")
            versions = call("list_history", imgid=a)["versions"]
            assert [v["name"] if isinstance(v, dict) else v for v in versions] == ["My look"], versions

            made = os.path.join(tmp, "dest")
            res = call("ingest_images", folder=card, destination=made, rename="{date}_{seq}", move=True)
            names = [f for f in os.listdir(made) if not f.endswith(".xmp")]
            assert len(names) == 1 and names[0].endswith(".jpg"), names
            assert res["import"]["imported"] == 1 and res["moved"] == 1 and not os.listdir(card), res

            # the drive is away: nothing may leave the library on the word that its file was trashed
            copy = call("duplicate_image", imgid=b)
            both = [b, copy["imgid"]]
            os.rename(photos, photos + ".away")
            res = call("remove_images", imgids=both, trash=True)
            assert not res["removed"] and sorted(f["imgid"] for f in res["failed"]) == sorted(both), res
            os.rename(photos + ".away", photos)
            assert len(call("list_images")) == 4
        finally:
            eng.close()

        # --read-only goes before --core, so it takes a wrapper
        wrapper = os.path.join(tmp, "read-only-engine")
        with open(wrapper, "w") as f:
            f.write('#!/bin/sh\nexec "%s" --read-only "$@"\n' % os.path.abspath(binary))
        os.chmod(wrapper, 0o755)
        eng = Engine(cfg, wrapper)
        try:
            before = call("list_images")
            first = before[0]["imgid"]
            for tool, args in (("remove_images", {"imgids": [first], "trash": True}), ("duplicate_image", {"imgid": first}),
                               ("stack_images", {"imgids": [i["imgid"] for i in before[:2]]}),
                               ("write_sidecars", {"imgids": [first]}), ("set_rating", {"imgids": [first], "rating": 1})):
                r = eng.call(tool, **args).result(60)
                assert r.is_error and "read-only" in r.text, (tool, r.text)
            assert call("list_images") == before
        finally:
            eng.close()
    print("library safety ok")


if __name__ == "__main__":
    main(*sys.argv[1:3])
