#!/usr/bin/env python3
"""Videos: copied along with a card's photos, listed, and left out of the photo library.

usage: test_videos.py /path/to/lighthouse-engine [PHOTO.jpg]
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile


def main():
    sample = sys.argv[2:]
    with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as tmp:
        card, dest = os.path.join(tmp, "card", "DCIM"), os.path.join(tmp, "dest")
        os.makedirs(card)
        with open(os.path.join(card, "CLIP0001.MOV"), "wb") as f:
            f.write(b"not really a video")
        open(os.path.join(card, "._CLIP0001.MOV"), "wb").close()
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

        def data(tool_name, **args):
            r = call("tools/call", {"name": tool_name, "arguments": args})
            assert not r["isError"], r
            return json.loads(r["content"][0]["text"])

        call("initialize")
        # a card with only a video on it
        r = data("ingest_images", folder=os.path.dirname(card), recursive=True, destination=dest)
        assert r["videos"] == 1 and r["copied"] == 1, r
        listed = data("list_videos")
        assert [os.path.basename(v["path"]) for v in listed] == ["CLIP0001.mov"], listed
        assert data("list_images") == []
        if sample:
            shutil.copy(sample[0], card)
            r = data("ingest_images", folder=os.path.dirname(card), recursive=True, destination=dest, move=True)
            assert r["videos"] == 1 and r["copied"] == 1 and len(data("list_images")) == 1, r
            assert os.path.exists(os.path.join(card, "CLIP0001.MOV")), "a move leaves what was there already"
        videos = data("list_videos")
        assert len(videos) == 1 and videos[0]["size"] == 18, videos
        p.stdin.close()
        p.wait(timeout=60)
    print("videos ok")


if __name__ == "__main__":
    main()
