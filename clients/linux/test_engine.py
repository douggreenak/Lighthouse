#!/usr/bin/env python3
"""Tests for lighthouse_gtk.engine against a real engine.

usage: test_engine.py /path/to/lighthouse-engine some_image.jpg
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine, EngineError  # noqa: E402


def main():
    binary, image = sys.argv[1:3]
    with tempfile.TemporaryDirectory() as tmp:
        photos = os.path.join(tmp, "photos")
        os.makedirs(photos)
        shutil.copy(image, photos)
        eng = Engine(os.path.join(tmp, "cfg"), binary)
        assert not eng.call("import_images", folder=photos).result(30).is_error
        images = eng.call("list_images").result(30).json
        iid = images[0]["imgid"]

        thumb = eng.call("thumbnail", imgid=iid, size=64).result(30)
        assert thumb.image_bytes.startswith(b"\x89PNG")

        # many requests outstanding at once, answered in order and to the right caller
        futs = [eng.call("thumbnail", imgid=iid, size=s) for s in (32, 48, 64, 80)]
        assert all(f.result(30).image_bytes for f in futs)

        # a burst of previews: the newest renders, older ones are skipped
        burst = [eng.call("preview", imgid=iid, size=64, stack=[
            {"operation": "exposure", "params": {"exposure": 0.1 * i}}]) for i in range(1, 7)]
        results = [f.result(60) for f in burst]
        assert not results[-1].cancelled and results[-1].image_bytes
        assert any(r.cancelled for r in results[:-1]), "nothing was skipped"

        assert eng.call("thumbnail").result(30).is_error  # a tool error is a result

        # an engine copied away from its data and modules must say so at start
        # instead of crashing in the pixelpipe on the first render (issue #48)
        bare = os.path.join(tmp, "bare", "bin")
        os.makedirs(bare)
        shutil.copy(binary, bare)
        # an installed engine looks for its libraries next to itself, so the copy is told where they are
        libs = os.environ.get("LD_LIBRARY_PATH")
        prefix = os.path.dirname(os.path.dirname(os.path.realpath(binary)))
        os.environ["LD_LIBRARY_PATH"] = ":".join(os.path.join(prefix, d, "darktable") for d in ("lib", "lib64"))
        try:
            Engine(os.path.join(tmp, "cfg_bare"), os.path.join(bare, os.path.basename(binary)))
            raise AssertionError("an engine with no data folder started")
        except EngineError as e:
            assert "cannot find its" in str(e) and "--datadir" in str(e), e
        finally:
            if libs is None:
                del os.environ["LD_LIBRARY_PATH"]
            else:
                os.environ["LD_LIBRARY_PATH"] = libs

        # a second engine on the same library must be refused, not run beside the first
        try:
            Engine(os.path.join(tmp, "cfg"), binary)
            raise AssertionError("a second engine opened a library that is already open")
        except EngineError as e:
            assert "already open" in str(e), e

        eng.close()
        try:
            eng.call("list_images").result(5)
            raise AssertionError("a closed engine should fail")
        except EngineError:
            pass
        # an engine that dies on its own tells its owner once; one closed on purpose does not
        import signal
        import time
        died = []
        e2 = Engine(os.path.join(tmp, "cfg-died"), binary)
        e2.on_died = lambda: died.append(1)
        os.kill(e2._proc.pid, signal.SIGKILL)
        for _ in range(50):
            if died:
                break
            time.sleep(0.1)
        assert died == [1], "an engine that was killed did not report it"
        e3 = Engine(os.path.join(tmp, "cfg-closed"), binary)
        e3.on_died = lambda: died.append(2)
        e3.close()
        time.sleep(0.5)
        assert died == [1], "closing an engine on purpose reported a death"
    print("engine client test ok")


if __name__ == "__main__":
    main()
