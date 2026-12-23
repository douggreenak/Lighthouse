#!/usr/bin/env python3
"""Painting a brush mask in a real editor: strokes become points, the history keeps the brush (needs a display + engine).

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
        ed.local_panel._add("brush")
        pump(800)
        a = ed.local_panel.selected
        assert a.kind == "brush" and a.empty() and a.entries() == [], "nothing painted, nothing sent"
        mv = ed.mask_view
        rect = mv._rect()
        x0, y0 = rect[0] + rect[2] * 0.15, rect[1] + rect[3] * 0.2
        mv._begin(mv.gesture, x0, y0)
        assert mv._grab == "paint"
        for i in range(1, 30):
            mv._update(None, i * rect[2] * 0.025, 0)
        mv._end()
        pts = a.shape["points"]
        assert len(pts) > 10 and abs(pts[0][0] - 0.15) < 0.01 and abs(pts[-1][1] - 0.2) < 0.01, pts[:3]
        a.values["exposure.exposure"] = 1.5
        ed._local_changed()
        pump(4000)
        hist = eng.call("get_history", imgid=w.store.get_item(0).imgid).result(30).json
        masked = [h for h in hist if h["operation"] == "exposure" and h.get("multi_priority") == 1 and "mask" in h]
        assert masked and masked[-1]["mask"]["shapes"][0]["type"] == "brush", hist
        assert len(masked[-1]["mask"]["shapes"][0]["points"]) == len(pts)
        if shot:
            Gtk_snapshot(w).save_to_png(shot)
        print("brush panel ok")
        w.close_editor()
        self.quit()


def Gtk_snapshot(win):
    from gi.repository import Gtk, Graphene
    snap = Gtk.Snapshot()
    Gtk.WidgetPaintable.new(win).snapshot(snap, win.get_width(), win.get_height())
    node = snap.to_node()
    return win.get_native().get_renderer().render_texture(node, Graphene.Rect().init(0, 0, win.get_width(), win.get_height()))


App().run([])
