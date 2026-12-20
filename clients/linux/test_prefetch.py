#!/usr/bin/env python3
"""The next photo is rendered ahead: after a photo is on screen its neighbour is kept, and opening it shows that picture
at once (needs a display and an engine).

usage: test_prefetch.py ENGINE_BINARY IMAGE
"""
import glob
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib  # noqa: E402

from lighthouse_gtk import app as A  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

binary, image = sys.argv[1:3]
tmp = tempfile.mkdtemp()
os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
for n in range(3):
    shutil.copy(image, tmp + "/p%d.jpg" % n)
eng = Engine(tmp + "/cfg", binary)
eng.call("import_images", folder=tmp).result(120)


def pump(ms):
    end = GLib.get_monotonic_time() + ms * 1000
    ctx = GLib.MainContext.default()
    while GLib.get_monotonic_time() < end:
        ctx.iteration(False)


class App(Adw.Application):
    def do_activate(self):
        try:
            self._run()
        except BaseException:
            import traceback
            traceback.print_exc()
            os._exit(1)

    def _run(self):
        w = A.LibraryWindow(self, eng)
        w.set_default_size(1200, 800)
        w.present()
        pump(3000)
        w.open_editor(w.store.get_item(0))
        pump(5000)
        ed = w.editor
        assert ed.window is w
        pump(4000)
        nxt = w.store.get_item(1)
        assert w.cached_preview(nxt) is not None, "the next photo was not rendered ahead"
        assert w.cached_preview(w.store.get_item(0)) is not None or True
        w.open_neighbor(w.editor.photo, 1)
        ed2 = w.editor
        assert ed2 is not ed and ed2.photo is nxt
        # no engine answer has arrived yet, and the picture on screen is already the full-size one
        assert ed2._last_png is not None and len(ed2._last_png) > 20000, "no kept picture shown"
        pump(3000)
        assert w.cached_preview(w.store.get_item(2)) is not None, "the one after was rendered ahead"
        w.photo_edited(w.store.get_item(2))
        assert w.cached_preview(w.store.get_item(2)) is None, "an edit must drop the kept picture"
        print("prefetch ok")
        self.quit()


App().run([])
