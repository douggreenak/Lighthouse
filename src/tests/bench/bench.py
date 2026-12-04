#!/usr/bin/env python3
"""Guard the engine's speed: fail when preview latency or import throughput regresses.

usage: bench.py ENGINE_BINARY PHOTO_DIR [--preview-limit S] [--import-limit S]

The limits are generous (CI machines are slow and shared); they catch a change that makes
the engine several times slower, not a few percent. Measured on a desktop: a 512 px preview
takes 0.15 s and importing the 12 sample photos well under a second.
"""
import argparse
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("engine")
    ap.add_argument("photos")
    ap.add_argument("--preview-limit", type=float, default=1.0, help="median seconds for a 512 px preview")
    ap.add_argument("--import-limit", type=float, default=15.0, help="seconds to import the folder")
    a = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        photos = os.path.join(tmp, "photos")
        shutil.copytree(a.photos, photos)       # the engine writes sidecars; never touch the originals
        cfg = os.path.join(tmp, "cfg")
        p = subprocess.Popen([a.engine, "--core", "--configdir", cfg, "--cachedir", cfg + "/cache",
                              "--disable-opencl"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, text=True)
        n = [0]

        def call(method, params):
            n[0] += 1
            p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": n[0], "method": method, "params": params}) + "\n")
            p.stdin.flush()
            return json.loads(p.stdout.readline())

        def tool(name, **args):
            r = call("tools/call", {"name": name, "arguments": args})["result"]
            assert not r.get("isError"), r
            return r["content"][0]

        try:
            call("initialize", {})
            t = time.time()
            tool("import_images", folder=photos)
            imported = time.time() - t
            images = json.loads(tool("list_images")["text"])
            img = images[0]["imgid"]
            stack = [{"operation": "exposure", "params": {"exposure": 0.3}}]
            tool("preview", imgid=img, size=512, stack=stack)           # warm up
            times = []
            for k in range(7):
                stack[0]["params"]["exposure"] = 0.3 + 0.01 * k
                t = time.time()
                tool("preview", imgid=img, size=512, stack=stack)
                times.append(time.time() - t)
        finally:
            p.stdin.close()
            p.wait(30)
    median = statistics.median(times)
    print("import %d photos: %.2f s (limit %.0f)" % (len(images), imported, a.import_limit))
    print("preview 512 px:   median %.3f s (limit %.2f)" % (median, a.preview_limit))
    bad = []
    if imported > a.import_limit:
        bad.append("import is too slow")
    if median > a.preview_limit:
        bad.append("preview is too slow")
    if bad:
        print("FAIL: " + ", ".join(bad))
        sys.exit(1)
    print("bench ok")


if __name__ == "__main__":
    main()
