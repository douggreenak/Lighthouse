#!/usr/bin/env python3
"""End-to-end test of the darktable-mcp `preview` tool.

usage: preview.py /path/to/darktable-mcp some_image.jpg

Works on a scratch copy of the image and a scratch library. Checks that a
preview shows the edit, leaves the image's history, the library and the folder
untouched, and that a burst of requests for one image renders only the last.
"""
import base64
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile


def main():
    binary, image = sys.argv[1], sys.argv[2]
    with tempfile.TemporaryDirectory() as tmp:
        photos = os.path.join(tmp, "photos")
        os.makedirs(photos)
        shutil.copy(image, photos)
        cfg = os.path.join(tmp, "cfg")
        p = subprocess.Popen(
            [binary, "--core", "--configdir", cfg, "--cachedir", cfg + "/cache"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True)
        n = [0]

        def send(method, params=None):
            n[0] += 1
            p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": n[0], "method": method,
                                      "params": params or {}}) + "\n")
            return n[0]

        def recv():
            return json.loads(p.stdout.readline())

        def call(method, params=None):
            send(method, params)
            p.stdin.flush()
            return recv()["result"]

        def tool(name, **args):
            return call("tools/call", {"name": name, "arguments": args})

        def text(r):
            return json.loads(r["content"][0]["text"])

        call("initialize")
        tool("import_images", folder=photos)
        imgs = text(tool("list_images"))
        imgid = imgs[0]["imgid"]
        files_before = sorted(os.listdir(photos))

        def brightness(r):
            # compare via file size of the PNG: a brighter render is different data
            return base64.b64decode(r["content"][0]["data"])

        plain = tool("preview", imgid=imgid, size=128)
        assert not plain["isError"] and not plain.get("cancelled"), plain
        # the first preview of a photo stores its automatic modules, as opening it does; that is not an edit
        history_before = tool("get_history", imgid=imgid)["content"][0]["text"]
        assert not text(tool("list_images"))[0].get("edited"), "a preview counts as an edit"
        bright = tool("preview", imgid=imgid, size=128,
                      stack=[{"operation": "exposure", "params": {"exposure": 2.0}}])
        assert not bright["isError"], bright
        assert brightness(plain) != brightness(bright), "the edit did not show"

        assert tool("get_history", imgid=imgid)["content"][0]["text"] == history_before, \
            "preview changed the image's history"
        assert not text(tool("list_images"))[0].get("edited"), "a preview counts as an edit"
        assert len(text(tool("list_images"))) == len(imgs), "preview left a row behind"
        assert sorted(os.listdir(photos)) == files_before, "preview wrote a file"

        # a burst: queue several requests before reading any answer
        ids = [send("tools/call", {"name": "preview", "arguments": {
            "imgid": imgid, "size": 128,
            "stack": [{"operation": "exposure", "params": {"exposure": 0.2 * i}}]}})
            for i in range(1, 7)]
        p.stdin.flush()
        results = {}
        for _ in ids:
            r = recv()
            results[r["id"]] = r["result"]
        assert not results[ids[-1]].get("cancelled"), "the newest request must render"
        cancelled = sum(1 for i in ids if results[i].get("cancelled"))
        assert cancelled >= 1, "no stale request was skipped"
        print("burst: %d of %d skipped" % (cancelled, len(ids)))

        # crop, rotate and straighten need no tools of their own: they are
        # ordinary modules in the stack (see "Crop and rotate" in src/mcp/README.md)
        def dims(r):
            png = base64.b64decode(r["content"][0]["data"])
            return struct.unpack(">II", png[16:24])

        w0, h0 = dims(plain)
        cropped = tool("preview", imgid=imgid, size=400, stack=[
            {"operation": "crop", "params": {"cx": 0.0, "cy": 0.0, "cw": 0.5, "ch": 1.0}}])
        base = tool("preview", imgid=imgid, size=400)
        bw, bh = dims(base)
        cw, ch = dims(cropped)
        assert abs((cw / ch) - 0.5 * (bw / bh)) < 0.05, ("crop", (bw, bh), (cw, ch))
        rotated = tool("preview", imgid=imgid, size=400, stack=[
            {"operation": "flip", "params": {"orientation": "ORIENTATION_ROTATE_CW_90_DEG"}}])
        rw, rh = dims(rotated)
        assert (rw < rh) == (bw > bh), ("rotate", (bw, bh), (rw, rh))

        assert tool("preview")["isError"], "a missing imgid should be an error"

        # previews keep a hidden duplicate between calls. an engine that dies
        # with one in place must not leave it in the library
        tool("preview", imgid=imgid, size=64,
             stack=[{"operation": "exposure", "params": {"exposure": 0.4}}])
        p.kill()
        p.wait(timeout=30)
        p = subprocess.Popen(
            [binary, "--core", "--configdir", cfg, "--cachedir", cfg + "/cache"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True)
        call("initialize")
        assert len(text(tool("list_images"))) == 1, "a crash left a preview duplicate behind"
        p.stdin.close()
        p.wait(timeout=30)
    print("preview test ok")


if __name__ == "__main__":
    main()
