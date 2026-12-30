#!/usr/bin/env python3
"""Engine test: folders nest in the list, rename on disk carries the ones below, delete uses the trash.

usage: test_folder_ops.py /path/to/lighthouse-engine some_image.jpg
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile


def main():
    binary, image = sys.argv[1], sys.argv[2]
    with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as tmp:
        trip = os.path.join(tmp, "Trip")
        day = os.path.join(trip, "Day 1")
        os.makedirs(day)
        shutil.copy(image, os.path.join(trip, "a.jpg"))
        shutil.copy(image, os.path.join(day, "b.jpg"))
        cfg = os.path.join(tmp, "cfg")
        # a trash of its own, so the test leaves nothing in the real one
        env = dict(os.environ, XDG_DATA_HOME=os.path.join(tmp, "data"))
        p = subprocess.Popen([binary, "--core", "--configdir", cfg, "--cachedir", cfg + "/cache"], env=env,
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
            return call("tools/call", {"name": tool_name, "arguments": args})

        def rolls():
            return {r["folder"]: r for r in json.loads(tool("list_film_rolls")["content"][0]["text"])}

        call("initialize")
        tool("import_images", folder=trip)
        tool("import_images", folder=day)
        listed = rolls()
        assert "depth" not in listed[trip] and listed[day]["depth"] == 1, listed

        top = listed[trip]["film_roll"]
        for bad in ("", "..", "a/b"):
            assert tool("rename_folder", film_roll=top, name=bad)["isError"], bad
        os.makedirs(os.path.join(tmp, "Taken"))
        assert tool("rename_folder", film_roll=top, name="Taken")["isError"]

        r = tool("rename_folder", film_roll=top, name="Iceland")
        assert not r["isError"], r
        new = os.path.join(tmp, "Iceland")
        assert os.path.isfile(os.path.join(new, "Day 1", "b.jpg")) and not os.path.exists(trip)
        listed = rolls()
        assert set(listed) == {new, os.path.join(new, "Day 1")}, listed
        imgs = json.loads(tool("list_images")["content"][0]["text"])
        assert all(not tool("preview", imgid=i["imgid"], width=64, height=64)["isError"] for i in imgs)

        # a file the library does not know about keeps the folder
        with open(os.path.join(new, "notes.txt"), "w") as f:
            f.write("keep me")
        r = tool("delete_folder", film_roll=listed[new]["film_roll"])
        assert not r["isError"], r
        assert os.path.exists(os.path.join(new, "notes.txt")) and not os.path.exists(os.path.join(new, "a.jpg")), r
        assert list(rolls()) == [os.path.join(new, "Day 1")]
        r = tool("delete_folder", film_roll=rolls()[os.path.join(new, "Day 1")]["film_roll"])
        assert not r["isError"] and not os.path.exists(os.path.join(new, "Day 1")), r
        assert rolls() == {}
        p.stdin.close()
        p.wait(timeout=30)
    print("folder ops ok")


if __name__ == "__main__":
    main()
