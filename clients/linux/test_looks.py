#!/usr/bin/env python3
"""The built-in looks: they are there in a new library, listed first, and applying one moves the sliders it says.

usage: test_looks.py /path/to/lighthouse-engine some_image.jpg
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.presets import parse_list, sections  # noqa: E402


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
            return json.loads(r["content"][0]["text"])

        call("initialize")
        tool("import_images", folder=photos)
        imgid = tool("list_images")[0]["imgid"]
        found = sections(parse_list(tool("list_styles", limit=2000)["styles"]))
        assert found[0][0] == "Looks", [h for h, _ in found]
        looks = {p.title: p for p in found[0][1]}
        assert len(looks) == 8 and "Vivid" in looks and "Black and white" in looks, list(looks)

        def state():
            last = {}
            for e in tool("get_history", imgid=imgid):
                last[e["operation"]] = e
            return last

        call("tools/call", {"name": "apply_style", "arguments": {"name": looks["Black and white"].name, "imgids": [imgid]}})
        fields = state()["colorbalancergb"]["fields"]
        assert abs(fields["saturation_global"] + 1.0) < 1e-4, fields
        call("tools/call", {"name": "apply_style", "arguments": {"name": looks["Vivid"].name, "imgids": [imgid]}})
        fields = state()["colorbalancergb"]["fields"]
        assert abs(fields["vibrance"] - 0.3) < 1e-4 and fields["saturation_global"] == 0, fields
        p.stdin.close()
        p.wait(timeout=30)
    print("looks ok")


if __name__ == "__main__":
    main()
