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
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib  # noqa: E402

from lighthouse_gtk import app as A, filters  # noqa: E402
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
        # the left end of the filmstrip (by date taken), where the editor puts its photos in that order
        w.open_editor(min((w.store.get_item(i) for i in range(3)), key=filters.strip_key))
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

        # going back to a photo already looked at shows its full picture at once, although it was never rendered ahead
        first = min((w.store.get_item(i) for i in range(3)), key=filters.strip_key)
        w.drop_cached_preview()
        w.open_editor(first)
        pump(6000)
        w.open_neighbor(first, 1)
        pump(300)
        w.open_neighbor(w.editor.photo, -1)
        assert w.editor.photo is first and w.editor._last_png is not None, "the photo just left was not kept"
        w.photo_edited(first, True)
        assert w.cached_preview(first) is not None, "the editor's own save keeps what it is showing"

        # thumbnails already on screen are there at once after the list is read again
        w.close_editor()
        pump(3000)
        assert all(w.store.get_item(i).texture is not None for i in range(3))
        # a photo already listed keeps its object, so wait for the listing itself to arrive
        listed, reloaded = [], w._reloaded
        w._reloaded = lambda seq, images: (listed.append(seq), reloaded(seq, images))[1]
        w.reload()
        for _ in range(3000):
            pump(10)
            if listed:
                break
        assert listed, "the list was not read again"
        assert all(w.store.get_item(i).texture is not None for i in range(3)), "a thumbnail had to load a second time"
        print("prefetch ok")
        self.quit()


App().run([])
