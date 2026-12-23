#!/usr/bin/env python3
"""Smooth zoom to 1600% in a real window (needs a display + engine).

usage: test_zoom.py ENGINE_BINARY IMAGE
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

from lighthouse_gtk import app as A, filters  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
tmp = tempfile.mkdtemp()
for n in ("a.jpg", "b.jpg"):
    shutil.copy(sys.argv[2], os.path.join(tmp, n))
eng = Engine(tmp + "/cfg", sys.argv[1])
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
        w.present()
        pump(2000)
        first = min((w.store.get_item(i) for i in range(w.store.get_n_items())), key=filters.strip_key)
        w.open_editor(first)
        pump(2500)
        ed = w.editor
        assert ed.img_w > 0 and not ed.zoomed
        for _ in range(3):
            ed.zoom_by(1, 100, 100)
        pump(1500)
        assert ed.zoomed and ed.zoom > ed.fit_zoom(), (ed.zoomed, ed.zoom)
        for _ in range(40):
            ed.zoom_by(1, 100, 100)
        pump(2500)
        assert abs(ed.zoom - 16.0) < 0.05, "stops at 1600%%, got %s" % ed.zoom
        assert ed.zoom_btn.get_label() == "1600%", ed.zoom_btn.get_label()
        want = (round(ed.img_w * 16), round(ed.img_h * 16))
        assert ed.picture.get_size_request() == want, (ed.picture.get_size_request(), want)
        ha = ed.scroller.get_hadjustment()
        assert ha.get_upper() >= want[0] - 1 and ha.get_value() <= ha.get_upper() - ha.get_page_size() + 1
        for _ in range(60):
            ed.zoom_by(-1, 100, 100)
        pump(3000)
        assert not ed.zoomed and ed.zoom_btn.get_label() == "Fit", "zooming out far enough returns to Fit"
        ed.zoom_btn.set_active(True)                        # the button goes to 100%
        pump(1500)
        assert ed.zoomed and abs(ed.zoom - 1.0) < 0.01, ed.zoom
        # arrow keys change picture even after a slider was used
        ed.set_zoom(False)
        w.open_neighbor(ed.photo, 1)
        pump(1500)
        assert w.editor.photo is not first
        print("zoom ok")
        self.quit()


App().run([])
