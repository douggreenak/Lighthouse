"""The engine ends cleanly, with exit code 0 and no crash, when the client closes its end of the pipe.
usage: test_engine_exit.py ENGINE [IMAGE]   (a segfault here once ran a debugger and kept the library locked)"""
import json
import subprocess
import os
import sys
import tempfile
import time

engine = sys.argv[1]
with tempfile.TemporaryDirectory() as tmp:
    for busy in (False, True):
        p = subprocess.Popen([engine, "--core", "--configdir", tmp + "/cfg", "--cachedir", tmp + "/cfg/cache", "--disable-opencl"],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"capabilities": {}}}) + "\n")
        p.stdin.flush()
        assert '"result"' in p.stdout.readline()
        if busy:    # requests still waiting when the input ends are answered first
            for i in range(2, 6):
                p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": i, "method": "tools/call",
                                          "params": {"name": "list_film_rolls", "arguments": {}}}) + "\n")
            p.stdin.flush()
        t = time.time()
        p.stdin.close()
        rc = p.wait(timeout=60)
        assert rc == 0, "engine exited with %s: %s" % (rc, p.stderr.read()[-400:])
        assert time.time() - t < 30
        if busy:
            assert p.stdout.read().count('"result"') == 4, "requests waiting at the end of input were dropped"
# a request from another thread while the window is closing the engine gets the answer that it is gone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine, EngineError  # noqa: E402

with tempfile.TemporaryDirectory() as tmp:
    eng = Engine(tmp + "/cfg", engine)
    eng._proc.stdin.close()
    try:
        eng.call("list_film_rolls").result(20)
        raise AssertionError("an answer from a closed engine")
    except EngineError:
        pass
    eng.live(imgid=1)
    eng.close()
print("engine exit ok")
