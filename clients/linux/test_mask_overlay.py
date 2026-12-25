#!/usr/bin/env python3
"""The mask overlay in a real editor: draws, grabs a handle, drags it into the adjustment (needs a display + engine).

usage: test_mask_overlay.py ENGINE_BINARY IMAGE [SCREENSHOT.png]
"""
import os
import shutil
import sys
import time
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
    failed = None

    def do_activate(self):
        try:
            self.check()
        except BaseException as e:      # end the app, or a failed assertion would leave it running
            self.failed = e
            self.quit()

    def check(self):
        w = A.LibraryWindow(self, eng)
        w.present()
        pump(2500)
        w.open_editor(w.store.get_item(0))
        pump(2500)
        ed = w.editor
        ed.local_panel._add("gradient")
        pump(400)
        x, y, wide, high = ed.mask_view._rect()
        ed.mask_view._begin(ed.mask_view.gesture, x + wide * 0.2, y + high * 0.2)       # away from the handles: draws it
        ed.mask_view._update(None, wide * 0.2, 0)
        ed.mask_view._update(None, wide * 0.4, 0)
        ed.mask_view._end()
        drawn = ed.local_panel.selected.shape
        assert abs(drawn["anchor"][0] - 0.4) < 0.01 and abs(drawn["rotation"] - 90) < 1, drawn
        ed.mask_view._begin(ed.mask_view.gesture, x + wide * 0.8, y + high * 0.8)
        assert ed.mask_view._grab is None, "placed once, a press elsewhere leaves it alone"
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
        # a brush whose release never arrives (a cancelled gesture, Alt+drag taken by the window manager) must not stay stuck
        ed.local_panel._add("brush")
        pump(800)
        b = ed.local_panel.selected
        assert b.kind == "brush", b.kind
        rect = mv._rect()
        cx, cy = rect[0] + rect[2] / 2, rect[1] + rect[3] / 2
        mv._begin(mv.gesture, cx, cy)
        mv._update(mv.gesture, 40, 10)
        assert mv._grab == "paint" and len(b.shape["points"]) > 3
        mv._cancelled()                                              # the press is taken away
        assert mv._grab is None and mv._raw == [], (mv._grab, mv._raw)
        before = len(b.shape["points"])
        mv._begin(mv.gesture, cx - 80, cy + 60)                      # painting works again, as a new stroke
        mv._update(mv.gesture, 30, 0)
        mv._end()
        assert len(b.shape["points"]) > before + 3 and mv._grab is None
        mv._begin(mv.gesture, cx, cy - 50)                           # a press that never gets its release, then a new press
        mv._update(mv.gesture, 20, 0)
        assert mv._grab == "paint"
        mv._begin(mv.gesture, cx + 90, cy + 40)
        assert mv._grab == "paint" and len(mv._raw) == 1, mv._raw     # the old stroke was closed, a fresh one began
        mv._end()
        assert mv._grab is None
        # the size sent is a fraction of the shorter side, which is how the engine reads it
        from lighthouse_gtk import local
        size, _h = local.stroke_cfg(b.shape, len(local.strokes(b.shape)) - 1)
        assert abs(size - mv.brush_px(b.shape) / min(rect[2], rect[3])) < 1e-6, (size, mv.brush_px(b.shape), rect)
        # a press well off the photo paints nothing
        before = len(b.shape["points"])
        mv._begin(mv.gesture, rect[0] - 200, cy)
        assert mv._grab is None and len(b.shape["points"]) == before
        # a stroke that leaves the photo stops there and starts afresh where it comes back: no line along the edge
        strokes = len(local.strokes(b.shape))
        mv._begin(mv.gesture, rect[0] + 60, cy)
        assert ed._commit_id == 0 and ed._settle_id == 0, "nothing is saved or fully rendered in mid stroke"
        for dx, dy in ((-60, 0), (-260, 0), (-260, rect[3] * 0.15), (-260, rect[3] * 0.3), (-60, rect[3] * 0.3), (0, rect[3] * 0.3), (40, rect[3] * 0.3)):
            mv._update(mv.gesture, dx, dy)
        mv._end()
        added = local.strokes(b.shape)[strokes:]
        assert len(added) == 2, len(added)
        assert ed._commit_id != 0, "the stroke is saved after the release"
        print("mask overlay ok")
        # one very long wavy drag: every point is kept, it is applied, and painting carries on afterward
        import math
        ed.local_panel._add("brush")
        b = ed.local_panel.selected
        b.values["exposure.exposure"] = 1.0
        b.shape["px"] = 12.0
        x0, y0 = rect[0] + rect[2] * 0.05, rect[1] + rect[3] * 0.1
        mv._begin(mv.gesture, x0, y0)
        worst = 0.0
        for k in range(1, 1500):
            t = k / 1500 * 7
            row, f = int(t), t - int(t)
            x = rect[0] + rect[2] * (0.05 + 0.9 * (f if row % 2 == 0 else 1 - f))
            y = rect[1] + rect[3] * (0.1 + row * 0.12 + 0.04 * math.sin(f * 40))
            before = time.monotonic()
            mv._update(None, x - x0, y - y0)
            worst = max(worst, time.monotonic() - before)
            if k % 100 == 0:
                pump(30)                  # redraws and quick previews, as while really painting
        end = b.shape["points"][-1]
        mv._end()
        pump(4000)
        runs = local.strokes(b.shape)
        assert len(b.shape["points"]) > 3000 and len(runs) >= 4 and max(map(len, runs)) <= geo.BRUSH_MAX, [len(r) for r in runs]
        last = b.shape["points"][-1]
        assert abs(last[0] * rect[2] + rect[0] - x) < 20 and abs(last[1] * rect[3] + rect[1] - y) < 20, ("stopped early", end, last)
        saved = [a for a in local.from_history(ed.engine.call("get_history", imgid=ed.photo.imgid).result(60).json) if a.k == b.k]
        assert saved and len(saved[0].shape["points"]) == len(b.shape["points"]), "the long stroke was not saved"
        n = len(b.shape["points"])
        mv._begin(mv.gesture, rect[0] + rect[2] * 0.5, rect[1] + rect[3] * 0.95)
        mv._update(None, 80, 0)
        mv._end()
        pump(3000)
        assert len(b.shape["points"]) > n, "cannot paint after a long stroke"
        print("long stroke ok: %d points in %d strokes, slowest motion event %.0f ms" % (n, len(runs), worst * 1000))
        # Reset: every slider and mask back to the default, and one undo brings them back
        ed._scales["exposure.exposure"][0].set_value(1.0)
        pump(2500)
        ed.local_panel.selected.values["exposure.exposure"] = 0.7      # a mask is only saved once it does something
        ed._local_changed()
        pump(2500)
        ed.reset_btn.emit("clicked")
        for _ in range(60):     # behind the previews of thousands of painted points, which takes a while
            pump(200)
            if not ed.local_panel.adjustments and not ed._loading:
                break
        assert ed.values["exposure.exposure"] == 0 and not ed.local_panel.adjustments, (ed.values["exposure.exposure"], ed.local_panel.adjustments)
        ed.undo()
        for _ in range(60):
            pump(200)
            if ed.local_panel.adjustments and ed.values["exposure.exposure"] != 0 and not ed._loading:
                break
        assert abs(ed.values["exposure.exposure"] - 1.0) < 1e-6, ed.values["exposure.exposure"]
        assert ed.local_panel.adjustments, "the masks are back"
        ed.redo()
        for _ in range(60):
            pump(200)
            if not ed.local_panel.adjustments and ed.values["exposure.exposure"] == 0 and not ed._loading:
                break
        assert ed.values["exposure.exposure"] == 0 and not ed.local_panel.adjustments
        print("reset button ok")
        w.close_editor()
        self.quit()


def Gtk_snapshot(win):
    from gi.repository import Gtk, Graphene
    snap = Gtk.Snapshot()
    Gtk.WidgetPaintable.new(win).snapshot(snap, win.get_width(), win.get_height())
    node = snap.to_node()
    return win.get_native().get_renderer().render_texture(node, Graphene.Rect().init(0, 0, win.get_width(), win.get_height()))


app = App()
app.run([])
if app.failed:
    raise app.failed
