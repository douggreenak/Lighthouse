#!/usr/bin/env python3
"""The mask overlay in a real editor: draws, grabs a handle, drags it into the adjustment (needs a display + engine).

usage: test_mask_overlay.py ENGINE_BINARY IMAGE [SCREENSHOT.png]
"""
import os
import shutil
import sys
import tempfile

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
        ed.local_panel._add("gradient")
        ed.local_panel._add("ellipse")
        pump(800)
        a = ed.local_panel.selected
        assert a.kind == "ellipse" and ed.local_panel_adjustment() is a
        mv = ed.mask_view
        rect = mv._rect()
        assert rect[2] > 50, rect
        hx, hy = geo.handles(a.shape, rect)["center"]
        mv._begin(mv.gesture, hx, hy)
        assert mv._grab == "center"
        mv._update(None, 60, -40)
        mv._end()
        assert abs(a.shape["center"][0] - (0.5 + 60 / rect[2])) < 0.01, a.shape
        assert abs(a.shape["center"][1] - (0.5 - 40 / rect[3])) < 0.01, a.shape
        mv._grab = None
        ed.local_panel.select(ed.local_panel.adjustments[0])           # the gradient
        assert ed.local_panel_adjustment().kind == "gradient"
        fit_rect = mv._rect()
        ed.set_zoom(True)
        pump(800)
        assert ed.local_panel_adjustment().kind == "gradient", "the mask stays while zoomed"
        zr = mv._rect()
        assert zr[2] > fit_rect[2] * 1.05 or zr[3] > fit_rect[3] * 1.05, (fit_rect, zr)    # follows the zoomed photo
        ed.set_zoom(False)
        pump(500)
        if shot:
            ed.local_panel.select(ed.local_panel.adjustments[1])
            pump(800)
            from gi.repository import Gdk
            paint = Gtk_snapshot(w)
            paint.save_to_png(shot)
        print("mask overlay ok")
        w.close_editor()
        self.quit()


def Gtk_snapshot(win):
    from gi.repository import Gtk, Graphene
    snap = Gtk.Snapshot()
    Gtk.WidgetPaintable.new(win).snapshot(snap, win.get_width(), win.get_height())
    node = snap.to_node()
    return win.get_native().get_renderer().render_texture(node, Graphene.Rect().init(0, 0, win.get_width(), win.get_height()))


App().run([])
