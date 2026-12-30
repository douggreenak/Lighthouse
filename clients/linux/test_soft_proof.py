#!/usr/bin/env python3
"""Engine test: soft proofing changes the preview the way the profile says, warns about colors it cannot make, and
leaves the normal preview alone.

usage: test_soft_proof.py /path/to/lighthouse-engine some_image.jpg
"""
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile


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
            return call("tools/call", {"name": tool_name, "arguments": args})

        call("initialize")
        tool("import_images", folder=photos)
        imgid = json.loads(tool("list_images")["content"][0]["text"])[0]["imgid"]
        profiles = json.loads(tool("list_proof_profiles")["content"][0]["text"])
        assert [x["path"] for x in profiles[:2]] == ["srgb", "adobergb"], profiles[:2]

        def shot(**proof):
            r = tool("preview", imgid=imgid, size=300, **({"proof": proof} if proof else {}))
            assert not r["isError"], r
            return base64.b64decode(r["content"][0]["data"])

        plain = shot()
        assert shot(profile="adobergb") != b"", "a wider space proofs too"
        paper = next((x["path"] for x in profiles if "newsprint" in x["path"].lower()), None)
        if paper:       # newsprint is as small a gamut as they come
            proofed, warned = shot(profile=paper), shot(profile=paper, warn=True)
            assert proofed != plain and warned != proofed
            assert shot(profile=paper, intent="relative") != proofed
        else:
            print("no newsprint profile installed: the printer part is skipped")
        assert shot() == plain, "proofing changes nothing"
        r = tool("preview", imgid=imgid, size=300, proof={"profile": os.path.join(tmp, "nothing.icc")})
        assert r["isError"] and "profile" in r["content"][0]["text"], r
        assert shot() == plain
        p.stdin.close()
        p.wait(timeout=30)
    print("soft proof ok: %d profiles" % len(profiles))


if __name__ == "__main__":
    main()
