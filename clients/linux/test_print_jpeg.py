"""JPEGs made for print (CMYK, plain and as Adobe's programs store them) open in the right colors, in the grid, the
viewer and an export.
Usage: test_print_jpeg.py ENGINE [IMAGE]"""
import os, shutil, struct, sys, tempfile
import tmpclean  # noqa: F401
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cv2, numpy as np
from lighthouse_gtk.engine import Engine


def cmyk_jpeg(ink, adobe):
    """A minimal baseline JPEG of one flat color in four components: only DC coefficients are coded."""
    v = [255 - x if adobe else x for x in ink]
    seg = lambda m, d: struct.pack(">BBH", 0xff, m, len(d) + 2) + d
    out = b"\xff\xd8"
    if adobe:
        out += seg(0xee, b"Adobe" + struct.pack(">HHHB", 100, 0, 0, 0))
    out += seg(0xdb, b"\0" + b"\1" * 64)
    n = 16                                              # blocks each way
    out += seg(0xc0, struct.pack(">BHHB", 8, n * 8, n * 8, 4) + b"".join(bytes([i + 1, 0x11, 0]) for i in range(4)))
    # one DC table with 12 codes of 4 bits, for the sizes 0 to 11; one AC table whose single code ends a block
    out += seg(0xc4, b"\0" + bytes([0, 0, 0, 12] + [0] * 12) + bytes(range(12)))
    out += seg(0xc4, b"\x10" + bytes([1] + [0] * 15) + b"\0")
    out += seg(0xda, b"\4" + b"".join(bytes([i + 1, 0]) for i in range(4)) + b"\0\x3f\0")
    bits = ""
    for b in range(n * n):
        for c in range(4):
            dc = (v[c] - 128) * 8 if b == 0 else 0      # later blocks code no difference
            size = abs(dc).bit_length()
            bits += format(size, "04b") + (format(dc if dc > 0 else dc + (1 << size) - 1, "0%db" % size) if size else "") + "0"
    bits += "1" * (-len(bits) % 8)
    return out + bytes(int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)).replace(b"\xff", b"\xff\0") + b"\xff\xd9"


t = tempfile.mkdtemp()
cases = {"adobe_red.jpg": ((0, 255, 255, 0), True, "r"), "plain_green.jpeg": ((255, 0, 255, 0), False, "g"),
         "adobe_blue.jpeg": ((255, 255, 0, 0), True, "b"), "plain_dark.jpg": ((0, 0, 0, 230), False, "k")}
for name, (ink, adobe, _c) in cases.items():
    with open(os.path.join(t, name), "wb") as f:
        f.write(cmyk_jpeg(ink, adobe))
e = Engine(t + "/cfg", sys.argv[1])
e.call("import_images", folder=t).result(60)
ids = {os.path.basename(i.get("path") or i.get("filename")): i["imgid"] for i in e.call("list_images").result().json}
assert set(ids) == set(cases), ids
os.mkdir(t + "/out")


def check(name, px, where):
    b, g, r = (float(v) for v in px[..., :3].reshape(-1, 3).mean(0))
    want = cases[name][2]
    ok = {"r": r > 150 and r > 2 * max(g, b), "g": g > 100 and g > 1.5 * max(r, b), "b": b > 100 and b > 1.5 * max(r, g),
          "k": max(r, g, b) < 60}[want]
    assert ok, "%s in %s: r %.0f g %.0f b %.0f" % (name, where, r, g, b)


for name, i in ids.items():
    for tool, args in (("thumbnail", {"size": 256}), ("preview", {"size": 512, "stack": []})):
        res = e.call(tool, imgid=i, **args).result(60)
        assert not res.is_error, (name, tool, res.text)
        check(name, cv2.imdecode(np.frombuffer(res.image_bytes, np.uint8), 1), tool)
    res = e.call("source_thumbnail", path=os.path.join(t, name), size=128).result(60)
    assert not res.is_error, (name, res.text)
    check(name, cv2.imdecode(np.frombuffer(res.image_bytes, np.uint8), 1), "import page")
res = e.call("export_images", imgids=list(ids.values()), out_dir=t + "/out", format="jpeg").result(120)
assert not res.is_error, res.text
made = sorted(os.listdir(t + "/out"))
assert len(made) == len(cases), made
for name in cases:
    f = [m for m in made if m.startswith(name.split(".")[0])]
    check(name, cv2.imread(os.path.join(t, "out", f[0])), "export")
e.close()
shutil.rmtree(t, ignore_errors=True)
print("print jpeg ok")
