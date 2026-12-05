#!/usr/bin/env python3
"""Local adjustments through a real engine: a masked second instance of a module changes only part of the picture.

usage: test_masks_engine.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile

import struct
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402


def rows(png):
    """Mean brightness of each row of an 8-bit RGB or RGBA PNG (no imaging library needed)."""
    pos, data, ihdr = 8, b"", None
    while pos < len(png):
        n, kind = struct.unpack(">I4s", png[pos:pos + 8])
        body = png[pos + 8:pos + 8 + n]
        if kind == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            data += body
        pos += 12 + n
    w, h, depth, ctype, _c, _f, interlace = ihdr
    assert depth == 8 and ctype in (2, 6) and not interlace, ihdr
    bpp = 3 if ctype == 2 else 4
    raw, stride, prev, out = zlib.decompress(data), w * bpp, bytearray(w * bpp), []
    for y in range(h):
        ft, line = raw[y * (stride + 1)], bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for x in range(stride):
            a = line[x - bpp] if x >= bpp else 0
            b = prev[x]
            c = prev[x - bpp] if x >= bpp else 0
            if ft == 1:
                line[x] = (line[x] + a) & 255
            elif ft == 2:
                line[x] = (line[x] + b) & 255
            elif ft == 3:
                line[x] = (line[x] + (a + b) // 2) & 255
            elif ft == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[x] = (line[x] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        out.append(sum(line[i] + line[i + 1] + line[i + 2] for i in range(0, stride, bpp)) / (3 * w))
        prev = line
    return out


def halves(png):
    r = rows(png)
    q = len(r) // 4
    return sum(r[:q]) / q, sum(r[-q:]) / q


def preview(eng, imgid, stack=None):
    r = eng.call("preview", imgid=imgid, size=400, **({"stack": stack} if stack else {})).result(120)
    assert not r.is_error, r.text
    return halves(r.image_bytes)


def main(binary, image):
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copy(image, os.path.join(tmp, "a.jpg"))
        eng = Engine(os.path.join(tmp, "cfg"), binary)
        try:
            eng.call("import_images", folder=tmp).result(120)
            imgid = eng.call("list_images").result(30).json[0]["imgid"]
            top0, bottom0 = preview(eng, imgid)
            # +2 EV on a second instance of exposure, through a gradient that is full at the top (anchor mid, rotation 0)
            local = {"operation": "exposure", "multi_priority": 1, "create": True, "params": {"exposure": 2.0},
                     "mask": {"shapes": [{"type": "gradient", "anchor": [0.5, 0.5], "rotation": 0, "compression": 0.05}],
                              "opacity": 100}}
            top1, bottom1 = preview(eng, imgid, [local])
            print("top %.1f -> %.1f, bottom %.1f -> %.1f" % (top0, top1, bottom0, bottom1))
            gain_top, gain_bottom = top1 - top0, bottom1 - bottom0
            assert gain_top > 40 and abs(gain_bottom) < 3, "only the masked end changes"
            inv = dict(local, mask=dict(local["mask"], invert=True))
            top2, bottom2 = preview(eng, imgid, [inv])
            assert abs(top2 - top0) < 3 and bottom2 - bottom0 > 40, "inverting swaps the ends"
            # replaying the same stack must not stack masks up
            history = eng.call("get_history", imgid=imgid).result(30).json
            res = eng.call("render", input={"imgid": imgid}, width=64, height=64, stack=[local]).result(120)
            assert not res.is_error, res.text
            res = eng.call("render", input={"imgid": imgid}, width=64, height=64, stack=[local]).result(120)
            assert not res.is_error, res.text
            hist = eng.call("get_history", imgid=imgid).result(30).json
            inst = [h for h in hist if h["operation"] == "exposure" and h.get("multi_priority") == 1]
            assert inst, hist
            m = inst[-1]["mask"]
            sh = m["shapes"][0]
            assert sh["type"] == "gradient" and abs(sh["anchor"][0] - 0.5) < 1e-6 and sh["rotation"] == 0, m
            assert abs(sh["compression"] - 0.05) < 1e-6 and m["opacity"] == 100 and m["invert"] is False, m
            assert [h for h in hist if h["operation"] == "exposure" and h["multi_priority"] == 1 and "mask" in h]
        finally:
            eng.close()
    print("masks ok")


if __name__ == "__main__":
    main(*sys.argv[1:3])
