#!/usr/bin/env python3
"""The whole library's thumbnails are made after start without being looked at, and made again after an edit
(needs a display and an engine).

usage: test_thumb_build.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib  # noqa: E402

from lighthouse_gtk import app as A  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

N = 60                       # far more than a window shows
binary, image = sys.argv[1:3]
tmp = tempfile.mkdtemp()
os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
os.environ["XDG_CACHE_HOME"] = tmp + "/xdg"
os.makedirs(tmp + "/photos")
for i in range(N):
    shutil.copy(image, tmp + "/photos/p%02d.jpg" % i)
eng = Engine(tmp + "/cfg", binary)
eng.call("import_images", folder=tmp + "/photos").result(300)


def pump(ms):
    end = GLib.get_monotonic_time() + ms * 1000
    ctx = GLib.MainContext.default()
    while GLib.get_monotonic_time() < end:
        ctx.iteration(False)


def made(imgid):
    r = eng.call("thumbnail", imgid=imgid, size=A.THUMB, build=True).result(120)
    assert not r.is_error, r.text
    return r.json["cached"]


class App(Adw.Application):
    def do_activate(self):
        try:
            w = A.LibraryWindow(self, eng)
            w.set_default_size(700, 500)
            w.present()
            pump(2000)
            for _ in range(900):
                if not w.builder.left():
                    break
                pump(200)
            assert not w.builder.left(), "%d still to make" % w.builder.left()
            ids = [i["imgid"] for i in eng.call("list_images", limit=1000).result(60).json]
            assert len(ids) == N and all(made(i) for i in ids), "every photo has its thumbnail"
            # an edit of a photo nobody is looking at: its thumbnail is made again
            last = w.store.get_item(N - 1)
            eng.call("commit_edit", imgid=last.imgid, stack=[{"operation": "exposure", "params": {"exposure": 1.0}}]).result(120)
            w.photo_edited(last)
            assert w.builder.left() == 1
            for _ in range(200):
                pump(200)
                if not w.builder.left():
                    break
            assert made(last.imgid), "made again after the edit"
            print("thumbnail build ok")
            sys.stdout.flush()
            os._exit(0)
        except BaseException:
            import traceback
            traceback.print_exc()
            sys.stdout.flush()
            os._exit(1)


App().run([])
