#!/usr/bin/env python3
"""Golden-image test: fixed photos with fixed edits against stored references.

usage: golden.py ENGINE_BINARY            compare
       golden.py ENGINE_BINARY --update   rewrite the references

Each case renders a sample photo at 480 px with a recipe made of develop
sliders, and compares it to src/tests/golden/reference/<case>.png. A change
that alters what users see fails here instead of merging unseen. Output is
allowed to differ a little between machines (floating point, SIMD), so the
check is the mean absolute difference per channel and the worst pixel, not
equality. Needs only the standard library.
"""
import os
import shutil
import struct
import sys
import tempfile
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "clients", "linux"))
from lighthouse_gtk.develop import neutral_values, stack_for  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

SAMPLES = ["Peak_aerial", "Autumn_beech", "Lake_sunrise_mist"]
RECIPES = {
    "neutral": {},
    "tone": {"exposure.exposure": 0.6, "colorbalancergb.contrast": 25,
             "shadhi.shadows": 30},
    "color": {"channelmixerrgb.temperature": 5200, "colorbalancergb.vibrance": 40,
              "colorbalancergb.saturation_global": 15},
}
SIZE = 480
MEAN_LIMIT = 1.5      # of 255, averaged over every channel of every pixel
WORST_LIMIT = 40      # of 255, the single most different channel value


def decode_png(data):
    """(width, height, channels, bytes) of an 8-bit non-interlaced PNG."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG"
    pos, idat, w = 8, [], None
    while pos < len(data):
        n, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + n]
        pos += 12 + n
        if kind == b"IHDR":
            w, h, depth, ctype, _c, _f, interlace = struct.unpack(">IIBBBBB", body)
            assert depth == 8 and interlace == 0 and ctype in (2, 6), (depth, ctype, interlace)
        elif kind == b"IDAT":
            idat.append(body)
    ch = 3 if ctype == 2 else 4
    raw, stride = zlib.decompress(b"".join(idat)), w * ch
    out, prev = bytearray(), bytearray(stride)
    for y in range(h):
        f = raw[y * (stride + 1)]
        row = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = row[i - ch] if i >= ch else 0
            b = prev[i]
            c = prev[i - ch] if i >= ch else 0
            if f == 1:
                row[i] = (row[i] + a) & 255
            elif f == 2:
                row[i] = (row[i] + b) & 255
            elif f == 3:
                row[i] = (row[i] + (a + b) // 2) & 255
            elif f == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pred = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                row[i] = (row[i] + pred) & 255
        out += row
        prev = row
    return w, h, ch, bytes(out)


def difference(a, b):
    """(mean, worst) absolute channel difference between two decoded PNGs."""
    if a[:3] != b[:3]:
        return 255.0, 255
    total = worst = 0
    for x, y in zip(a[3], b[3]):
        d = x - y if x > y else y - x
        total += d
        if d > worst:
            worst = d
    return total / len(a[3]), worst


def main():
    binary = sys.argv[1]
    update = "--update" in sys.argv
    failures = []
    with tempfile.TemporaryDirectory() as tmp:
        photos = os.path.join(tmp, "p")
        os.makedirs(photos)
        for s in SAMPLES:
            shutil.copy(os.path.join(ROOT, "doc", "sample-photos", s + ".jpg"), photos)
        eng = Engine(os.path.join(tmp, "cfg"), binary)
        try:
            eng.call("import_images", folder=photos).result(180)
            ids = {os.path.basename(i["path"])[:-4]: i["imgid"]
                   for i in eng.call("list_images").result(30).json}
            for sample in SAMPLES:
                for name, recipe in RECIPES.items():
                    values = neutral_values()
                    values.update(recipe)
                    stack = stack_for(values, set())
                    # preview does not touch the history, so every case starts clean
                    res = eng.call("preview", imgid=ids[sample], size=SIZE,
                                   stack=stack).result(120)
                    assert not res.is_error, res.text
                    png = res.image_bytes
                    case = f"{sample}_{name}"
                    ref = os.path.join(HERE, "reference", case + ".png")
                    if update:
                        with open(ref, "wb") as f:
                            f.write(png)
                        print("wrote", case)
                        continue
                    mean, worst = difference(decode_png(png), decode_png(open(ref, "rb").read()))
                    ok = mean <= MEAN_LIMIT and worst <= WORST_LIMIT
                    print(f"{'ok  ' if ok else 'FAIL'} {case}: mean {mean:.2f}, worst {worst}")
                    if not ok:
                        failures.append(case)
                        with open(os.path.join(tmp, case + ".png"), "wb") as f:
                            f.write(png)
                        keep = os.environ.get("GOLDEN_FAILED_DIR")
                        if keep:
                            os.makedirs(keep, exist_ok=True)
                            shutil.copy(os.path.join(tmp, case + ".png"), keep)
        finally:
            eng.close()
    if failures:
        print("golden test FAILED:", ", ".join(failures))
        sys.exit(1)
    print("golden test ok" if not update else "references updated")


if __name__ == "__main__":
    main()
