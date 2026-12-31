#!/usr/bin/env python3
"""Engine test: import with move removes an original only when this run made its copy and it matches.

usage: test_ingest_move.py /path/to/lighthouse-engine some_image.jpg
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile


def main():
    binary, image = sys.argv[1], sys.argv[2]
    with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as tmp:
        card, dest = os.path.join(tmp, "card"), os.path.join(tmp, "dest")
        os.makedirs(card)
        os.makedirs(dest)
        for name in ("a.jpg", "b.jpg", "c.jpg"):
            shutil.copy(image, os.path.join(card, name))
        with open(os.path.join(card, "a.jpg.xmp"), "w") as f:
            f.write("<x/>")
        with open(os.path.join(dest, "b.jpg"), "wb") as f:      # another file already has b's name
            f.write(b"something else")
        cfg = os.path.join(tmp, "cfg")
        p = subprocess.Popen([binary, "--core", "--configdir", cfg, "--cachedir", cfg + "/cache"],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        n = [0]

        def call(method, params=None):
            n[0] += 1
            p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": n[0], "method": method, "params": params or {}}) + "\n")
            p.stdin.flush()
            while True:
                reply = json.loads(p.stdout.readline())
                if reply.get("id") == n[0]:
                    return reply["result"]

        def tool(tool_name, **args):
            r = call("tools/call", {"name": tool_name, "arguments": args})
            assert not r["isError"], r
            return json.loads(r["content"][0]["text"])

        call("initialize")
        r = tool("ingest_images", paths=[os.path.join(card, x) for x in ("a.jpg", "b.jpg", "c.jpg")],
                 destination=dest, rename="{name}.{ext}", move=True)
        assert r["moved"] == 3 and os.listdir(card) == [], r
        # the other file of that name is left as it was, and b is copied beside it
        with open(os.path.join(dest, "b.jpg"), "rb") as f:
            assert f.read() == b"something else"
        assert os.path.isfile(os.path.join(dest, "b_2.jpg")), os.listdir(dest)
        assert os.path.isfile(os.path.join(dest, "a.jpg.xmp")) and os.path.isfile(os.path.join(dest, "c.jpg")), r
        # copying over itself: nothing may be removed, whatever was asked
        same = os.path.join(tmp, "same")
        os.makedirs(same)
        shutil.copy(image, os.path.join(same, "d.jpg"))
        r = tool("ingest_images", folder=same, destination=same, rename="{name}.{ext}", move=True)
        assert r["moved"] == 0 and os.listdir(same) == ["d.jpg"], r
        p.stdin.close()
        p.wait(timeout=30)
    print("ingest move ok")


if __name__ == "__main__":
    main()
