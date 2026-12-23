#!/usr/bin/env python3
"""Placing a spot in a real editor: a click adds a spot, the history keeps it (needs a display + engine).

usage: test_mask_overlay.py ENGINE_BINARY IMAGE [SCREENSHOT.png]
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

from lighthouse_gtk import app as A, local_overlay as geo  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

binary, image = sys.argv[1:3]
shot = sys.argv[3] if len(sys.argv) > 3 else None
tmp = tempfile.mkdtemp()
shutil.copy(image, tmp + "/a.jpg")
eng = Engine(tmp + "/cfg", binary)
eng.call("import_images", folder=tmp).result(120)
os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"


def pump(ms):
    end = GLib.get_monotonic_time() + ms * 1000
    ctx = GLib.MainContext.default()
    while GLib.get_monotonic_time() < end:
        ctx.iteration(False)


class App(Adw.Application):
    def do_activate(self):
        w = A.LibraryWindow(self, eng)
        w.present()
        pump(2500)
        w.open_editor(w.store.get_item(0))
        pump(2500)
        ed = w.editor
        sp = ed.spot_panel
        sv = ed.spot_view
        rect = sv._rect()
        assert rect[2] > 50, rect
        sv._begin(sv.gesture, rect[0] + rect[2] * 0.5, rect[1] + rect[3] * 0.8)
        assert not sp.spots.spots, "no spot until the tool is switched on"
        sp.place.set_active(True)
        pump(300)
        sv._begin(sv.gesture, rect[0] + rect[2] * 0.5, rect[1] + rect[3] * 0.8)
        sv._end()
        assert len(sp.spots.spots) == 1, sp.spots.spots
        spot = sp.spots.spots[0]
        spot.source = [0.5, 0.15]
        ed._spots_changed()
        pump(4000)
        hist = eng.call("get_history", imgid=w.store.get_item(0).imgid).result(30).json
        rt = [h for h in hist if h["operation"] == "retouch" and h.get("enabled") and h.get("spots")]
        assert rt and abs(rt[-1]["spots"][0]["target"][0] - 0.5) < 1e-5, hist
        assert abs(rt[-1]["spots"][0]["source"][1] - 0.15) < 1e-5
        if shot:
            Gtk_snapshot(w).save_to_png(shot)
        print("spot panel ok")
        w.close_editor()
        self.quit()


def Gtk_snapshot(win):
    from gi.repository import Gtk, Graphene
    snap = Gtk.Snapshot()
    Gtk.WidgetPaintable.new(win).snapshot(snap, win.get_width(), win.get_height())
    node = snap.to_node()
    return win.get_native().get_renderer().render_texture(node, Graphene.Rect().init(0, 0, win.get_width(), win.get_height()))


App().run([])
