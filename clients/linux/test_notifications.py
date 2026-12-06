#!/usr/bin/env python3
"""The engine tells the client what changed: after its own writes, and when another process writes the library.

usage: test_notifications.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402


def main(binary, image):
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copy(image, os.path.join(tmp, "a.jpg"))
        cfg = os.path.join(tmp, "cfg")
        seen, ev = [], threading.Event()

        def got(what, imgids):
            seen.append((what, imgids))
            ev.set()

        def wait(pred, timeout=10):
            end = time.time() + timeout
            while time.time() < end:
                if any(pred(w, i) for w, i in seen):
                    return True
                time.sleep(0.05)
            return False

        eng = Engine(cfg, binary)
        eng.on_change = got
        other = None
        try:
            eng.call("import_images", folder=tmp).result(120)
            assert wait(lambda w, i: "images" in w and "rolls" in w), seen
            imgid = eng.call("list_images").result(30).json[0]["imgid"]
            n = len(seen)
            eng.call("list_images").result(30)
            eng.call("get_history", imgid=imgid).result(30)
            time.sleep(1.5)
            assert len(seen) == n, "reading changes nothing: %s" % seen[n:]

            eng.call("set_rating", imgids=[imgid], rating=4).result(30)
            assert wait(lambda w, i: w == ["ratings"] and i == [imgid]), seen
            eng.call("set_color_label", imgids=[imgid], color="red").result(30)
            assert wait(lambda w, i: w == ["labels"]), seen
            eng.call("tag_images", imgids=[imgid], tags=["x"]).result(30)
            assert wait(lambda w, i: w == ["tags"] and i == [imgid]), seen
            bad = eng.call("set_rating", imgids=[imgid], rating=99).result(30)
            n = len(seen)
            time.sleep(1.5)
            assert bad.is_error and len(seen) == n, "a failed call changes nothing"

            # another process writes the same library: a second engine on the same config folder
            eng.close()
            eng = Engine(cfg, binary)
            eng.on_change = got
            seen.clear()
            time.sleep(1.5)
            assert not seen, "a quiet engine says nothing: %s" % seen
            import sqlite3
            db = sqlite3.connect(os.path.join(cfg, "library.db"), timeout=20)
            db.execute("UPDATE main.images SET flags = flags + 1 WHERE id = ?", (imgid,))   # a real change
            db.commit()
            db.close()
            assert wait(lambda w, i: w == ["external"], 15), "an outside write is announced: %s" % seen

            # a plain client that did not ask gets one line per request and nothing else
            import json
            import subprocess
            raw = subprocess.Popen([binary, "--core", "--configdir", os.path.join(tmp, "cfg2"), "--cachedir", os.path.join(tmp, "cfg2", "cache"),
                                    "--disable-opencl"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)

            def ask(i, method, params):
                raw.stdin.write(json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": params}) + "\n")
                raw.stdin.flush()
                return json.loads(raw.stdout.readline())

            assert ask(1, "initialize", {})["id"] == 1
            assert ask(2, "tools/call", {"name": "import_images", "arguments": {"folder": tmp}})["id"] == 2
            assert ask(3, "ping", {})["id"] == 3, "no notification between the answers"
            raw.stdin.close()
            raw.wait(timeout=20)
        finally:
            eng.close()
    print("notifications ok")


if __name__ == "__main__":
    main(*sys.argv[1:3])
