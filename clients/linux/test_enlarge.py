#!/usr/bin/env python3
"""Super Resolution: twice the size, the same colors, stacked with the original. Needs an engine with AI support;
downloads the model (52 MB) when it is not there and DOWNLOAD=1 is set, and is skipped otherwise.

usage: test_enlarge.py /path/to/lighthouse-engine
"""
import base64
import json
import os
import subprocess
import sys
import tempfile
import time

import cairo
import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf  # noqa: E402

W, H = 320, 240
BLOCKS = [(0.8, 0.2, 0.2), (0.2, 0.7, 0.3), (0.2, 0.3, 0.8), (0.6, 0.6, 0.6)]


def mean(picture, k):
    """The color in the middle of block `k`."""
    loader = GdkPixbuf.PixbufLoader()
    loader.write(picture)
    loader.close()
    pix = loader.get_pixbuf()
    x, y = int((k + 0.5) / 4 * pix.get_width()), pix.get_height() // 2
    i = y * pix.get_rowstride() + x * pix.get_n_channels()
    return list(pix.get_pixels()[i:i + 3])


def main():
    binary = sys.argv[1]
    with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as tmp:
        photos = os.path.join(tmp, "photos")
        os.makedirs(photos)
        surf = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H)
        d = cairo.Context(surf)
        for i, color in enumerate(BLOCKS):
            d.set_source_rgb(*color)
            d.rectangle(i * W / 4, 0, W / 4, H)
            d.fill()
        surf.write_to_png(os.path.join(photos, "blocks.png"))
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
            return call("tools/call", {"name": tool_name, "arguments": args})

        def ok(tool_name, **args):
            r = tool(tool_name, **args)
            assert not r["isError"], r
            return r

        def data(tool_name, **args):
            return json.loads(ok(tool_name, **args)["content"][0]["text"])

        call("initialize")
        models = tool("list_ai_models")
        have = {} if models["isError"] else {m["id"]: m["status"] for m in json.loads(models["content"][0]["text"])}
        if have.get("upscale-realplksr") != "downloaded":
            if models["isError"] or os.environ.get("DOWNLOAD") != "1":
                print("enlarge skipped: no AI support or no model")
                p.kill()
                return
            ok("download_ai_model", model="upscale-realplksr")
        ok("import_images", folder=photos)
        imgid = data("list_images")[0]["imgid"]

        def shot(i):
            r = ok("preview", imgid=i, size=640, stack=[])
            return base64.b64decode(r["content"][0]["data"])

        assert data("enlarge_photo", action="status") == {"state": "idle"}
        r = data("enlarge_photo", imgid=imgid)
        assert r["state"] == "running", r
        end = time.time() + 600
        while r["state"] == "running" and time.time() < end:
            time.sleep(0.5)
            r = data("enlarge_photo", action="status")
        assert r["state"] == "done", r
        out = GdkPixbuf.Pixbuf.get_file_info(r["path"])
        assert (out[1], out[2]) == (2 * W, 2 * H), out[1:]
        before, after = shot(imgid), shot(r["imgid"])
        for k in range(4):
            a, b = mean(before, k), mean(after, k)
            assert max(abs(x - y) for x, y in zip(a, b)) <= 6, ("block", k, a, b)
        assert any(i["imgid"] == r["imgid"] for i in data("list_images"))
        p.stdin.close()
        p.wait(timeout=60)
    print("enlarge ok")


if __name__ == "__main__":
    main()
