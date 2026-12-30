#!/usr/bin/env python3
"""The Blur slider of a mask: blurs only what the mask covers, comes back from history, and goes away at zero.

usage: test_blur_mask.py /path/to/lighthouse-engine some_image.jpg
"""
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile

import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import local  # noqa: E402


def detail(path, top, bottom):
    """How much neighboring pixels differ between the rows `top` and `bottom` (fractions)."""
    pix = GdkPixbuf.Pixbuf.new_from_file(path)
    data, stride, n, w = pix.get_pixels(), pix.get_rowstride(), pix.get_n_channels(), pix.get_width()
    rows = range(int(top * pix.get_height()), int(bottom * pix.get_height()), 3)
    return sum(abs(data[y * stride + x * n + 1] - data[y * stride + (x - 1) * n + 1])
               for y in rows for x in range(1, w)) / (len(rows) * (w - 1))


def main():
    binary, image = sys.argv[1], sys.argv[2]
    with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as tmp:
        photos = os.path.join(tmp, "photos")
        os.makedirs(photos)
        shutil.copy(image, photos)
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
            return r

        call("initialize")
        tool("import_images", folder=photos)
        imgid = json.loads(tool("list_images")["content"][0]["text"])[0]["imgid"]

        def export(name, stack):
            out = os.path.join(tmp, name + ".png")
            r = tool("render", input={"imgid": imgid}, width=900, height=900, stack=stack)
            with open(out, "wb") as f:
                f.write(base64.b64decode(next(c["data"] for c in r["content"] if c["type"] == "image")))
            return out

        adj = local.new_adjustment([], "gradient")     # covers the upper half
        adj.shape["compression"] = 0.02
        adj.values["blurs.radius"] = 60
        entries = adj.entries()
        assert [e["operation"] for e in entries] == ["blurs"] and abs(entries[0]["params"]["radius"] - 38.4) < 1e-6
        plain, blurred = export("plain", []), export("blurred", entries)
        upper = detail(blurred, 0.05, 0.3) / detail(plain, 0.05, 0.3)
        lower = detail(blurred, 0.7, 0.95) / detail(plain, 0.7, 0.95)
        assert upper < 0.6 and lower > 0.9, (upper, lower)
        back = [e for e in json.loads(tool("get_history", imgid=imgid)["content"][0]["text"])
                if e["operation"] == "blurs" and e.get("multi_priority")]
        assert back and back[-1]["fields"]["radius"] == 38, back
        adj.commit(entries)
        adj.values["blurs.radius"] = 0
        assert adj.entries() == [{"operation": "blurs", "multi_priority": 1, "enabled": False}], adj.entries()
        p.stdin.close()
        p.wait(timeout=30)
    print("blur mask ok")


if __name__ == "__main__":
    main()
