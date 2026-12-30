#!/usr/bin/env python3
"""Engine test: automatic perspective makes converging lines parallel, leaves no empty corners, and works on a
picture stored sideways.

usage: test_auto_perspective.py /path/to/lighthouse-engine
"""
import base64
import json
import os
import subprocess
import sys
import tempfile

import struct

import cairo
import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, GLib  # noqa: E402

W, H = 1200, 900
SPREAD = 0.16       # how far the outer lines lean in, as a part of the width


def save_facade(path, sideways=False):
    """A wall seen from below: the verticals lean toward each other at the top. `sideways` stores it on its side with
    the EXIF orientation that turns it back."""
    w, h = (H, W) if sideways else (W, H)
    surf = cairo.ImageSurface(cairo.FORMAT_RGB24, w, h)
    d = cairo.Context(surf)
    if sideways:        # a quarter turn against the clock
        d.translate(0, W)
        d.rotate(-3.141592653589793 / 2)
    d.set_source_rgb(0.8, 0.78, 0.75)
    d.paint()
    d.set_source_rgb(0.12, 0.12, 0.16)
    d.set_line_width(9)
    for k in range(9):
        bottom = 80 + k * (W - 160) / 8
        d.move_to(bottom, H)
        d.line_to(bottom + (W / 2 - bottom) * 2 * SPREAD, 0)
        d.stroke()
    d.set_source_rgb(0.27, 0.24, 0.24)
    d.set_line_width(5)
    for y in range(90, H, 130):
        d.move_to(0, y)
        d.line_to(W, y)
        d.stroke()
    surf.flush()
    data = bytes(surf.get_data())
    rgb = bytearray(w * h * 3)
    rgb[0::3], rgb[1::3], rgb[2::3] = data[2::4], data[1::4], data[0::4]
    pix = GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(bytes(rgb)), GdkPixbuf.Colorspace.RGB, False, 8, w, h, w * 3)
    ok, jpeg = pix.save_to_bufferv("jpeg", ["quality"], ["95"])
    assert ok
    if sideways:        # an EXIF block saying "turn a quarter clockwise" (orientation 6)
        tiff = b"MM\x00*" + struct.pack(">IH", 8, 1) + struct.pack(">HHIHH", 0x0112, 3, 1, 6, 0) + struct.pack(">I", 0)
        app1 = b"Exif\x00\x00" + tiff
        jpeg = jpeg[:2] + b"\xff\xe1" + struct.pack(">H", len(app1) + 2) + app1 + jpeg[2:]
    with open(path, "wb") as f:
        f.write(jpeg)


def gray(picture):
    """(rows of brightness, width, height) of an encoded picture."""
    loader = GdkPixbuf.PixbufLoader()
    loader.write(picture)
    loader.close()
    pix = loader.get_pixbuf()
    w, h, n, stride, data = pix.get_width(), pix.get_height(), pix.get_n_channels(), pix.get_rowstride(), pix.get_pixels()
    return [[data[y * stride + x * n + 1] for x in range(w)] for y in range(h)], w, h


def slope(pts):
    n = len(pts)
    my, mx = sum(y for y, _ in pts) / n, sum(x for _, x in pts) / n
    return sum((y - my) * (x - mx) for y, x in pts) / sum((y - my) ** 2 for y, _ in pts)


def lean(picture):
    """The difference in slant between a dark line near the left and one near the right, in pixels per row."""
    g, w, h = gray(picture)
    slopes = []
    for start in (0.18, 0.82):
        x, pts = None, []
        for i in range(60):
            y = int(h * (0.08 + 0.84 * i / 59))
            if sum(g[y]) / w < 130:                  # a horizontal line
                continue
            runs = []
            for c in range(w):
                if g[y][c] < 110:
                    if runs and c - runs[-1][-1] <= 2:
                        runs[-1].append(c)
                    else:
                        runs.append([c])
            if not runs:
                continue
            want = x if x is not None else start * w
            x = min((sum(r) / len(r) for r in runs), key=lambda m: abs(m - want))
            pts.append((y, x))
        slopes.append(slope(pts))
    return slopes[0] - slopes[1]


def main():
    binary = sys.argv[1]
    with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as tmp:
        photos = os.path.join(tmp, "photos")
        os.makedirs(photos)
        save_facade(os.path.join(photos, "upright.jpg"))
        save_facade(os.path.join(photos, "sideways.jpg"), sideways=True)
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

        def picture(imgid, stack):
            r = tool("preview", imgid=imgid, width=800, height=800, stack=stack)
            return base64.b64decode(r["content"][0]["data"])

        call("initialize")
        tool("import_images", folder=photos)
        images = json.loads(tool("list_images")["content"][0]["text"])
        for img in sorted(images, key=lambda i: i.get("filename", i.get("name", ""))):
            before = picture(img["imgid"], [])
            r = json.loads(tool("auto_perspective", imgid=img["imgid"])["content"][0]["text"])
            assert r["found"], (img.get("filename", img.get("name", img["imgid"])), r)
            # vertical means vertical as shown, whichever way the file is stored
            assert r["lensshift_v"] > 0.2 and abs(r["lensshift_h"]) < 0.05, r
            stack = [{"operation": "ashift", "params": {k: r[k] for k in ("rotation", "lensshift_v", "lensshift_h")}}]
            after = picture(img["imgid"], stack)
            out, w, h = gray(after)
            print(img.get("filename", img.get("name", img["imgid"])), r, "lean %.3f -> %.3f" % (lean(before), lean(after)), (w, h))
            assert abs(lean(before)) > 0.15, lean(before)
            assert abs(lean(after)) < 0.04, (img.get("filename", img.get("name", img["imgid"])), lean(after))
            for x0, y0 in ((0, 0), (w - 6, 0), (0, h - 6), (w - 6, h - 6)):
                corner = sum(out[y][x] for y in range(y0, y0 + 6) for x in range(x0, x0 + 6)) / 36
                assert corner > 25, (img.get("filename", img.get("name", img["imgid"])), "empty corner", x0, y0, corner)
            assert w > h, "shown the right way up"
        # and a sideways photo reports back what was sent: the same names in and out
        img = max(images, key=lambda i: i["imgid"])
        for i in images:
            tool("render", input={"imgid": i["imgid"]}, width=64, height=64,
                 stack=[{"operation": "ashift", "params": {"lensshift_v": 0.3}}])
            fields = [e for e in json.loads(tool("get_history", imgid=i["imgid"])["content"][0]["text"])
                      if e["operation"] == "ashift"][-1]["fields"]
            assert abs(fields["lensshift_v"] - 0.3) < 1e-4 and fields["lensshift_h"] == 0, fields
        p.stdin.close()
        p.wait(timeout=30)
    print("auto perspective ok")


if __name__ == "__main__":
    main()
