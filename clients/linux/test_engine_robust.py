#!/usr/bin/env python3
"""A quick pass of the chaos tools (tools/chaos): bad arguments to the tools that take them, damaged files, an engine killed
and a protocol fed garbage. The full runs are in tools/chaos; this keeps the worst of them in the suite.

usage: test_engine_robust.py ENGINE_BINARY IMAGE [IMAGE]
"""
import os
import subprocess
import sys

here = os.path.dirname(os.path.abspath(__file__))
chaos = os.path.join(here, "..", "..", "tools", "chaos")
engine, images = os.path.abspath(sys.argv[1]), [os.path.abspath(a) for a in sys.argv[2:]]
env = dict(os.environ)
runs = [
    ("bad arguments", [os.path.join(chaos, "fuzz_engine.py"), engine, *images, "--rounds", "3", "--only",
                       "thumbnail,preview,render,get_metadata,set_rating,tag_images,list_images,import_images,merge_images,export_images,"
                       "relink_film_roll,rename_film_roll,write_sidecars,commit_edit"]),
    ("damaged files", [os.path.join(chaos, "fuzz_files.py"), engine, images[0], "--per-file", "3"]),
    ("process failures", [os.path.join(chaos, "chaos_process.py"), engine, *images, "--only", "kill_during_work,protocol_garbage,library_damage"]),
]
bad = 0
for name, cmd in runs:
    r = subprocess.run([sys.executable, "-I", *cmd], capture_output=True, text=True, env=env, timeout=1500, cwd=env.get("TMPDIR") or None)
    tail = (r.stdout or "").strip().splitlines()[-6:]
    if r.returncode != 0:
        bad += 1
        print("FAIL", name, "\n   " + "\n   ".join(tail), (r.stderr or "")[-400:])
    else:
        print("ok  ", name)
sys.exit(1 if bad else 0)
