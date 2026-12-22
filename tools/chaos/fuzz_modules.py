#!/usr/bin/env python3
"""Render every processing module with damaged parameters: each module's default blob with bytes flipped, floats made NaN,
infinite or enormous, zeroed, filled with 0xFF, cut short or made longer. Edits come from the library, from sidecar files and
from older versions, so a module meets parameters nobody intended; it may refuse them or draw something odd, but it must not
take the engine down.

usage: fuzz_modules.py ENGINE_BINARY IMAGE [--seed N] [--per-module N] [--only op,op] [--report FILE]
"""
import argparse
import os
import random
import shutil
import struct
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fuzz_engine as F  # noqa: E402

SPECIAL_FLOATS = [float("nan"), float("inf"), float("-inf"), 3.4e38, -3.4e38, 1e-45, -0.0, 0.0, 1.0, -1.0, 1e10, 65536.0, 0.5]


def mutations(blob, rnd, n):
    out = [("zeros", b"\x00" * len(blob)), ("ff", b"\xff" * len(blob)), ("empty", b""), ("one byte", blob[:1]),
           ("cut", blob[:max(1, len(blob) // 2)]), ("longer", blob + os.urandom(64)), ("doubled", blob + blob)]
    for k in range(n):
        b = bytearray(blob)
        kind = rnd.choice(["flip", "floats", "ints", "nan-all", "random"])
        if not b:
            continue
        if kind == "flip":
            for _ in range(rnd.randint(1, 8)):
                b[rnd.randrange(len(b))] = rnd.randrange(256)
        elif kind == "floats":
            for _ in range(rnd.randint(1, 4)):
                if len(b) >= 4:
                    i = rnd.randrange(len(b) // 4) * 4
                    b[i:i + 4] = struct.pack("<f", rnd.choice(SPECIAL_FLOATS))
        elif kind == "ints":
            for _ in range(rnd.randint(1, 4)):
                if len(b) >= 4:
                    i = rnd.randrange(len(b) // 4) * 4
                    b[i:i + 4] = struct.pack("<i", rnd.choice([0, -1, 1, 2, 7, 255, 65535, 2 ** 31 - 1, -2 ** 31, 1000000]))
        elif kind == "nan-all":
            for i in range(0, len(b) - 3, 4):
                b[i:i + 4] = struct.pack("<f", rnd.choice(SPECIAL_FLOATS))
        else:
            b = bytearray(os.urandom(len(b)))
        out.append((kind, bytes(b)))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("engine")
    ap.add_argument("image")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--per-module", type=int, default=12)
    ap.add_argument("--only", default="")
    ap.add_argument("--report", default="fuzz-modules-report.txt")
    a = ap.parse_args()
    rnd = random.Random(a.seed)
    report = os.path.abspath(a.report)
    open(report, "w").close()
    base = tempfile.mkdtemp(prefix="chaosm-", dir=os.environ.get("TMPDIR"))
    os.makedirs(base + "/p")
    shutil.copy(a.image, base + "/p/a.jpg")
    run = F.Runner(os.path.abspath(a.engine), base + "/cfg", report)
    run.eng.call("import_images", folder=base + "/p").result(120)
    imgid = run.eng.call("list_images").result(30).json[0]["imgid"]
    mods = [m["operation"] for m in run.eng.call("list_modules").result(30).json]
    if a.only:
        mods = [m for m in mods if m in a.only.split(",")]
    t0 = time.time()
    for op in mods:
        r = run.eng.call("encode_params", operation=op, fields={}).result(30)
        blob_hex = r.json.get("blob_hex", "") if (not r.is_error and isinstance(r.json, dict)) else ""
        blob = bytes.fromhex(blob_hex) if blob_hex else b""
        n0 = len(run.crashes) + len(run.hangs)
        for label, mut in mutations(blob, rnd, a.per_module):
            entry = {"operation": op, "blob_hex": mut.hex(), "enabled": True}
            for fn, args in (("render", {"input": {"imgid": imgid}, "width": 200, "height": 200, "stack": [entry]}),
                             ("preview", {"imgid": imgid, "size": 300, "stack": [entry]})):
                run.call(fn, args, "%s %s" % (op, label))
        # the module twice, and with the one before it, in the order the pipeline would put them
        for label, mut in mutations(blob, rnd, 3):
            run.call("render", {"input": {"imgid": imgid}, "width": 200, "height": 200,
                                "stack": [{"operation": op, "blob_hex": mut.hex(), "multi_priority": 0},
                                          {"operation": op, "blob_hex": mut.hex(), "multi_priority": 1}]}, "%s twice %s" % (op, label))
        if len(run.crashes) + len(run.hangs) > n0:
            sys.stdout.write("   ^ %s\n" % op)
        sys.stdout.flush()
    sys.stdout.write("\n%d modules, %d calls, %d crashes, %d hangs (%.0f s), final health: %s\n" % (
        len(mods), run.calls, len(run.crashes), len(run.hangs), time.time() - t0, run.healthy()))
    try:
        run.eng.close()
    except Exception:   # noqa: BLE001
        pass
    shutil.rmtree(base, ignore_errors=True)
    return 1 if run.crashes or run.hangs else 0


if __name__ == "__main__":
    sys.exit(main())
