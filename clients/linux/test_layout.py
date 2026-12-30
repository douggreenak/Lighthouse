#!/usr/bin/env python3
"""Print layouts and web galleries: a PDF with the right number of pages, a page that shows every photo.

usage: test_layout.py /path/to/lighthouse-engine PHOTO.jpg
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile


def main():
    with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as tmp:
        photos = os.path.join(tmp, "photos")
        os.makedirs(photos)
        for name in ("a&b.jpg", "two.jpg", "three.jpg"):
            shutil.copy(sys.argv[2], os.path.join(photos, name))
        cfg = os.path.join(tmp, "cfg")
        p = subprocess.Popen([sys.argv[1], "--core", "--configdir", cfg, "--cachedir", cfg + "/cache"],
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

        def tool(name, **args):
            return call("tools/call", {"name": name, "arguments": args})

        def data(name, **args):
            r = tool(name, **args)
            assert not r["isError"], r
            return json.loads(r["content"][0]["text"])

        call("initialize")
        tool("import_images", folder=photos)
        ids = [i["imgid"] for i in data("list_images")]
        assert len(ids) == 3
        out = os.path.join(tmp, "out.pdf")
        for layout, pages in (("full", 3), ("two", 2), ("four", 1), ("contact", 1), ("package", 3)):
            assert data("make_pages", imgids=ids, path=out, layout=layout, captions=True) == {"pages": pages}, layout
            with open(out, "rb") as f:
                pdf = f.read()
            assert pdf.startswith(b"%PDF") and b"DCTDecode" in pdf, layout
        if os.environ.get("KEEP"):
            data("make_pages", imgids=ids, path=os.environ["KEEP"], layout="four", captions=True)
        assert tool("make_pages", imgids=ids, path="relative.pdf")["isError"]
        site = os.path.join(tmp, "site")
        assert data("make_gallery", imgids=ids, folder=site, title="<Trip>", captions=True) == {"photos": 3}
        with open(os.path.join(site, "index.html"), encoding="utf-8") as f:
            page = f.read()
        assert "&lt;Trip&gt;" in page and "a&amp;b.jpg" in page and page.count("<figure>") == 3
        for sub in ("photos", "thumbs"):
            assert sorted(os.listdir(os.path.join(site, sub))) == ["0001.jpg", "0002.jpg", "0003.jpg"]
        assert data("make_gallery", imgids=ids[:1], folder=site) == {"photos": 1}, "its own folder can be written again"
        other = os.path.join(tmp, "other")
        os.makedirs(other)
        with open(os.path.join(other, "index.html"), "w") as f:
            f.write("mine")
        assert tool("make_gallery", imgids=ids, folder=other)["isError"]
        p.stdin.close()
        p.wait(timeout=60)
    print("layout ok")


if __name__ == "__main__":
    main()
