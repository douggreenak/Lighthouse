#!/usr/bin/env python3
"""A drawn mask lands where the client drew it, also on a cropped or rotated picture, and reads back the same.

usage: test_mask_frame.py ENGINE_BINARY   (needs ImageMagick's convert)
"""
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import local  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402


def bright_box(png):
    """x, y, width, height of the brightened area of a rendered picture."""
    out = subprocess.run(["convert", "png:-", "-colorspace", "gray", "-threshold", "55%", "-trim", "-format",
                          "%w %h %X %Y", "info:"], input=png, capture_output=True, check=True).stdout.decode()
    w, h, x, y = (int(v) for v in out.replace("+", " ").replace("-", " -").split())
    return x, y, w, h


def main(binary):
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["convert", "-size", "600x300", "xc:gray35", os.path.join(tmp, "a.jpg")], check=True)
        eng = Engine(os.path.join(tmp, "cfg"), binary)
        try:
            eng.call("import_images", folder=tmp).result(120)
            imgid = eng.call("list_images").result(30).json[0]["imgid"]
            for name, geo, w, h in (
                    ("cropped", [{"operation": "crop", "params": {"cx": 0.5, "cy": 0, "cw": 1, "ch": 1}}], 300, 300),
                    ("rotated", [{"operation": "crop", "params": {"cx": 0, "cy": 0, "cw": 1, "ch": 1}},
                      {"operation": "flip", "params": {"orientation": 5}}], 300, 600)):
                a = local.new_adjustment([], "ellipse")
                a.values["exposure.exposure"] = 2.0
                a.shape.update(center=[0.5, 0.3], radius=[0.2, 0.08], rotation=90.0, border=0.02)
                r = eng.call("render", input={"imgid": imgid}, width=w, height=h, stack=geo + local.stack([a])).result(120)
                x, y, bw, bh = bright_box(r.image_bytes)
                # the ellipse is centered 0.5 across and 0.3 down the picture shown, 0.4 of its short side tall
                assert abs(x + bw / 2 - 0.5 * w) < 4 and abs(y + bh / 2 - 0.3 * h) < 4, (name, x, y, bw, bh)
                assert abs(bh - 0.4 * 300) < 6 and abs(bw - 0.16 * 300) < 6, (name, bw, bh)
                back = local.from_history(eng.call("get_history", imgid=imgid).result(30).json)
                s = back[0].shape
                assert abs(s["center"][0] - 0.5) < 1e-3 and abs(s["center"][1] - 0.3) < 1e-3, (name, s)
                assert abs(s["radius"][0] - 0.2) < 1e-3 and abs(s["radius"][1] - 0.08) < 1e-3, (name, s)
            print("mask frame ok")
        finally:
            eng.close()


if __name__ == "__main__":
    main(sys.argv[1])
