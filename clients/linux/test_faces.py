#!/usr/bin/env python3
"""People: faces are found and grouped by person, and a name becomes a keyword. Needs an engine with AI support, the
face models (downloaded when DOWNLOAD=1) and a folder of portraits in FACES: Apollo_11_Crew.jpg,
Neil_Armstrong_pose.jpg and Buzz_Aldrin.jpg (NASA, public domain, from Wikimedia Commons). Skipped otherwise.

usage: test_faces.py /path/to/lighthouse-engine
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile


def main():
    binary = sys.argv[1]
    source = os.environ.get("FACES", "")
    if not os.path.isdir(source):
        print("faces skipped: no FACES folder")
        return
    with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as tmp:
        photos = os.path.join(tmp, "photos")
        shutil.copytree(source, photos)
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
            return r

        def data(tool_name, **args):
            r = tool(tool_name, **args)
            assert not r["isError"], r
            return json.loads(r["content"][0]["text"])

        call("initialize")
        r = tool("faces", action="status")
        ready = not r["isError"] and json.loads(r["content"][0]["text"])["ready"]
        if not ready:
            if r["isError"] or os.environ.get("DOWNLOAD") != "1":
                print("faces skipped: no AI support or no models")
                p.kill()
                return
            data("faces", action="download")
        tool("import_images", folder=photos)
        images = {os.path.basename(i.get("path") or i.get("file") or ""): i["imgid"] for i in data("list_images")}
        ids = sorted(images.values())
        found = data("faces", action="scan", imgids=ids)
        assert found == {"found": 5, "failed": 0}, found
        assert data("faces", action="scan", imgids=ids)["found"] == 0, "each photo is looked at once"
        groups = data("faces", action="groups")
        sizes = sorted(len(g["faces"]) for g in groups)
        assert sizes == [1, 2, 2], [(len(g["faces"]), [f["imgid"] for f in g["faces"]]) for g in groups]
        assert all(g["faces"][0]["thumb"].startswith("iVBOR") and g["name"] == "" for g in groups)
        first = groups[0]
        assert data("faces", action="name", faces=[f["face"] for f in first["faces"]], name="First Person") == {"changed": 2}
        tagged = data("list_images", tag="people|First Person")
        assert sorted(i["imgid"] for i in tagged) == sorted(f["imgid"] for f in first["faces"]), tagged
        again = data("faces", action="groups")
        assert again[0]["name"] == "First Person" and len(again[0]["faces"]) == 2, again[0]["name"]
        data("faces", action="name", faces=[f["face"] for f in first["faces"]], name="")
        assert data("list_images", tag="people|First Person") == [], "taking the name away takes the keyword"
        p.stdin.close()
        p.wait(timeout=60)
    print("faces ok")


if __name__ == "__main__":
    main()
