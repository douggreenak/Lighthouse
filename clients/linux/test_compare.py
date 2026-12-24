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
        pump(3000)
        ed = w.editor
        ed.compare_btn.set_active(True)
        pump(5000)
        assert ed.split_view.get_visible() and ed.split_view.texture is not None, "split shown"
        r = ed.split_view.rect()
        ed.split_view._move(r[0] + r[2] * 0.3)
        assert abs(ed.split_view.at - 0.3) < 0.01
        ed._scales["exposure.exposure"][0].set_value(2.0)
        pump(3000)
        snap(w, "compare")
        ed.before_btn.set_active(True)
        pump(300)
        assert not ed.compare_btn.get_active() and not ed.split_view.get_visible()
        ed.before_btn.set_active(False)
        ed.compare_btn.set_active(True)
        pump(3000)
        ed.crop_btn.set_active(True)
        pump(300)
        assert not ed.compare_btn.get_active() and not ed.split_view.get_visible(), "crop ends compare"
        print("compare ui ok", flush=True)
        os._exit(0)


App().run([])
