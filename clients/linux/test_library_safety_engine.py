#!/usr/bin/env python3
"""Ways a library call could lose work, through a real engine: versions after a rename (issue 337), a rename pattern
with no extension (338), trash with the files away (339), --read-only (342), and the edit time (382).

usage: test_library_safety_engine.py ENGINE_BINARY IMAGE
"""
import http.client
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zlib
import struct

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import local  # noqa: E402
from lighthouse_gtk.develop import neutral_values, stack_for  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402


def png(path, w=90, h=60):
    """A mask that selects the left half."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    rows = b"".join(b"\0" + b"\xff" * (w // 2) + b"\0" * (w - w // 2) for _ in range(h))
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def travels(binary, image, tmp):
    """Ratings, keywords, edits and AI masks arrive with copies brought in by Import with options (340, 341), and a
    rotation that was stepped back over is not counted (373)."""
    photos, out, dest = os.path.join(tmp, "from"), os.path.join(tmp, "out"), os.path.join(tmp, "to")
    os.makedirs(photos)
    shutil.copy(image, os.path.join(photos, "m.jpg"))

    def session(cfg):
        eng = Engine(os.path.join(tmp, cfg), binary)

        def call(tool, **args):
            r = eng.call(tool, **args).result(120)
            assert not r.is_error, (tool, r.text)
            return r.json
        return eng, call

    eng, call = session("cfg-a")
    try:
        png(os.path.join(tmp, "cfg-a", "lighthouse-mattes", "left.png"))
        call("import_images", folder=photos)
        (one,) = [i["imgid"] for i in call("list_images")]
        adj = local.Adjustment(1, {"type": "raster", "matte": "left.png"}, values={"exposure.exposure": 2.0})
        call("commit_edit", imgid=one, stack=local.stack([adj]))
        call("set_rating", imgids=[one], rating=4)
        call("tag_images", imgids=[one], tags=["travels"])
        call("copy_with_edits", imgids=[one], destination=out)
        assert os.path.isfile(os.path.join(out, "lighthouse-mattes", "left.png")), os.listdir(out)
    finally:
        eng.close()

    eng, call = session("cfg-b")
    try:
        res = call("ingest_images", folder=out, destination=dest, recursive=True, move=True)
        assert res["import"]["imported"] == 1 and res["moved"] == 1, res
        (got,) = call("list_images")
        assert got["rating"] == 4, got
        assert "travels" in [t["name"] for t in call("list_tags")]
        (back,) = local.from_history(call("get_history", imgid=got["imgid"]))
        assert back.kind == "raster", back
        assert os.path.isfile(os.path.join(tmp, "cfg-b", "lighthouse-mattes", "left.png"))
        assert not [f for f in os.listdir(out) if f.startswith("m.")], os.listdir(out)

        # upright, then a turn, then back before it: the next turn is a single one
        imgid = got["imgid"]
        start = len(call("get_history", imgid=imgid))
        call("transform_images", imgids=[imgid], op="rotate_right")
        turned = call("get_history", imgid=imgid)
        call("change_history", imgid=imgid, action="go", end=start)
        call("transform_images", imgids=[imgid], op="rotate_right")
        flips = [[m["fields"]["orientation"] for m in h if m["operation"] == "flip"][-1]
                 for h in (turned, call("get_history", imgid=imgid))]
        assert flips[0] == flips[1], flips
    finally:
        eng.close()


def post(port, path, body, token=None):
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path), data=json.dumps(body).encode(), method="POST")
    if token:
        req.add_header("X-Token", token)
    try:
        r = urllib.request.urlopen(req, timeout=60)
        return r.status, r.read()
    except urllib.error.HTTPError as x:
        return x.code, x.read()


def tablet(binary, image, tmp):
    """Guessing PINs is slowed without locking anyone out (354), and closing the app while the tablet is busy ends
    the engine cleanly (353)."""
    photos = os.path.join(tmp, "tab")
    os.makedirs(photos)
    for i in range(12):
        shutil.copy(image, os.path.join(photos, "%02d.jpg" % i))
    eng = Engine(os.path.join(tmp, "tabcfg"), binary)
    try:
        eng.call("import_images", folder=photos).result(120)
        ids = [i["imgid"] for i in eng.call("list_images").result(30).json]
        port = eng.call("remote_start", port=0, pin="4242").result(20).json["port"]
        def guess(address, pin):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=60, source_address=(address, 0))
            try:
                c.request("POST", "/api/login", json.dumps({"pin": pin}))
                r = c.getresponse()
                return r.status, r.read()
            finally:
                c.close()

        if _can_be(("127.0.1.1", 0)):
            took = []
            for n in range(23):         # a new address each time, so none of them locks
                t = time.time()
                assert guess("127.0.1.%d" % (n + 1), "0000")[0] == 401
                took.append(time.time() - t)
            assert max(took[:20]) < 0.9 and min(took[20:]) > 0.9, took
            t = time.time()
            code, body = guess("127.0.2.1", "4242")
            assert code == 200 and time.time() - t < 0.9, ("the owner is neither refused nor slowed", code)
        else:           # macOS has only the one loopback address, and one address is locked long before the slowing
            print("no other loopback addresses: the slowing of wrong PINs was not checked")
            code, body = guess("127.0.0.1", "4242")
            assert code == 200, code
        token = json.loads(body)["token"]
        busy = [threading.Thread(target=lambda i=i: _quietly(
            post, port, "/api/call", {"name": "commit_edit", "arguments": {"imgid": i, "stack": [
                {"operation": "exposure", "params": {"exposure": 0.7}}]}}, token), daemon=True) for i in ids]
        for t in busy:
            t.start()
        time.sleep(0.3)
    finally:
        eng.close()
    assert eng._proc.wait(timeout=60) == 0, ("the engine ended badly", eng._proc.returncode)


def _can_be(address):
    with socket.socket() as s:
        try:
            s.bind(address)
        except OSError:
            return False
    return True


def _quietly(fn, *args):
    try:
        fn(*args)
    except OSError:
        pass        # the server went away under it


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
        windows = os.name == "nt"
        wrapper = os.path.join(tmp, "read-only-engine" + (".bat" if windows else ""))
        with open(wrapper, "w") as f:
            f.write(('@"%s" --read-only %%*\n' if windows else '#!/bin/sh\nexec "%s" --read-only "$@"\n') % os.path.abspath(binary))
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
        tablet(binary, image, tmp)
        travels(binary, image, tmp)
    print("library safety ok")


if __name__ == "__main__":
    main(*sys.argv[1:3])
