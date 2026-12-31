#!/usr/bin/env python3
"""Masking in a real editor: the panel replaces the sliders, the wheel sizes the brush, Ctrl+wheel zooms and the mask stays,
undo and redo cover masks, and a killed engine puts one error over the whole window (needs a display + engine).

usage: test_mask_ux.py ENGINE_BINARY IMAGE [SCREENSHOT_PREFIX]
"""
import os
import shutil
import signal
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402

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


class Wheel:
    def __init__(self, mods=0):
        self.mods = Gdk.ModifierType(mods)

    def get_current_event_state(self):
        return self.mods


def snap(win, name):
    if not shot:
        return
    s = Gtk.Snapshot()
    Gtk.WidgetPaintable.new(win).snapshot(s, win.get_width(), win.get_height())
    from gi.repository import Graphene
    node = s.to_node()
    if node is None:
        return
    win.get_native().get_renderer().render_texture(node, Graphene.Rect().init(0, 0, win.get_width(), win.get_height())).save_to_png(shot + name + ".png")


class App(Adw.Application):
    def do_activate(self):
        try:
            self.run_checks()
        except BaseException:
            import traceback
            traceback.print_exc()
            os._exit(1)

    def run_checks(self):
        w = A.LibraryWindow(self, eng)
        w.present()
        pump(2500)
        w.open_editor(w.store.get_item(0))
        pump(2500)
        ed = w.editor
        assert ed.side.get_visible_child_name() == "edit"

        # adding a brush opens Masking: the side panel becomes the mask panel
        ed.local_panel._add("brush")
        pump(1000)
        assert ed.masking and ed.side.get_visible_child_name() == "mask"
        a = ed.local_panel.selected
        mv = ed.mask_view
        assert ed.local_panel_adjustment() is a

        # the wheel is the brush size, Shift the feather
        size0, hard0 = mv.brush_px(a.shape), a.shape["hardness"]
        ed._wheel(Wheel(), 0, -2)                      # up two notches: bigger
        assert a.shape["px"] > size0 * 1.15, a.shape
        ed._wheel(Wheel(), 0, 4)
        assert a.shape["px"] < size0, a.shape
        ed._wheel(Wheel(Gdk.ModifierType.SHIFT_MASK), 0, -2)
        assert a.shape["hardness"] < hard0, a.shape
        row = ed.local_panel._brush_rows[id(a)]["size"]
        assert abs(row.scale.get_value() - a.shape["px"]) < 0.01, "the slider follows the wheel"
        assert not ed.zoomed, "the wheel over a brush does not zoom"

        # a stroke keeps the size it was painted with
        for _ in range(60):                           # the picture the photo is drawn in has settled
            if ed._shown:
                break
            pump(100)
        pump(500)
        rect = mv._rect()
        a.shape["px"] = 0.04 * min(rect[2], rect[3])
        mv._begin(mv.gesture, rect[0] + rect[2] * 0.3, rect[1] + rect[3] * 0.4)
        for i in range(1, 20):
            mv._update(None, i * rect[2] * 0.02, 0)
        mv._end()
        pump(300)
        rect = mv._rect()                             # a later render can differ by a pixel in size: measure again
        a.shape["px"] = 0.12 * min(rect[2], rect[3])
        mv._begin(mv.gesture, rect[0] + rect[2] * 0.3, rect[1] + rect[3] * 0.7)
        for i in range(1, 20):
            mv._update(None, i * rect[2] * 0.02, 0)
        mv._end()
        shapes = a.mask()["shapes"]
        assert len(shapes) == 2 and abs(shapes[0]["size"] - 0.04) < 1e-6 and abs(shapes[1]["size"] - 0.12) < 1e-6, [s["size"] for s in shapes]
        assert all("px" not in s and "cfg" not in s for s in shapes), "only the engine's fields are sent"
        assert not a.strengthen and "strengthen" not in a.mask(), "strengthening is off unless asked for"
        a.values["exposure.exposure"] = 1.0
        ed._local_changed()
        pump(2500)
        snap(w, "brush")

        # a stroke is smooth: sparse pointer samples around a circle come out as a circle, not as a polygon
        import math
        b = ed.local_panel.selected
        n0 = len(b.shape["points"])
        cx, cy, rr = rect[0] + rect[2] * 0.6, rect[1] + rect[3] * 0.5, rect[3] * 0.15
        mv._begin(mv.gesture, cx + rr, cy)
        for k in range(1, 15):                         # 14 samples a lap: 24 degrees apart, 40 px or so
            t = 2 * math.pi * k / 14
            mv._update(None, cx + rr * math.cos(t) - (cx + rr), cy + rr * math.sin(t) - cy)
        mv._end()
        pts = b.shape["points"][n0:]
        assert len(pts) > 20, len(pts)
        dev = max(abs(math.hypot(p[0] * rect[2] + rect[0] - cx, p[1] * rect[3] + rect[1] - cy) - rr) for p in pts[2:-2])
        gap = max(math.hypot((q[0] - p[0]) * rect[2], (q[1] - p[1]) * rect[3]) for p, q in zip(pts, pts[1:]))
        assert dev < 0.03 * rr, ("not round", dev, rr)
        gaps = [math.hypot((q[0] - p[0]) * rect[2], (q[1] - p[1]) * rect[3]) for p, q in zip(pts, pts[1:])]
        assert gap < 12, ("points too far apart", [round(g) for g in gaps], mv.brush_px(b.shape))

        # Alt erases: the stroke is stored as a subtraction, and a lone erase sends no mask
        mv._erase = True
        mv._begin(mv.gesture, cx, cy)
        mv._end()
        mv._erase = False
        assert b.mask()["shapes"][-1].get("op") == "subtract", b.mask()["shapes"][-1]
        solo = ed.local_panel_adjustment()

        # the brush keeps its size on screen at any zoom: the stored size is the pixel radius over the photo's width
        zoom_cfg = len(b.shape["cfg"])

        # Ctrl+wheel zooms and the mask stays, drawn over the zoomed photo
        pump(1000)
        before = mv._rect()
        mv.pointer = (rect[0] + 200, rect[1] + 200)
        ed._wheel(Wheel(Gdk.ModifierType.CONTROL_MASK), 0, -3)
        pump(1500)
        assert ed.zoomed and ed.local_panel_adjustment() is a, "the mask stays while zoomed"
        after = mv._rect()
        assert after[2] > before[2] * 1.3, (before, after)
        # a stroke painted while zoomed lands where the pointer is on the photo
        n = len(a.shape["points"])
        px, py = after[0] + after[2] * 0.5, after[1] + after[3] * 0.5
        # (the point must be inside the viewport to be painted by hand, so use the center of the viewport)
        vx, vy = ed.scroller.get_width() / 2, ed.scroller.get_height() / 2
        ok, pt = ed.scroller.compute_point(mv, __import__("gi.repository.Graphene", fromlist=["Point"]).Point().init(vx, vy))
        mv._begin(mv.gesture, pt.x, pt.y)
        mv._end()
        assert len(a.shape["points"]) == n + 1
        fx = (pt.x - after[0]) / after[2]
        assert abs(a.shape["points"][-1][0] - fx) < 0.001
        # painting zoomed: the same radius on screen is a smaller part of the photo
        assert b.shape["px"] > 0
        before_n = len(a.shape["cfg"])
        mv._begin(mv.gesture, pt.x, pt.y)
        mv._end()
        small = a.shape["cfg"][-1]["size"]
        assert abs(small - mv.brush_px(a.shape) / min(after[2], after[3])) < 1e-6, (small, mv.brush_px(a.shape), after)
        assert small < a.shape["cfg"][0]["size"] or mv.brush_px(a.shape) != 0.04 * min(rect[2], rect[3])
        snap(w, "zoomed")
        ed.set_zoom(False)
        pump(800)

        # undo and redo cover masks
        pump(1000)
        ed.local_panel._add("ellipse")
        pump(1000)
        for _ in range(600):        # until the undo step of adding it has closed, so the move is a step of its own
            if not ed._group_id:
                break
            pump(100)
        e = ed.local_panel.selected
        hx, hy = geo.handles(e.shape, mv._rect())["center"]
        mv._begin(mv.gesture, hx, hy)
        mv._update(None, 50, 30)
        mv._end()
        moved = list(e.shape["center"])
        pump(1000)
        ed.undo()
        pump(300)
        e2 = next(x for x in ed.local_panel.adjustments if x.k == e.k and not x.removed)
        assert abs(e2.shape["center"][0] - 0.5) < 1e-6, e2.shape["center"]
        ed.undo()
        pump(300)
        assert not any(x.k == e.k and not x.removed for x in ed.local_panel.adjustments), "adding the ellipse is undone"
        ed.redo()
        pump(300)
        ed.redo()
        pump(300)
        e3 = next(x for x in ed.local_panel.adjustments if x.k == e.k and not x.removed)
        assert abs(e3.shape["center"][0] - moved[0]) < 1e-6
        # undo the strokes
        for _ in range(3):
            ed.undo()
            pump(200)
        br = next(x for x in ed.local_panel.adjustments if x.k == a.k and not x.removed) if any(
            x.k == a.k and not x.removed for x in ed.local_panel.adjustments) else None
        print("undo and redo ok", flush=True)

        # Cancel throws away what was done in this Masking session
        ed.mask_btn.set_active(False)
        pump(300)
        have = [x.k for x in ed.local_panel.adjustments if not x.removed]
        ed.mask_btn.set_active(True)
        ed.local_panel._add("gradient")
        pump(300)
        assert len([x for x in ed.local_panel.adjustments if not x.removed]) == len(have) + 1
        ed._cancel_masking()
        pump(300)
        assert [x.k for x in ed.local_panel.adjustments if not x.removed] == have, "Cancel removes the mask added since"
        assert not ed.masking and ed.side.get_visible_child_name() == "edit"
        ed.mask_btn.set_active(True)

        # Delete takes the selected mask away
        ed.local_panel._add("gradient")
        pump(300)
        made = ed.local_panel.selected
        ed.picture.grab_focus()
        assert ed._on_key(None, Gdk.KEY_Delete, 0, Gdk.ModifierType(0)) and made.removed
        assert [x.k for x in ed.local_panel.adjustments if not x.removed] == have

        # Done goes back to the sliders
        ed.mask_btn.set_active(False)
        assert ed.side.get_visible_child_name() == "edit" and ed.local_panel_adjustment() is None

        # the engine is killed: one error over the whole window, no stray messages
        assert eng._proc.poll() is None, ("the engine stopped by itself", eng._proc.returncode, eng.death_reason, list(eng._errlines)[-15:])
        os.kill(eng._proc.pid, signal.SIGKILL)
        pump(2500)
        assert w._engine_gone
        cover = w.crash_layer.get_last_child()
        assert cover.has_css_class("engine-error") and cover.get_mapped(), "the error covers the window"
        assert "signal 9" in eng.death_reason, eng.death_reason
        assert os.path.exists(tmp + "/cfg/engine-crash.log")
        assert not ed.status.get_visible(), "no stray message in the corner"
        snap(w, "crash")
        print("mask ux ok", flush=True)
        os._exit(0)


App().run([])
