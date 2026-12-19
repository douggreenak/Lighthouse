"""The engine refuses files that are not pictures, and clamps absurd image sizes.
usage: test_import_guard.py ENGINE IMAGE.jpg"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

engine, image = sys.argv[1:3]
with tempfile.TemporaryDirectory() as tmp:
    photos = os.path.join(tmp, "photos")
    os.makedirs(photos)
    shutil.copy(image, os.path.join(photos, "good.jpg"))
    open(os.path.join(photos, "notes.jpg"), "w").write("this is text, not a JPEG")
    open(os.path.join(photos, "empty.png"), "w").close()
    open(os.path.join(photos, "fake.tif"), "wb").write(b"not a tiff at all")
    p = subprocess.Popen([engine, "--core", "--configdir", tmp + "/cfg", "--cachedir", tmp + "/cfg/cache", "--disable-opencl"],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    n = [0]

    def call(method, params):
        n[0] += 1
        p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": n[0], "method": method, "params": params}) + "\n")
        p.stdin.flush()
        return json.loads(p.stdout.readline())

    call("initialize", {"capabilities": {}})

    def tool(name, **args):
        r = call("tools/call", {"name": name, "arguments": args})["result"]
        return r, "".join(c.get("text", "") for c in r["content"] if c["type"] == "text")

    _, text = tool("import_images", folder=photos)
    res = json.loads(text)
    by = {os.path.basename(i["path"]): i["status"] for i in res["images"]}
    assert by["good.jpg"] == "imported", by
    assert by["notes.jpg"] == "failed" and by["empty.png"] == "failed" and by["fake.tif"] == "failed", by
    _, text = tool("list_images")
    imgs = json.loads(text)
    assert len(imgs) == 1, "only the real picture belongs in the library: %s" % imgs
    r, _ = tool("thumbnail", imgid=imgs[0]["imgid"], size=-5)
    assert not r.get("isError"), "a negative size should be clamped, not fail"
    p.stdin.close()
    assert p.wait(timeout=60) == 0
print("import guard test ok")
