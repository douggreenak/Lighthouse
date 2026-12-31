#!/usr/bin/env python3
"""Runs the tests that only need the engine, on any of the three systems, so that CI can check the engine it has just
built on Windows and macOS too. The Linux client's own tests are run by tools/run-linux-tests.sh.

usage: run-engine-tests.py ENGINE [test_*_engine.py ...]
"""
import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile

repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TIMEOUT = int(os.environ.get("TEST_TIMEOUT", "600"))
TWO_PICTURES = ("test_merge_engine.py", "test_preview_accuracy.py", "test_merge_project_engine.py")


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    engine = os.path.abspath(sys.argv[1])
    if not os.path.isfile(engine):
        sys.exit("no engine at " + engine)
    client = os.path.join(repo, "clients", "linux")
    tests = sys.argv[2:] or sorted(os.path.basename(p) for p in glob.glob(os.path.join(client, "test_*_engine.py")))
    passed, skipped, failed = [], [], []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work:
        home = os.path.join(work, "home")
        photos = os.path.join(work, "photos")
        os.makedirs(home)
        shutil.copytree(os.path.join(repo, "doc", "sample-photos"), photos)
        # a throwaway home, so nobody's library or settings are touched
        env = dict(os.environ, HOME=home, USERPROFILE=home, APPDATA=os.path.join(home, "AppData", "Roaming"),
                   LOCALAPPDATA=os.path.join(home, "AppData", "Local"), PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
        for name in tests:
            pictures = ("Glacier_aerial.jpg", "Grand_Canyon_sunset.jpg") if name in TWO_PICTURES else ("Peak_aerial.jpg",)
            command = [sys.executable, os.path.join(client, name), engine] + [os.path.join(photos, p) for p in pictures]
            try:
                run = subprocess.run(command, cwd=client, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     timeout=TIMEOUT)
                code, output = run.returncode, run.stdout.decode("utf-8", "replace")
            except subprocess.TimeoutExpired as e:
                code, output = -1, (e.stdout or b"").decode("utf-8", "replace") + "\ntimed out"
            missing = re.search(r"ModuleNotFoundError: No module named '([^']+)'", output)
            if missing and missing.group(1) in ("gi", "cairo", "numpy", "cv2"):
                skipped.append(name + " (no " + missing.group(1) + " here)")
                print("SKIPPED", name, flush=True)
            elif code != 0:
                failed.append(name)
                print("FAILED", name, "rc=%s" % code, flush=True)
                print("\n".join(output.splitlines()[-40:]), flush=True)
            elif re.search(r"\bskip", output, re.I):
                skipped.append(name + " (in part or whole)")
                print("SKIPPED", name, flush=True)
            else:
                passed.append(name)
                print("ok", name, flush=True)
    print("%d passed, %d skipped something, %d failed" % (len(passed), len(skipped), len(failed)))
    for s in skipped:
        print("  skipped:", s)
    for f in failed:
        print("  failed:", f)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
