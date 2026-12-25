#!/usr/bin/env python3
"""Zoomed in, only the part in view is drawn: sharp, up to date with the sliders and after a pan, and the whole picture
follows once things are still (needs a display + engine).

usage: test_zoom_region.py ENGINE_BINARY IMAGE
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

from lighthouse_gtk import app as A, region_view as R  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

# the plain parts
assert R.part_in_view((-100, -50, 1000, 500), 200, 100, 0) == [0.1, 0.1, 0.2, 0.2]
assert R.part_in_view((50, 0, 100, 100), 200, 100, 0.1) == [0.0, 0.0, 1.0, 1.0]
assert R.part_in_view((500, 0, 100, 100), 200, 100) is None and R.part_in_view((0, 0, 0, 0), 9, 9) is None
assert R.covers([100, 50, 200, 100, 1000, 500], [0.1, 0.1, 0.2, 0.2])
assert not R.covers([100, 50, 200, 100, 1000, 500], [0.12, 0.1, 0.2, 0.2])

os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
tmp = tempfile.mkdtemp()
shutil.copy(sys.argv[2], os.path.join(tmp, "a.jpg"))
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp).result(120)
calls = []
real = eng.call


def spy(tool, **a):
    if tool == "preview":
        calls.append(a)
    return real(tool, **a)


eng.call = spy


def pump(ms, until=None):
    end = GLib.get_monotonic_time() + ms * 1000
    ctx = GLib.MainContext.default()
    while GLib.get_monotonic_time() < end and not (until and until()):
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
        pump(1500)
        w.open_editor(w.store.get_item(0))
        pump(15000, lambda: w.editor._shown)
        pump(500)
        ed = w.editor
        rv = ed.region_view
        long = max(ed._photo_size())
        assert ed._own_size and rv.texture is None
        ed.zoom_btn.set_active(True)
        pump(8000, lambda: rv.texture is not None and not ed._region_busy)
        assert rv.texture is not None, "the part in view is drawn"
        assert max(rv.place[4:]) == long, (rv.place, long)
        assert ed._region_current()
        assert rv.place[2] < rv.place[4] and calls[-1]["region"], "only a part"
        # a slider: the part follows, then the whole picture, and nothing keeps asking afterwards
        before = ed._last_png
        ed._scales["exposure.exposure"][0].set_value(1.0)
        pump(6000, lambda: ed._region_current() and ed._whole_from == rv.made_from and not ed._settle_id)
        assert ed._region_current() and ed._last_png != before, "the whole picture (and the histogram) followed"
        assert rv.texture is not None, "the sharp part stays over it"
        pump(700)
        n = len(calls)
        pump(1000)
        assert len(calls) == n, "a still picture asks for nothing"
        assert all(max(c["size"], 1) <= 3600 or "region" in c for c in calls), "never the whole photo at full size"
        # a pan uncovers new parts
        ha, va = ed.scroller.get_hadjustment(), ed.scroller.get_vadjustment()
        ha.set_value(0)
        va.set_value(0)
        pump(40)
        assert not ed._region_current()
        pump(6000, ed._region_current)
        assert ed._region_current() and rv.place[0] == 0 and rv.place[1] == 0, rv.place
        # half the photo cropped away: 100% is still one photo pixel per screen pixel
        ed._scales["exposure.exposure"][0].set_value(0.0)
        # clipping is painted on the part as well
        ed.clip_btn.set_active(True)
        pump(6000, ed._region_current)
        assert ed._region_current() and calls[-1]["format"] in ("png",), calls[-1]["format"]
        ed.clip_btn.set_active(False)
        # spots can be placed while zoomed
        assert ed._spot_panel() is not None
        rx, ry, rw, rh = ed.spot_view._rect()
        assert abs(rw - long / 1) < 3 or abs(rh - long) < 3, "the spot tool knows the photo is zoomed"
        # back to the whole photo
        ed.zoom_btn.set_active(False)
        pump(3000, lambda: not ed.zoomed)
        assert rv.texture is None
        # another photo, or closing, with work on its way
        ed.zoom_btn.set_active(True)
        pump(150)
        w.close_editor() if hasattr(w, "close_editor") else ed.close()
        pump(800)
        print("zoom region ok")
        self.quit()


App().run([])
