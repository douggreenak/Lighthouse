#!/usr/bin/env python3
"""End-to-end test of the darktable-mcp `thumbnail` tool.

usage: thumbnail_cache.py /path/to/darktable-mcp some_image.jpg

Copies the image into a scratch folder and a scratch library, so nothing the
caller owns is touched. Checks that the first call renders, the second is
served from the cache, an edit invalidates it, and a bad request is an error.
"""
import base64
import json
import os
import shutil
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

        def call(method, params=None):
            n[0] += 1
            p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": n[0],
                                      "method": method, "params": params or {}}) + "\n")
            p.stdin.flush()
            return json.loads(p.stdout.readline())["result"]

        def tool(name, **args):
            return call("tools/call", {"name": name, "arguments": args})

        call("initialize")
        tool("import_images", folder=photos)
        imgid = json.loads(tool("list_images")["content"][0]["text"])[0]["imgid"]

        first = tool("thumbnail", imgid=imgid, size=128)
        assert not first["isError"] and first["cached"] is False, first
        png = base64.b64decode(first["content"][0]["data"])
        assert png.startswith(b"\x89PNG"), "not a PNG"

        second = tool("thumbnail", imgid=imgid, size=128)
        assert second["cached"] is True, "second call should hit the cache"

        tool("render", input={"imgid": imgid}, width=32, height=32,
             stack=[{"operation": "exposure", "params": {"exposure": 0.7}}])
        third = tool("thumbnail", imgid=imgid, size=128)
        assert third["cached"] is False, "an edit should invalidate the cache"

        assert tool("thumbnail")["isError"], "a missing imgid should be an error"
        p.stdin.close()
        p.wait(timeout=30)
    print("thumbnail cache test ok")


if __name__ == "__main__":
    main()
