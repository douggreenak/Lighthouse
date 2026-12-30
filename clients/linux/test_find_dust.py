#!/usr/bin/env python3
"""Engine test: dust on a smooth sky is found where it is, texture and lines are left alone, and healing with what
comes back removes it.

usage: test_find_dust.py /path/to/lighthouse-engine
"""
import base64
import json
import math
import os
import random
import subprocess
import sys
import tempfile

import cairo
import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf  # noqa: E402

W, H = 1800, 1200
DUST = [(300, 200, 7), (900, 320, 10), (1500, 150, 5), (600, 500, 14)]


def save_sky(path):
    """A graded sky with grain and four specks over a busy ground, and one wire across it."""
    surf = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H)
    d = cairo.Context(surf)
    sky = cairo.LinearGradient(0, 0, 0, 800)
    sky.add_color_stop_rgb(0, 0.35, 0.5, 0.8)
    sky.add_color_stop_rgb(1, 0.72, 0.8, 0.92)
    d.set_source(sky)
    d.paint()
    random.seed(3)
    for _ in range(9000):
        x, y = random.uniform(0, W), random.uniform(820, H)
        v = random.random()
        d.set_source_rgb(v * 0.6, v * 0.5, v * 0.3)
        d.arc(x, y, random.uniform(3, 12), 0, 2 * math.pi)
        d.fill()
    for x, y, r in DUST:
        blot = cairo.RadialGradient(x, y, 0, x, y, r * 1.5)
        blot.add_color_stop_rgba(0, 0.1, 0.1, 0.15, 0.5)
        blot.add_color_stop_rgba(0.6, 0.1, 0.1, 0.15, 0.4)
        blot.add_color_stop_rgba(1, 0.1, 0.1, 0.15, 0)
        d.set_source(blot)
        d.arc(x, y, r * 1.5, 0, 2 * math.pi)
        d.fill()
    d.set_source_rgb(0.1, 0.1, 0.1)
    d.set_line_width(4)
    d.move_to(0, 640)
    d.line_to(W, 700)
    d.stroke()
    surf.write_to_png(path)


def pixels(picture):
    loader = GdkPixbuf.PixbufLoader()
    loader.write(picture)
    loader.close()
    return loader.get_pixbuf()


def depth(pix, x, y, r):
    """How much darker the middle of a speck's place is than a ring around it."""
    def gray(px, py):
        i = int(py) * pix.get_rowstride() + int(px) * pix.get_n_channels()
        return pix.get_pixels()[i + 1]
    k = pix.get_width() / W
    ring = [gray((x + 3 * r * math.cos(a / 8)) * k, (y + 3 * r * math.sin(a / 8)) * k) for a in range(50)]
    return sum(ring) / len(ring) - gray(x * k, y * k)


def main():
    binary = sys.argv[1]
    with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as tmp:
        photos = os.path.join(tmp, "photos")
        os.makedirs(photos)
        save_sky(os.path.join(photos, "sky.png"))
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
        spots = json.loads(tool("find_dust", imgid=imgid)["content"][0]["text"])
        where = [(s["target"][0] * W, s["target"][1] * H) for s in spots]
        print("found", [(round(x), round(y)) for x, y in where])
        for x, y, r in DUST:
            assert any(math.hypot(x - a, y - b) < r for a, b in where), ("missed", x, y)
        assert len(spots) == len(DUST), "nothing else is taken for dust"

        def shot(stack):
            r = tool("preview", imgid=imgid, size=1800, stack=stack)
            return pixels(base64.b64decode(r["content"][0]["data"]))

        stack = [{"operation": "retouch", "spots": [dict(s, algo="heal", feather=0.005) for s in spots]}]
        before, after = shot([]), shot(stack)
        for x, y, r in DUST:
            was, now = depth(before, x, y, r), depth(after, x, y, r)
            assert was > 15 and abs(now) < was / 3, (x, y, was, now)
        assert json.loads(tool("find_dust", imgid=imgid, stack=stack)["content"][0]["text"]) == [], "none left"
        p.stdin.close()
        p.wait(timeout=30)
    print("find dust ok")


if __name__ == "__main__":
    main()
