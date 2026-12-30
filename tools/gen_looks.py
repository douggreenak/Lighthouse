#!/usr/bin/env python3
"""Write the built-in looks as data/styles/lighthouse_look_*.dtstyle, using an engine to encode the settings.

usage: gen_looks.py /path/to/lighthouse-engine any_photo.jpg

A look only moves sliders the editor shows, so the Amount slider blends it and what it did can be seen and changed.
Run again after a module in it changes its parameters.
"""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from xml.sax.saxutils import escape

# name -> {module: settings}, in the module's own units (a slider at 30 is 0.3)
LOOKS = {
    "vivid": {"colorbalancergb": {"vibrance": 0.3, "contrast": 0.1}},
    "landscape": {"colorbalancergb": {"vibrance": 0.25, "contrast": 0.12}, "contrastntexture": {"gain_coarse": 0.2}},
    "portrait": {"colorbalancergb": {"vibrance": 0.08, "contrast": -0.06}, "contrastntexture": {"gain_coarse": -0.15}},
    "soft": {"colorbalancergb": {"contrast": -0.15}, "contrastntexture": {"gain_coarse": -0.25}},
    "punchy": {"colorbalancergb": {"vibrance": 0.1, "contrast": 0.22}, "contrastntexture": {"gain_coarse": 0.3}},
    "muted": {"colorbalancergb": {"saturation_global": -0.35, "contrast": -0.05}},
    "black and white": {"colorbalancergb": {"saturation_global": -1.0, "contrast": 0.1}},
    "black and white, strong": {"colorbalancergb": {"saturation_global": -1.0, "contrast": 0.3},
                                "contrastntexture": {"gain_coarse": 0.25}},
}


def main():
    binary, image = sys.argv[1], sys.argv[2]
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "styles")
    with tempfile.TemporaryDirectory() as tmp:
        photos = os.path.join(tmp, "photos")
        os.makedirs(photos)
        for i in range(len(LOOKS)):     # a fresh photo per look, so nothing carries over
            shutil.copy(image, os.path.join(photos, "%02d.jpg" % i))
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
        images = json.loads(tool("list_images")["content"][0]["text"])
        for (name, look), img in zip(LOOKS.items(), sorted(images, key=lambda i: i["imgid"])):
            tool("render", input={"imgid": img["imgid"]}, width=64, height=64,
                 stack=[{"operation": op, "params": ps} for op, ps in look.items()])
            tool("save_style", name="gen " + name, imgid=img["imgid"])
        p.stdin.close()
        p.wait(timeout=60)

        db = sqlite3.connect(os.path.join(cfg, "data.db"))
        for name, look in LOOKS.items():
            rows = db.execute(
                "SELECT i.module, i.operation, hex(i.op_params), i.enabled, hex(i.blendop_params), i.blendop_version"
                " FROM style_items i JOIN styles s ON s.id = i.styleid WHERE s.name = ? ORDER BY i.num",
                ("gen " + name,)).fetchall()
            rows = [r for r in rows if r[1] in look]
            assert len(rows) == len(look), (name, rows)
            xml = ['<?xml version="1.0" encoding="UTF-8"?>', '<darktable_style version="1.0">',
                   "<info><name>%s</name><description></description></info>"
                   % escape("_l10n_darktable|_l10n_looks|_l10n_" + name), "<style>"]
            for num, (module, op, params, enabled, blend, blend_version) in enumerate(rows):
                xml.append("<plugin><num>%d</num><module>%d</module><operation>%s</operation>"
                           "<op_params>%s</op_params><enabled>%d</enabled><blendop_params>%s</blendop_params>"
                           "<blendop_version>%d</blendop_version><multi_priority>0</multi_priority>"
                           "<multi_name></multi_name></plugin>"
                           % (num, module, op, params.lower(), enabled, blend.lower(), blend_version))
            xml.append("</style>\n</darktable_style>\n")
            file = "lighthouse_look_%s.dtstyle" % name.replace(",", "").replace(" ", "_")
            with open(os.path.join(out, file), "w") as f:
                f.write("\n".join(xml))
            print(file)


if __name__ == "__main__":
    main()
