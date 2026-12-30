#!/usr/bin/env python3
"""Photos kept on this computer can still be edited and exported when their folder is away, with the same pixels.

usage: test_offline_copies.py /path/to/lighthouse-engine PHOTO.jpg
"""
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile


def main():
    with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as tmp:
        photos = os.path.join(tmp, "share")
        os.makedirs(photos)
        shutil.copy(sys.argv[2], os.path.join(photos, "a.jpg"))
        cfg = os.path.join(tmp, "cfg")

        def start():
            p = subprocess.Popen([sys.argv[1], "--core", "--configdir", cfg, "--cachedir", cfg + "/cache"],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            n = [0]

            def call(method, params=None):
                n[0] += 1
                p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": n[0], "method": method,
                                          "params": params or {}}) + "\n")
                p.stdin.flush()
                while True:
                    reply = json.loads(p.stdout.readline())
                    if reply.get("id") == n[0]:
                        return reply["result"]

            call("initialize")

            def stop():
                p.stdin.close()
                p.wait(timeout=60)
            return (lambda name, **args: call("tools/call", {"name": name, "arguments": args})), stop

        def data(r):
            assert not r["isError"], r
            return json.loads(r["content"][0]["text"])

        def picture(r):
            assert not r["isError"], r
            return base64.b64decode(next(c["data"] for c in r["content"] if c["type"] == "image"))

        tool, stop = start()
        tool("import_images", folder=photos)
        imgid = data(tool("list_images"))[0]["imgid"]
        edit = [{"operation": "exposure", "params": {"exposure": 0.7}}]
        here = picture(tool("preview", imgid=imgid, size=600, stack=edit))
        assert data(tool("offline_copies", imgids=[imgid])) == {"done": 1, "failed": 0}
        stop()

        os.rename(photos, photos + ".away")
        tool, stop = start()
        away = picture(tool("preview", imgid=imgid, size=600, stack=edit))
        assert away == here, "the same pixels without the original"
        assert not tool("render", input={"imgid": imgid}, width=64, height=64, stack=edit)["isError"], "edits are kept"
        assert data(tool("offline_copies", imgids=[imgid], keep=False)) == {"done": 0, "failed": 1}
        stop()

        os.rename(photos + ".away", photos)
        tool, stop = start()
        assert data(tool("offline_copies", imgids=[imgid], keep=False)) == {"done": 1, "failed": 0}
        assert os.path.getsize(os.path.join(photos, "a.jpg")) == os.path.getsize(sys.argv[2])
        history = tool("get_history", imgid=imgid)
        assert not history["isError"] and "exposure" in history["content"][0]["text"], "the edit is still there"
        stop()
    print("offline copies ok")


if __name__ == "__main__":
    main()
